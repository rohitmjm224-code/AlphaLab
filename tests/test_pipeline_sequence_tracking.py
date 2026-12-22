
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.events.sequence_tracker import SequenceStatus


def make_event(trade_id: str) -> TradeEvent:
    timestamp = datetime.now(timezone.utc)

    return TradeEvent(
        instrument_id="BTC/USDT",
        venue="BINANCE",
        price=Decimal("50000"),
        quantity=Decimal("0.01"),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp + timedelta(milliseconds=10),
        buyer_is_maker=True,
    )


def test_pipeline_tracks_in_order_trades():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()

        await pipeline.publish(make_event("100"))
        await pipeline.publish(make_event("101"))
        await pipeline.publish(make_event("102"))

        await pipeline.wait_until_idle()

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.highest_trade_id == 102
        assert snapshot.total_observations == 3
        assert snapshot.in_order_count == 2
        assert snapshot.gap_detection_count == 0
        assert snapshot.missing_count == 0

        await pipeline.close()

    asyncio.run(scenario())


def test_pipeline_detects_gap_and_late_trade():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()

        await pipeline.publish(make_event("100"))
        await pipeline.publish(make_event("101"))
        await pipeline.publish(make_event("104"))

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.highest_trade_id == 104
        assert snapshot.gap_detection_count == 1
        assert snapshot.missing_ranges == ((102, 103),)
        assert snapshot.missing_count == 2

        await pipeline.publish(make_event("102"))
        await pipeline.wait_until_idle()

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.late_trade_count == 1
        assert snapshot.missing_ranges == ((103, 103),)
        assert snapshot.missing_count == 1

        await pipeline.close()

    asyncio.run(scenario())


def test_pipeline_detects_duplicate_trade_id():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()

        await pipeline.publish(make_event("100"))
        await pipeline.publish(make_event("101"))
        await pipeline.publish(make_event("101"))

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.duplicate_count == 1
        assert snapshot.total_observations == 3

        await pipeline.close()

    asyncio.run(scenario())


def test_non_numeric_trade_ids_do_not_break_pipeline():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()
        await pipeline.publish(make_event("trade-1"))
        await pipeline.wait_until_idle()

        assert pipeline.sequence_tracking_skipped_count == 1
        assert pipeline.snapshot("BTC/USDT").trade_count == 1
        assert pipeline.sequence_snapshot(
            "BTC/USDT"
        ).highest_trade_id is None

        await pipeline.close()

    asyncio.run(scenario())


def test_sequence_tracking_follows_publish_order_with_multiple_workers():
    async def scenario():
        pipeline = MarketDataPipeline(worker_count=3)

        await pipeline.start()

        for trade_id in ("200", "201", "202", "203", "204"):
            await pipeline.publish(make_event(trade_id))

        await pipeline.wait_until_idle()

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.highest_trade_id == 204
        assert snapshot.total_observations == 5
        assert snapshot.in_order_count == 4
        assert snapshot.gap_detection_count == 0
        assert snapshot.missing_count == 0

        await pipeline.close()

    asyncio.run(scenario())


def test_rejected_publish_does_not_update_sequence_tracker():
    async def scenario():
        pipeline = MarketDataPipeline()

        try:
            await pipeline.publish(make_event("100"))
        except RuntimeError:
            pass
        else:
            raise AssertionError("Publishing before start should fail")

        snapshot = pipeline.sequence_snapshot("BTC/USDT")

        assert snapshot.total_observations == 0
        assert snapshot.highest_trade_id is None

        await pipeline.close()

    asyncio.run(scenario())
