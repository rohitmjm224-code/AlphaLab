
"""Tests for the integrated market-data ingestion pipeline."""

import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline


def make_event(
    instrument_id: str = "BTCUSDT",
    price: str = "50000",
    quantity: str = "0.01",
    trade_id: str = "trade-1",
    seconds_offset: int = 0,
) -> TradeEvent:
    """Build a deterministic trade event for pipeline tests."""

    timestamp = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    timestamp += timedelta(seconds=seconds_offset)

    return TradeEvent(
        instrument_id=instrument_id,
        venue="BINANCE",
        price=Decimal(price),
        quantity=Decimal(quantity),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp + timedelta(milliseconds=50),
        buyer_is_maker=False,
    )


def test_pipeline_requires_start_before_publish():
    async def scenario():
        pipeline = MarketDataPipeline()

        with pytest.raises(RuntimeError, match="not running"):
            await pipeline.publish(make_event())

    asyncio.run(scenario())


def test_pipeline_processes_a_published_event():
    async def scenario():
        pipeline = MarketDataPipeline(window_seconds=10)

        await pipeline.start()
        await pipeline.publish(make_event())
        await pipeline.wait_until_idle()

        snapshot = pipeline.snapshot("BTCUSDT")

        assert snapshot.trade_count == 1
        assert snapshot.total_quantity == Decimal("0.01")
        assert snapshot.total_notional == Decimal("500.00")
        assert snapshot.vwap == Decimal("50000")
        assert snapshot.window_trade_count == 1

        await pipeline.stop()

    asyncio.run(scenario())


def test_pipeline_aggregates_multiple_events():
    async def scenario():
        pipeline = MarketDataPipeline(window_seconds=10)

        await pipeline.start()

        await pipeline.publish(
            make_event(
                price="50000",
                quantity="0.01",
                trade_id="trade-1",
                seconds_offset=0,
            )
        )
        await pipeline.publish(
            make_event(
                price="51000",
                quantity="0.02",
                trade_id="trade-2",
                seconds_offset=1,
            )
        )

        await pipeline.wait_until_idle()

        snapshot = pipeline.snapshot("BTCUSDT")

        assert snapshot.trade_count == 2
        assert snapshot.total_quantity == Decimal("0.03")
        assert snapshot.total_notional == Decimal("1520.00")
        assert snapshot.vwap == (
            Decimal("1520.00") / Decimal("0.03")
        )

        await pipeline.stop()

    asyncio.run(scenario())


def test_pipeline_tracks_multiple_instruments():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()

        await pipeline.publish(
            make_event(
                instrument_id="BTCUSDT",
                trade_id="btc-1",
            )
        )
        await pipeline.publish(
            make_event(
                instrument_id="ETHUSDT",
                price="3000",
                quantity="0.5",
                trade_id="eth-1",
            )
        )

        await pipeline.wait_until_idle()

        assert pipeline.snapshot("BTCUSDT").trade_count == 1
        assert pipeline.snapshot("ETHUSDT").trade_count == 1
        assert pipeline.metrics.instrument_count == 2
        assert set(pipeline.snapshots()) == {"BTCUSDT", "ETHUSDT"}

        await pipeline.stop()

    asyncio.run(scenario())


def test_pipeline_exposes_queue_and_processor_metrics():
    async def scenario():
        pipeline = MarketDataPipeline(
            max_queue_size=20,
            worker_count=2,
        )

        await pipeline.start()

        for index in range(5):
            await pipeline.publish(
                make_event(trade_id=f"trade-{index}")
            )

        await pipeline.wait_until_idle()

        metrics = pipeline.metrics

        assert metrics.queue.published == 5
        assert metrics.queue.consumed == 5
        assert metrics.queue.capacity == 20
        assert metrics.processor.processed == 5
        assert metrics.processor.failed == 0
        assert metrics.processor.total_workers == 2
        assert metrics.processor.running is True

        await pipeline.stop()

        assert pipeline.metrics.processor.running is False
        assert pipeline.is_running is False

    asyncio.run(scenario())


def test_pipeline_stop_drains_accepted_events():
    async def scenario():
        pipeline = MarketDataPipeline(worker_count=2)

        await pipeline.start()

        for index in range(25):
            await pipeline.publish(
                make_event(trade_id=f"trade-{index}")
            )

        await pipeline.stop()

        snapshot = pipeline.snapshot("BTCUSDT")
        metrics = pipeline.metrics

        assert snapshot.trade_count == 25
        assert metrics.processor.processed == 25
        assert metrics.processor.failed == 0
        assert metrics.queue.current_size == 0
        assert metrics.processor.running is False

    asyncio.run(scenario())


def test_pipeline_rejects_publish_after_stop():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()
        await pipeline.stop()

        with pytest.raises(RuntimeError, match="not running"):
            await pipeline.publish(make_event())

    asyncio.run(scenario())


def test_pipeline_stop_is_safe_to_call_twice():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()
        await pipeline.publish(make_event())

        await pipeline.stop()
        await pipeline.stop()

        assert pipeline.snapshot("BTCUSDT").trade_count == 1
        assert pipeline.is_running is False

    asyncio.run(scenario())


def test_pipeline_can_restart_after_stop():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()
        await pipeline.publish(
            make_event(trade_id="trade-1")
        )
        await pipeline.stop()

        await pipeline.start()
        await pipeline.publish(
            make_event(
                trade_id="trade-2",
                seconds_offset=1,
            )
        )
        await pipeline.stop()

        snapshot = pipeline.snapshot("BTCUSDT")

        assert snapshot.trade_count == 2
        assert pipeline.metrics.processor.processed == 2

    asyncio.run(scenario())


def test_pipeline_rejects_invalid_event_type():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()

        with pytest.raises(TypeError, match="TradeEvent"):
            await pipeline.publish("not a trade event")

        await pipeline.stop()

    asyncio.run(scenario())


def test_pipeline_applies_queue_backpressure():
    async def scenario():
        pipeline = MarketDataPipeline(max_queue_size=1)

        # The queue's bounded capacity is configured and exposed.
        assert pipeline.metrics.queue.capacity == 1

        await pipeline.start()
        await pipeline.publish(make_event())
        await pipeline.wait_until_idle()

        assert pipeline.metrics.queue.published == 1
        assert pipeline.metrics.queue.consumed == 1

        await pipeline.stop()

    asyncio.run(scenario())
