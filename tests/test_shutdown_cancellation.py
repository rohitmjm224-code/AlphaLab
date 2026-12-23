"""A cancelled shutdown must be safe to call again."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.events.processor import EventProcessor


def make_event(trade_id):
    now = datetime.now(timezone.utc)
    return TradeEvent(
        instrument_id="BINANCE:BTCUSDT",
        venue="BINANCE",
        price=Decimal("1"),
        quantity=Decimal("1"),
        trade_id=trade_id,
        exchange_timestamp=now,
        received_timestamp=now,
        buyer_is_maker=True,
    )


async def cancel_while_draining(component):
    stopping = asyncio.create_task(component.stop())
    await asyncio.sleep(0.01)
    assert not stopping.done()
    stopping.cancel()
    await asyncio.gather(stopping, return_exceptions=True)


async def check_second_stop_drains(component, gate):
    retry = asyncio.create_task(component.stop())
    await asyncio.sleep(0.01)
    assert not retry.done(), "second stop() returned before the queue drained"
    gate.set()
    await asyncio.wait_for(retry, 1)


def test_processor_stop_can_be_retried_after_cancellation():
    async def scenario():
        gate = asyncio.Event()

        async def handler(event):
            await gate.wait()

        queue = AsyncEventQueue(maxsize=1)
        processor = EventProcessor(queue, handler)
        await processor.start()
        await queue.put(make_event("1"))

        await cancel_while_draining(processor)
        await check_second_stop_drains(processor, gate)

        assert processor.metrics.processed == 1
        assert processor.metrics.active_workers == 0
        await processor.start()
        await processor.stop()

    asyncio.run(scenario())


def test_pipeline_stop_can_be_retried_after_cancellation(tmp_path):
    async def scenario():
        gate = asyncio.Event()
        pipeline = MarketDataPipeline(database_path=tmp_path / "trades.db")
        original_handler = pipeline._processor._handler

        async def slow_handler(event):
            await gate.wait()
            await original_handler(event)

        pipeline._processor._handler = slow_handler
        await pipeline.start()
        await pipeline.publish(make_event("1"))

        await cancel_while_draining(pipeline)
        assert not pipeline.is_running  # no new events during shutdown
        await check_second_stop_drains(pipeline, gate)

        assert pipeline.stored_trade_count == 1
        assert pipeline.metrics.processor.active_workers == 0
        await pipeline.start()
        await pipeline.close()

    asyncio.run(scenario())
