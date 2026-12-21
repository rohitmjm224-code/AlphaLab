
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent


def make_trade(trade_id: str = "trade-001") -> TradeEvent:
    now = datetime.now(timezone.utc)

    return TradeEvent(
        instrument_id="BTC/USDT",
        venue="BINANCE",
        price=Decimal("95000.50"),
        quantity=Decimal("0.01"),
        trade_id=trade_id,
        exchange_timestamp=now,
        received_timestamp=now,
        buyer_is_maker=False,
    )


def test_queue_initial_state():
    queue = AsyncEventQueue(maxsize=100)

    assert queue.size == 0
    assert queue.capacity == 100
    assert queue.is_empty
    assert not queue.is_full

    metrics = queue.metrics

    assert metrics.published == 0
    assert metrics.consumed == 0
    assert metrics.current_size == 0
    assert metrics.high_watermark == 0


def test_publish_and_receive_event():
    async def scenario():
        queue = AsyncEventQueue(maxsize=10)
        event = make_trade()

        await queue.put(event)

        assert queue.size == 1
        assert not queue.is_empty

        received = await queue.get()

        assert received == event
        assert queue.size == 0

        queue.task_done()
        await queue.join()

    asyncio.run(scenario())


def test_queue_preserves_fifo_order():
    async def scenario():
        queue = AsyncEventQueue(maxsize=10)

        events = [
            make_trade("trade-001"),
            make_trade("trade-002"),
            make_trade("trade-003"),
        ]

        for event in events:
            await queue.put(event)

        received_events = []

        for _ in range(3):
            received_events.append(await queue.get())
            queue.task_done()

        assert received_events == events
        await queue.join()

    asyncio.run(scenario())


def test_queue_enforces_capacity():
    async def scenario():
        queue = AsyncEventQueue(maxsize=2)

        await queue.put(make_trade("trade-001"))
        await queue.put(make_trade("trade-002"))

        assert queue.size == 2
        assert queue.is_full

    asyncio.run(scenario())


def test_producer_waits_when_queue_is_full():
    async def scenario():
        queue = AsyncEventQueue(maxsize=1)

        first = make_trade("trade-001")
        second = make_trade("trade-002")

        await queue.put(first)

        producer_task = asyncio.create_task(queue.put(second))

        await asyncio.sleep(0)

        assert not producer_task.done()
        assert queue.size == 1

        received = await queue.get()

        assert received == first
        queue.task_done()

        await producer_task

        assert queue.size == 1

        received = await queue.get()

        assert received == second
        queue.task_done()

        await queue.join()

    asyncio.run(scenario())


def test_metrics_track_queue_activity():
    async def scenario():
        queue = AsyncEventQueue(maxsize=5)

        await queue.put(make_trade("trade-001"))
        await queue.put(make_trade("trade-002"))
        await queue.put(make_trade("trade-003"))

        assert queue.metrics.published == 3
        assert queue.metrics.current_size == 3
        assert queue.metrics.high_watermark == 3

        first = await queue.get()
        assert first.trade_id == "trade-001"
        queue.task_done()

        assert queue.metrics.consumed == 1
        assert queue.metrics.current_size == 2

        # Complete the remaining two events.
        second = await queue.get()
        third = await queue.get()

        assert second.trade_id == "trade-002"
        assert third.trade_id == "trade-003"

        queue.task_done()
        queue.task_done()

        await queue.join()

    asyncio.run(scenario())


def test_queue_rejects_zero_capacity():
    with pytest.raises(ValueError):
        AsyncEventQueue(maxsize=0)


def test_queue_rejects_negative_capacity():
    with pytest.raises(ValueError):
        AsyncEventQueue(maxsize=-1)


def test_queue_rejects_non_integer_capacity():
    with pytest.raises(TypeError):
        AsyncEventQueue(maxsize=1.5)


def test_queue_rejects_invalid_event():
    async def scenario():
        queue = AsyncEventQueue(maxsize=10)

        with pytest.raises(TypeError):
            await queue.put("not a TradeEvent")

    asyncio.run(scenario())


def test_task_done_requires_matching_get():
    async def scenario():
        queue = AsyncEventQueue(maxsize=10)

        with pytest.raises(ValueError):
            queue.task_done()

    asyncio.run(scenario())


def test_multiple_events_can_be_processed():
    async def scenario():
        queue = AsyncEventQueue(maxsize=100)

        events = [
            make_trade(f"trade-{number}")
            for number in range(100)
        ]

        for event in events:
            await queue.put(event)

        processed = 0

        for _ in range(100):
            event = await queue.get()

            assert isinstance(event, TradeEvent)

            processed += 1
            queue.task_done()

        await queue.join()

        assert processed == 100
        assert queue.size == 0
        assert queue.metrics.published == 100
        assert queue.metrics.consumed == 100

    asyncio.run(scenario())
