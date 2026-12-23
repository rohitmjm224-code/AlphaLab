"""Stream Binance trades, persist them, and perform bounded gap recovery."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.providers.binance import BinanceTradeStream
from market_data.recovery.binance_historical import (
    BinanceHistoricalTradeClient,
    BinanceTradeRecovery,
)
from market_data.recovery.coordinator import MarketDataRecoveryCoordinator

SYMBOL = "BTCUSDT"
INSTRUMENT_ID = f"BINANCE:{SYMBOL}"
REPORT_INTERVAL_SECONDS = 5
RECOVERY_BATCH_SIZE = 1000
RECOVERY_MAX_IDS_PER_RUN = 2000
RECONNECT_RECOVERY_BUDGET = 2000


def print_connection_status(provider: BinanceTradeStream) -> None:
    """Print current Binance connection-health metrics."""
    metrics = provider.connection_metrics
    status = "CONNECTED" if metrics.is_connected else "DISCONNECTED"
    print(f"Connection status:       {status}")
    print(f"Connection attempts:     {metrics.connection_attempts}")
    print(f"Successful connects:     {metrics.successful_connections}")
    print(f"Reconnects:               {metrics.reconnects}")
    print(f"Unexpected disconnects:  {metrics.disconnects}")
    print(f"Total downtime:           {metrics.total_downtime_seconds:.2f} seconds")
    print(f"Current downtime:         {metrics.current_downtime_seconds:.2f} seconds")
    if metrics.last_disconnect_reason:
        print(f"Last disconnect:          {metrics.last_disconnect_reason}")
    if metrics.last_error:
        print(f"Last connection error:    {metrics.last_error}")


def print_recovery_status(coordinator: MarketDataRecoveryCoordinator) -> None:
    """Print the latest recovery result and remaining coordinator budget."""
    print(f"Recovery attempts:        {coordinator.recovery_attempts}")
    print(f"Recovery IDs attempted:  {coordinator.recovery_ids_attempted}")
    print(f"Recovery budget left:    {coordinator.recovery_budget_remaining}")
    print(f"Reconnect budget left:    {coordinator.reconnect_budget_remaining}")
    print(f"Halted by rate limit:     {'yes' if coordinator.recovery_halted else 'no'}")
    result = coordinator.last_recovery_result
    if result is not None:
        print(f"Recovery requested IDs:   {result.requested_ids}")
        print(f"Recovery attempted IDs:   {result.attempted_ids}")
        print(f"Recovery fetched IDs:     {result.fetched_ids}")
        print(f"Recovery recovered IDs:   {result.recovered_ids}")
        print(f"Recovery inserted rows:   {result.inserted_events}")
        print(f"Already stored rows:      {result.already_stored_events}")
        print(f"Deferred IDs:             {result.deferred_ids}")
        print(f"Unresolved IDs:           {result.unresolved_ids}")
        if result.remaining_missing_ranges:
            print(f"First remaining range:    {result.remaining_missing_ranges[0]}")
    if coordinator.last_recovery_error:
        print(f"Last recovery error:      {coordinator.last_recovery_error}")


async def main() -> None:
    """Run live Binance-to-SQLite ingestion with bounded recovery."""
    database_path = PROJECT_ROOT / "data" / "market_data.db"
    pipeline = MarketDataPipeline(
        max_queue_size=10_000,
        worker_count=1,
        window_seconds=60,
        database_path=database_path,
        storage_source="live",
    )
    provider = BinanceTradeStream()
    historical_client = BinanceHistoricalTradeClient()

    if pipeline.trade_store is None:
        raise RuntimeError("Persistent storage is required for recovery.")

    recovery = BinanceTradeRecovery(
        client=historical_client,
        store=pipeline.trade_store,
        tracker=pipeline.sequence_tracker,
        symbol=SYMBOL,
        batch_size=RECOVERY_BATCH_SIZE,
        max_ids_per_run=RECOVERY_MAX_IDS_PER_RUN,
    )
    coordinator = MarketDataRecoveryCoordinator(
        pipeline=pipeline,
        provider=provider,
        recovery=recovery,
        instrument_id=INSTRUMENT_ID,
        reconnect_budget=RECONNECT_RECOVERY_BUDGET,
    )

    received_count = 0
    last_report = time.monotonic()
    final_stored_count = 0

    print("=" * 70)
    print("ALPHALAB 2.0 — LIVE MARKET DATA + BOUNDED HISTORICAL RECOVERY")
    print("=" * 70)
    print("Exchange:                 Binance Spot")
    print(f"Symbol:                   {SYMBOL}")
    print(f"Instrument ID:            {INSTRUMENT_ID}")
    print(f"Database:                 {database_path}")
    print("Storage:                  SQLite")
    print(f"Recovery batch size:      {RECOVERY_BATCH_SIZE}")
    print(f"Recovery run budget:      {RECOVERY_MAX_IDS_PER_RUN} IDs")
    print(f"Reconnect budget:         {RECONNECT_RECOVERY_BUDGET} IDs")
    print(f"BINANCE_API_KEY present:  {'yes' if os.getenv('BINANCE_API_KEY') else 'no'}")
    print("Historical recovery:      bounded; live ingestion continues on failure")
    print("Press Ctrl+C to stop.")
    print("=" * 70)

    await pipeline.start()

    async def report_event(event: TradeEvent) -> None:
        nonlocal received_count, last_report
        received_count += 1
        print(
            f"TRADE | Price: {event.price} | Quantity: {event.quantity} "
            f"| Trade ID: {event.trade_id}"
        )

        now = time.monotonic()
        if now - last_report < REPORT_INTERVAL_SECONDS:
            return

        await pipeline.wait_until_idle()
        snapshot = pipeline.snapshot(event.instrument_id)
        metrics = pipeline.metrics
        sequence = pipeline.sequence_snapshot(event.instrument_id)

        print("\n" + "-" * 70)
        print("PIPELINE STATUS")
        print("-" * 70)
        print(f"Received trades:          {received_count}")
        print(f"Processed trades:         {metrics.processor.processed}")
        print(f"Failed events:            {metrics.processor.failed}")
        print(f"Stored trades:            {pipeline.stored_trade_count}")
        print(f"Queue size:               {metrics.queue.current_size}")
        print(f"Instrument trades:        {snapshot.trade_count}")
        print(f"VWAP:                     {snapshot.vwap}")
        print(f"Rolling trade rate:       {snapshot.trades_per_second:.2f}/sec")
        print(f"Highest trade ID:         {sequence.highest_trade_id}")
        print(f"Missing trade IDs:        {sequence.missing_count}")
        print(f"Duplicate trade IDs:      {sequence.duplicate_count}")
        print(f"Late trade IDs:           {sequence.late_trade_count}")
        print(f"Untracked IDs:            {pipeline.sequence_tracking_skipped_count}")
        print("\nHISTORICAL RECOVERY")
        print_recovery_status(coordinator)
        print("\nCONNECTION HEALTH")
        print_connection_status(provider)
        print("-" * 70 + "\n")
        last_report = now

    try:
        await coordinator.run(on_event=report_event)
    finally:
        print("\nStopping ingestion and draining accepted events...")
        await pipeline.stop()
        final_stored_count = pipeline.stored_trade_count

        print("\nFINAL INGESTION SUMMARY")
        print("=" * 70)
        print(f"Received trades:          {received_count}")
        print(f"Stored trades:            {final_stored_count}")
        print(f"Database:                 {database_path}")
        print(f"Remaining missing IDs:    {pipeline.sequence_snapshot(INSTRUMENT_ID).missing_count}")
        print("\nFINAL HISTORICAL RECOVERY")
        print_recovery_status(coordinator)
        print("\nFINAL CONNECTION HEALTH")
        print_connection_status(provider)
        await pipeline.close()
        print("Pipeline stopped.")
        print("=" * 70)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nLive ingestion interrupted by user.")
