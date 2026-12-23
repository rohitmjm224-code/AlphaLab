"""A cancelled worker must not lose the event it was processing."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent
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


def make_handler(blocked, done):
    """Block forever on the first attempt at event "1"."""
    attempts = []

    async def handler(event):
        attempts.append(event.trade_id)
        if event.trade_id == "1" and attempts.count("1") == 1:
            blocked.set()
            await asyncio.Event().wait()
        done.append(event.trade_id)

    return handler


async def cancel(task):
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def test_event_survives_cancellation_with_a_full_queue_and_restart():
    async def scenario():
        queue = AsyncEventQueue(maxsize=1)
        blocked, done = asyncio.Event(), []
        processor = EventProcessor(queue, make_handler(blocked, done))
        await processor.start()
        await queue.put(make_event("1"))
        await asyncio.wait_for(blocked.wait(), 1)
        await queue.put(make_event("2"))  # fills the queue
        await cancel(processor._tasks[0])

        assert queue.size == 2
        await processor.start()
        await asyncio.wait_for(processor.wait_until_idle(), 1)
        assert sorted(done) == ["1", "2"]

        # Capacity is back to one afterwards.
        await processor.stop()
        await asyncio.wait_for(queue.put(make_event("3")), 1)
        blocked_put = asyncio.create_task(queue.put(make_event("4")))
        await asyncio.sleep(0)
        assert not blocked_put.done()
        await cancel(blocked_put)

    asyncio.run(scenario())


def test_another_worker_picks_up_the_interrupted_event():
    async def scenario():
        queue = AsyncEventQueue(maxsize=2)
        blocked, done = asyncio.Event(), []
        processor = EventProcessor(queue, make_handler(blocked, done), worker_count=2)
        await processor.start()
        await queue.put(make_event("1"))
        await asyncio.wait_for(blocked.wait(), 1)
        busy = processor._tasks[0]
        await cancel(busy)

        await asyncio.wait_for(processor.wait_until_idle(), 1)
        assert done == ["1"]
        await asyncio.wait_for(processor.stop(), 1)

    asyncio.run(scenario())


def test_stop_fails_instead_of_hanging_when_no_worker_can_drain():
    async def scenario():
        queue = AsyncEventQueue(maxsize=1)
        blocked, done = asyncio.Event(), []
        processor = EventProcessor(queue, make_handler(blocked, done))
        await processor.start()
        await queue.put(make_event("1"))
        await asyncio.wait_for(blocked.wait(), 1)
        await cancel(processor._tasks[0])

        try:
            await asyncio.wait_for(processor.stop(), 1)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Expected RuntimeError")

    asyncio.run(scenario())
