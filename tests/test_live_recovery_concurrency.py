
"""Integration tests for concurrent live ingestion and historical recovery."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.events.sequence_tracker import SequenceStatus
from market_data.recovery.binance_historical import BinanceTradeRecovery


INSTRUMENT_ID = "BINANCE:BTCUSDT"
TIMESTAMP = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
TIMESTAMP_MS = 1797854400000


def make_event(trade_id: str) -> TradeEvent:
    """Create a live trade event."""

    return TradeEvent(
        instrument_id=INSTRUMENT_ID,
        venue="BINANCE",
        price=Decimal("90000"),
        quantity=Decimal("0.01"),
        trade_id=trade_id,
        exchange_timestamp=TIMESTAMP,
        received_timestamp=TIMESTAMP,
        buyer_is_maker=False,
    )


def make_historical_trade(trade_id: int) -> dict:
    """Create a Binance historical trade response record."""

    return {
        "id": trade_id,
        "price": "90000",
        "qty": "0.01",
        "time": TIMESTAMP_MS,
        "isBuyerMaker": False,
    }


class LiveArrivalDuringRecoveryClient:
    """Fake Binance client that injects a live trade during recovery."""

    def __init__(self, pipeline: MarketDataPipeline) -> None:
        self.pipeline = pipeline
        self.calls = 0

    async def fetch_trades(
        self,
        symbol: str,
        from_id: int,
        limit: int,
    ) -> list[dict]:
        self.calls += 1

        assert symbol == "BTCUSDT"
        assert from_id == 102
        assert limit == 2

        # Trade 102 arrives through the live pipeline while the
        # historical recovery request is in progress.
        await self.pipeline.publish(make_event("102"))
        await self.pipeline.wait_until_idle()

        # The REST response also contains trade 102, followed by 103.
        return [
            make_historical_trade(102),
            make_historical_trade(103),
        ]


def test_live_trade_arriving_during_recovery_is_not_duplicated(tmp_path):
    """Live and historical copies must resolve a gap without duplicate rows."""

    async def scenario() -> None:
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "live_recovery.db",
            worker_count=1,
        )

        await pipeline.start()

        try:
            # Establish the sequence and create a gap for 102 and 103.
            await pipeline.publish(make_event("101"))
            await pipeline.publish(make_event("104"))
            await pipeline.wait_until_idle()

            initial_snapshot = pipeline.sequence_snapshot(INSTRUMENT_ID)

            assert initial_snapshot.missing_ranges == ((102, 103),)

            assert pipeline.trade_store is not None

            client = LiveArrivalDuringRecoveryClient(pipeline)

            recovery = BinanceTradeRecovery(
                client=client,
                store=pipeline.trade_store,
                tracker=pipeline.sequence_tracker,
                symbol="BTCUSDT",
                batch_size=2,
            )

            # Confirm recovery uses the exact same objects as the pipeline.
            assert recovery.store is pipeline.trade_store
            assert recovery.tracker is pipeline.sequence_tracker

            result = await recovery.recover_missing(INSTRUMENT_ID)

            final_snapshot = pipeline.sequence_snapshot(INSTRUMENT_ID)

            assert client.calls == 1

            # Both missing IDs have now been observed.
            assert final_snapshot.missing_count == 0
            assert final_snapshot.missing_ranges == ()

            # Live trade 102 resolves the gap first. Its historical copy
            # is classified as a duplicate. Historical trade 103 resolves
            # the remaining gap.
            assert final_snapshot.late_trade_count == 2
            assert final_snapshot.duplicate_count == 1

            # Only 103 is newly inserted by recovery because 102 was
            # already persisted by the live pipeline.
            assert result.inserted_events == 1
            assert result.unresolved_ids == 0

            # The database contains 101, 102, 103 and 104 exactly once.
            stored_trades = pipeline.get_stored_trades(INSTRUMENT_ID)

            assert len(stored_trades) == 4
            assert sorted(
                int(event.trade_id) for event in stored_trades
            ) == [101, 102, 103, 104]

            assert pipeline.stored_trade_count == 4

        finally:
            await pipeline.close()

    asyncio.run(scenario())
