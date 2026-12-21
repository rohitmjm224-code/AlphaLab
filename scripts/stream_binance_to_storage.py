
"""Stream live Binance trades into AlphaLab's persistent pipeline."""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from market_data.providers.binance import BinanceTradeStream
from core.events.pipeline import MarketDataPipeline


SYMBOL = "BTCUSDT"
REPORT_INTERVAL_SECONDS = 5


async def main() -> None:
    """Run the live Binance-to-SQLite ingestion workflow."""

    database_path = PROJECT_ROOT / "data" / "market_data.db"

    pipeline = MarketDataPipeline(
        max_queue_size=10_000,
        worker_count=1,
        window_seconds=60,
        database_path=database_path,
    )

    provider = BinanceTradeStream()

    received_count = 0
    last_report = time.monotonic()
    final_stored_count = 0

    print("=" * 65)
    print("ALPHALAB 2.0 — LIVE MARKET DATA INGESTION")
    print("=" * 65)
    print("Exchange:       Binance Spot")
    print(f"Symbol:         {SYMBOL}")
    print("Instrument ID:  BINANCE:BTCUSDT")
    print(f"Database:       {database_path}")
    print("Storage:        SQLite")
    print("Press Ctrl+C to stop.")
    print("=" * 65)

    await pipeline.start()

    try:
        async for event in provider.stream_trades(SYMBOL):
            await pipeline.publish(event)
            received_count += 1

            print(
                f"TRADE | "
                f"Price: {event.price} | "
                f"Quantity: {event.quantity} | "
                f"Trade ID: {event.trade_id}"
            )

            now = time.monotonic()

            if now - last_report >= REPORT_INTERVAL_SECONDS:
                await pipeline.wait_until_idle()

                snapshot = pipeline.snapshot(event.instrument_id)
                metrics = pipeline.metrics

                print("\n" + "-" * 65)
                print("PIPELINE STATUS")
                print("-" * 65)
                print(f"Received trades:    {received_count}")
                print(f"Processed trades:   {metrics.processor.processed}")
                print(f"Failed events:      {metrics.processor.failed}")
                print(f"Stored trades:      {pipeline.stored_trade_count}")
                print(f"Queue size:         {metrics.queue.current_size}")
                print(f"Total instrument trades: {snapshot.trade_count}")
                print(f"VWAP:               {snapshot.vwap}")
                print(
                    f"Rolling trade rate: "
                    f"{snapshot.trades_per_second:.2f}/sec"
                )
                print("-" * 65 + "\n")

                last_report = now

    finally:
        print("\nStopping ingestion and draining accepted events...")

        await pipeline.stop()
        final_stored_count = pipeline.stored_trade_count
        await pipeline.close()

        print("\nFINAL INGESTION SUMMARY")
        print("=" * 65)
        print(f"Received trades:  {received_count}")
        print(f"Stored trades:    {final_stored_count}")
        print(f"Database:         {database_path}")
        print("Pipeline stopped.")
        print("=" * 65)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nLive ingestion interrupted by user.")
