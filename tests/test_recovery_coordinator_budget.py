"""Tests for coordinator-wide recovery budgets."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.recovery.binance_historical import BinanceTradeRecovery
from market_data.recovery.coordinator import MarketDataRecoveryCoordinator

INSTRUMENT_ID = "BINANCE:BTCUSDT"
NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def event(trade_id: int) -> TradeEvent:
    return TradeEvent(
        instrument_id=INSTRUMENT_ID,
        venue="BINANCE",
        price=Decimal("50000"),
        quantity=Decimal("0.01"),
        trade_id=str(trade_id),
        exchange_timestamp=NOW,
        received_timestamp=NOW,
        buyer_is_maker=True,
    )


def raw(trade_id: int) -> dict:
    return {
        "id": trade_id,
        "price": "50000",
        "qty": "0.01",
        "time": 1797854400000,
        "isBuyerMaker": True,
    }


class Client:
    def __init__(self):
        self.calls = []

    async def fetch_trades(self, symbol, from_id, limit):
        self.calls.append((symbol, from_id, limit))
        return [raw(i) for i in range(from_id, from_id + limit)]


class Provider:
    def __init__(self):
        self.connection_metrics = SimpleNamespace(reconnects=0)

    async def stream_trades(self, symbol):
        assert symbol == "BTCUSDT"
        if False:
            yield None


def test_coordinator_applies_one_total_budget_across_recovery_attempts(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "coordinator_budget.db")
        await pipeline.start()
        await pipeline.publish(event(100))
        await pipeline.publish(event(110))
        await pipeline.wait_until_idle()

        client = Client()
        recovery = BinanceTradeRecovery(
            client=client,
            store=pipeline.trade_store,
            tracker=pipeline.sequence_tracker,
            symbol="BTCUSDT",
            batch_size=2,
            max_ids_per_run=3,
        )
        coordinator = MarketDataRecoveryCoordinator(
            pipeline=pipeline,
            provider=Provider(),
            recovery=recovery,
            instrument_id=INSTRUMENT_ID,
        )

        try:
            first = await coordinator.recover_pending_gaps()
            assert first is not None
            assert first.attempted_ids == 3
            assert coordinator.recovery_budget_remaining == 0

            # A second attempt cannot exceed or reset this run's total budget.
            second = await coordinator.recover_pending_gaps()
            assert second is None
            assert coordinator.recovery_attempts == 1
            assert sum(call[2] for call in client.calls) == 3
        finally:
            await pipeline.close()

    asyncio.run(scenario())
