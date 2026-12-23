"""Tests for the separate reconnect recovery budget."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.recovery.binance_historical import (
    BinanceRateLimitError,
    BinanceTradeRecovery,
)
from market_data.recovery.coordinator import MarketDataRecoveryCoordinator

INSTRUMENT = "BINANCE:BTCUSDT"


def make_event(trade_id):
    now = datetime.now(timezone.utc)
    return TradeEvent(
        instrument_id=INSTRUMENT,
        venue="BINANCE",
        price=Decimal("1"),
        quantity=Decimal("1"),
        trade_id=str(trade_id),
        exchange_timestamp=now,
        received_timestamp=now,
        buyer_is_maker=True,
    )


class FakeClient:
    def __init__(self, errors=()):
        self.errors = list(errors)
        self.calls = []

    async def fetch_trades(self, symbol, from_id, limit):
        self.calls.append((from_id, limit))
        error = self.errors.pop(0) if self.errors else None
        if error is not None:
            raise error
        return [
            {"id": i, "time": 0, "price": "1", "qty": "1", "isBuyerMaker": True}
            for i in range(from_id, from_id + limit)
        ]


class Metrics:
    reconnects = 0


class ReconnectingProvider:
    """Yield each ID, registering a reconnect before every ID after the first."""

    def __init__(self, ids):
        self.ids = ids
        self.connection_metrics = Metrics()

    async def stream_trades(self, symbol):
        for index, trade_id in enumerate(self.ids):
            self.connection_metrics.reconnects = index
            yield make_event(trade_id)


def run_scenario(tmp_path, ids, errors=(), reconnect_budget=100):
    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "trades.db")
        # An old backlog (2..4999) larger than the backfill budget.
        pipeline.trade_store.save(make_event(1))
        pipeline.trade_store.save(make_event(5000))
        await pipeline.start()
        client = FakeClient(errors)
        recovery = BinanceTradeRecovery(
            client,
            pipeline.trade_store,
            pipeline.sequence_tracker,
            "BTCUSDT",
            max_ids_per_run=100,
        )
        coordinator = MarketDataRecoveryCoordinator(
            pipeline,
            ReconnectingProvider(ids),
            recovery,
            INSTRUMENT,
            reconnect_budget=reconnect_budget,
        )
        try:
            await coordinator.run()
            ranges = pipeline.sequence_snapshot(INSTRUMENT).missing_ranges
        finally:
            await pipeline.close()
        return client.calls, ranges, coordinator

    return asyncio.run(scenario())


def test_reconnect_gap_is_recovered_after_backfill_budget_is_spent(tmp_path):
    calls, ranges, coordinator = run_scenario(tmp_path, [6000, 6051])

    assert calls == [(2, 100), (6001, 50)]
    # The old backlog and the restart gap never use the reconnect budget.
    assert ranges == ((102, 4999), (5001, 5999))
    assert coordinator.reconnect_budget_remaining == 50


def test_reconnect_budget_is_shared_across_reconnects(tmp_path):
    calls, ranges, coordinator = run_scenario(tmp_path, [6000, 6081, 6162])

    assert calls == [(2, 100), (6001, 80), (6082, 20)]
    assert ranges[-1] == (6102, 6161)
    assert coordinator.reconnect_budget_remaining == 0


def test_failed_reconnect_request_consumes_the_budget(tmp_path):
    calls, _, coordinator = run_scenario(
        tmp_path, [6000, 6051, 6102], errors=[None, RuntimeError("outage")]
    )

    assert calls == [(2, 100), (6001, 50)]
    assert coordinator.reconnect_budget_remaining == 0


def test_rate_limit_stops_all_recovery(tmp_path):
    calls, _, coordinator = run_scenario(
        tmp_path, [6000, 6051], errors=[BinanceRateLimitError("HTTP 429")]
    )

    assert calls == [(2, 100)]
    assert coordinator.recovery_halted


def test_reconnect_budget_cannot_exceed_the_per_call_limit(tmp_path):
    try:
        run_scenario(tmp_path, [6000], reconnect_budget=101)
    except ValueError as exc:
        assert "reconnect_budget" in str(exc)
    else:
        raise AssertionError("Expected ValueError")
