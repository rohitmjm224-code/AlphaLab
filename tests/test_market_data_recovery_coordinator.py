"""End-to-end tests for restart and reconnect historical recovery."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.recovery.binance_historical import BinanceTradeRecovery
from market_data.recovery.coordinator import MarketDataRecoveryCoordinator

INSTRUMENT_ID = "BINANCE:BTCUSDT"
TIMESTAMP = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
TIMESTAMP_MS = 1797854400000


def make_event(trade_id: int | str) -> TradeEvent:
    return TradeEvent(
        instrument_id=INSTRUMENT_ID,
        venue="BINANCE",
        price=Decimal("90000"),
        quantity=Decimal("0.01"),
        trade_id=str(trade_id),
        exchange_timestamp=TIMESTAMP,
        received_timestamp=TIMESTAMP,
        buyer_is_maker=False,
    )


def make_raw_trade(trade_id: int) -> dict:
    return {
        "id": trade_id,
        "price": "90000",
        "qty": "0.01",
        "time": TIMESTAMP_MS,
        "isBuyerMaker": False,
    }


class FakeHistoricalClient:
    def __init__(self, trades_by_id: dict[int, dict]) -> None:
        self.trades_by_id = trades_by_id
        self.calls: list[tuple[str, int, int]] = []

    async def fetch_trades(self, symbol: str, from_id: int, limit: int) -> list[dict]:
        self.calls.append((symbol, from_id, limit))
        return [
            self.trades_by_id[trade_id]
            for trade_id in sorted(self.trades_by_id)
            if from_id <= trade_id < from_id + limit
        ]


class FakeReconnectingProvider:
    def __init__(self, events: list[TradeEvent], reconnects_before_events: list[int]):
        self.events = events
        self.reconnects_before_events = reconnects_before_events
        self.connection_metrics = SimpleNamespace(reconnects=0)

    async def stream_trades(self, symbol: str):
        assert symbol == "BTCUSDT"
        for event, reconnect_count in zip(self.events, self.reconnects_before_events):
            self.connection_metrics.reconnects = reconnect_count
            yield event


def build_coordinator(pipeline, provider, client):
    assert pipeline.trade_store is not None
    recovery = BinanceTradeRecovery(
        client=client,
        store=pipeline.trade_store,
        tracker=pipeline.sequence_tracker,
        symbol="BTCUSDT",
        batch_size=100,
    )
    return MarketDataRecoveryCoordinator(
        pipeline=pipeline,
        provider=provider,
        recovery=recovery,
        instrument_id=INSTRUMENT_ID,
    )


def test_restart_reconstructs_and_recovers_persisted_gap(tmp_path):
    async def scenario():
        database_path = tmp_path / "restart_recovery.db"

        first = MarketDataPipeline(database_path=database_path)
        await first.start()
        await first.publish(make_event(101))
        await first.publish(make_event(104))
        await first.wait_until_idle()
        assert first.sequence_snapshot(INSTRUMENT_ID).missing_ranges == ((102, 103),)
        await first.close()

        second = MarketDataPipeline(database_path=database_path)
        await second.start()
        assert second.sequence_snapshot(INSTRUMENT_ID).missing_ranges == ((102, 103),)

        client = FakeHistoricalClient({
            102: make_raw_trade(102),
            103: make_raw_trade(103),
        })
        provider = FakeReconnectingProvider([], [])
        coordinator = build_coordinator(second, provider, client)

        try:
            await coordinator.run()

            snapshot = second.sequence_snapshot(INSTRUMENT_ID)
            assert snapshot.highest_trade_id == 104
            assert snapshot.missing_ranges == ()
            assert snapshot.missing_count == 0
            assert coordinator.recovery_attempts == 1
            assert coordinator.last_recovery_error is None
            assert coordinator.last_recovery_result is not None
            assert coordinator.last_recovery_result.inserted_events == 2

            stored = second.get_stored_trades(INSTRUMENT_ID)
            assert sorted(int(event.trade_id) for event in stored) == [101, 102, 103, 104]
            assert second.stored_trade_count == 4
        finally:
            await second.close()

    asyncio.run(scenario())


def test_reconnect_gap_is_recovered_after_post_reconnect_trade_is_persisted(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "reconnect.db")
        await pipeline.start()

        # The live stream begins with 101. After a simulated reconnect, the
        # next received trade is 104, exposing the missing IDs 102 and 103.
        provider = FakeReconnectingProvider(
            events=[make_event(101), make_event(104)],
            reconnects_before_events=[0, 1],
        )
        client = FakeHistoricalClient({
            102: make_raw_trade(102),
            103: make_raw_trade(103),
        })
        coordinator = build_coordinator(pipeline, provider, client)

        try:
            await coordinator.run()
            snapshot = pipeline.sequence_snapshot(INSTRUMENT_ID)
            assert snapshot.highest_trade_id == 104
            assert snapshot.missing_ranges == ()
            assert snapshot.late_trade_count == 2
            assert coordinator.recovery_attempts == 1
            assert client.calls == [("BTCUSDT", 102, 2)]

            stored = pipeline.get_stored_trades(INSTRUMENT_ID)
            assert sorted(int(event.trade_id) for event in stored) == [101, 102, 103, 104]
            assert pipeline.stored_trade_count == 4
        finally:
            await pipeline.close()

    asyncio.run(scenario())


def test_no_gap_means_no_historical_api_call(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "no_gap.db")
        await pipeline.start()
        provider = FakeReconnectingProvider([make_event(101)], [0])
        client = FakeHistoricalClient({})
        coordinator = build_coordinator(pipeline, provider, client)

        try:
            await coordinator.run()
            assert coordinator.recovery_attempts == 0
            assert client.calls == []
        finally:
            await pipeline.close()

    asyncio.run(scenario())


def test_recovery_failure_does_not_stop_live_stream(tmp_path):
    class FailingClient:
        async def fetch_trades(self, symbol: str, from_id: int, limit: int):
            raise RuntimeError("simulated historical API outage")

    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "failure.db")
        await pipeline.start()
        provider = FakeReconnectingProvider(
            [make_event(101), make_event(104), make_event(105)],
            [0, 1, 1],
        )
        coordinator = build_coordinator(pipeline, provider, FailingClient())

        try:
            await coordinator.run()
            assert pipeline.sequence_snapshot(INSTRUMENT_ID).missing_ranges == ((102, 103),)
            assert pipeline.sequence_snapshot(INSTRUMENT_ID).highest_trade_id == 105
            assert coordinator.recovery_attempts == 1
            assert "simulated historical API outage" in coordinator.last_recovery_error
            assert pipeline.stored_trade_count == 3
        finally:
            await pipeline.close()

    asyncio.run(scenario())


def test_coordinator_requires_shared_pipeline_store_and_tracker(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "shared.db")
        await pipeline.start()
        provider = FakeReconnectingProvider([], [])
        client = FakeHistoricalClient({})

        from core.events.sequence_tracker import TradeSequenceTracker
        from core.storage.sqlite_trade_store import SQLiteTradeStore

        with SQLiteTradeStore(tmp_path / "other.db") as other_store:
            wrong_recovery = BinanceTradeRecovery(
                client=client,
                store=other_store,
                tracker=TradeSequenceTracker(),
                symbol="BTCUSDT",
            )
            try:
                try:
                    MarketDataRecoveryCoordinator(
                        pipeline, provider, wrong_recovery, INSTRUMENT_ID
                    )
                except ValueError as exc:
                    assert "exact trade store" in str(exc)
                else:
                    raise AssertionError("Expected mismatched store to be rejected")
            finally:
                await pipeline.close()

    asyncio.run(scenario())
