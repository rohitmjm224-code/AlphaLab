"""Tests for bounded, resumable Binance historical recovery."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.sequence_tracker import TradeSequenceTracker
from core.storage.sqlite_trade_store import SQLiteTradeStore
from market_data.recovery.binance_historical import BinanceTradeRecovery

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


class FakeClient:
    def __init__(self, first_id: int, last_id: int):
        self.first_id = first_id
        self.last_id = last_id
        self.calls = []

    async def fetch_trades(self, symbol, from_id, limit):
        self.calls.append((symbol, from_id, limit))
        end = min(self.last_id, from_id + limit - 1)
        return [raw(i) for i in range(from_id, end + 1)]


def make_recovery(tmp_path, budget=3, batch_size=2):
    tracker = TradeSequenceTracker()
    tracker.observe(event(100))
    tracker.observe(event(110))
    client = FakeClient(101, 109)
    store = SQLiteTradeStore(tmp_path / "bounded.db")
    recovery = BinanceTradeRecovery(
        client=client,
        store=store,
        tracker=tracker,
        symbol="BTCUSDT",
        batch_size=batch_size,
        max_ids_per_run=budget,
    )
    return tracker, client, store, recovery


def test_recovery_never_exceeds_configured_budget(tmp_path):
    async def scenario():
        tracker, client, store, recovery = make_recovery(tmp_path, budget=3, batch_size=2)
        try:
            result = await recovery.recover_missing(INSTRUMENT_ID)
            assert result.requested_ids == 9
            assert result.attempted_ids == 3
            assert result.deferred_ids == 6
            assert result.recovered_ids == 3
            assert result.inserted_events == 3
            assert result.unresolved_ids == 6
            assert [call[2] for call in client.calls] == [2, 1]
            assert sum(call[2] for call in client.calls) == 3
            assert store.count(INSTRUMENT_ID) == 3
        finally:
            store.close()

    asyncio.run(scenario())


def test_recovery_resumes_from_remaining_gap_on_next_call(tmp_path):
    async def scenario():
        tracker, client, store, recovery = make_recovery(tmp_path, budget=3, batch_size=2)
        try:
            first = await recovery.recover_missing(INSTRUMENT_ID)
            second = await recovery.recover_missing(INSTRUMENT_ID)
            third = await recovery.recover_missing(INSTRUMENT_ID)

            assert first.recovered_ids == 3
            assert second.recovered_ids == 3
            assert third.recovered_ids == 3
            assert third.unresolved_ids == 0
            assert tracker.snapshot(INSTRUMENT_ID).missing_count == 0
            assert store.count(INSTRUMENT_ID) == 9
            assert [call[1] for call in client.calls] == [101, 103, 104, 106, 107, 109]
        finally:
            store.close()

    asyncio.run(scenario())


def test_per_call_budget_override_can_only_reduce_configured_budget(tmp_path):
    async def scenario():
        tracker, client, store, recovery = make_recovery(tmp_path, budget=5, batch_size=5)
        try:
            result = await recovery.recover_missing(INSTRUMENT_ID, max_ids=2)
            assert result.attempted_ids == 2
            assert result.deferred_ids == 7
            assert sum(call[2] for call in client.calls) == 2
        finally:
            store.close()

    asyncio.run(scenario())


def test_invalid_recovery_budget_is_rejected(tmp_path):
    tracker = TradeSequenceTracker()
    client = FakeClient(101, 109)
    with SQLiteTradeStore(tmp_path / "invalid_budget.db") as store:
        for invalid in (0, -1, True, 1.5):
            with pytest.raises(ValueError, match="max_ids_per_run"):
                BinanceTradeRecovery(
                    client=client,
                    store=store,
                    tracker=tracker,
                    symbol="BTCUSDT",
                    max_ids_per_run=invalid,
                )
