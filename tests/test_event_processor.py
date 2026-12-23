
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent
from core.events.processor import EventProcessor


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


def test_processor_rejects_invalid_queue():
    async def handler(event):
        pass

    with pytest.raises(TypeError):
        EventProcessor(
            event_queue="invalid",
            handler=handler,
        )


def test_processor_rejects_invalid_handler():
    queue = AsyncEventQueue()

    with pytest.raises(TypeError):
        EventProcessor(queue, handler=None)


def test_processor_rejects_invalid_worker_count():
    queue = AsyncEventQueue()

    async def handler(event):
        pass

    with pytest.raises(ValueError):
        EventProcessor(queue, handler, worker_count=0)

    with pytest.raises(ValueError):
        EventProcessor(queue, handler, worker_count=-1)

    with pytest.raises(TypeError):
        EventProcessor(queue, handler, worker_count=1.5)

    with pytest.raises(TypeError):
        EventProcessor(queue, handler, worker_count=True)


def test_processor_initial_metrics():
    async def scenario():
        queue = AsyncEventQueue()

        async def handler(event):
            pass

        processor = EventProcessor(queue, handler, worker_count=3)
        metrics = processor.metrics

        assert metrics.processed == 0
        assert metrics.failed == 0
        assert metrics.retry_attempts == 0
        assert metrics.dead_lettered == 0
        assert metrics.active_workers == 0
        assert metrics.total_workers == 3
        assert not metrics.running
        assert processor.dead_letters == ()

    asyncio.run(scenario())


def test_processor_starts_configured_workers():
    async def scenario():
        queue = AsyncEventQueue()

        async def handler(event):
            pass

        processor = EventProcessor(queue, handler, worker_count=3)

        await processor.start()

        assert processor.metrics.running
        assert processor.metrics.active_workers == 3

        await processor.stop()

        assert not processor.metrics.running
        assert processor.metrics.active_workers == 0

    asyncio.run(scenario())


def test_processor_rejects_duplicate_start():
    async def scenario():
        queue = AsyncEventQueue()

        async def handler(event):
            pass

        processor = EventProcessor(queue, handler)

        await processor.start()

        with pytest.raises(RuntimeError):
            await processor.start()

        await processor.stop()

    asyncio.run(scenario())


def test_processor_processes_one_event():
    async def scenario():
        queue = AsyncEventQueue()
        received = []

        async def handler(event):
            received.append(event)

        processor = EventProcessor(queue, handler)

        await processor.start()
        event = make_trade()

        await queue.put(event)
        await processor.wait_until_idle()

        assert received == [event]
        assert processor.metrics.processed == 1
        assert processor.metrics.failed == 0
        assert processor.metrics.retry_attempts == 0

        await processor.stop()

    asyncio.run(scenario())


def test_processor_processes_multiple_events():
    async def scenario():
        queue = AsyncEventQueue(maxsize=100)
        received = []

        async def handler(event):
            received.append(event.trade_id)

        processor = EventProcessor(
            queue,
            handler,
            worker_count=3,
        )

        await processor.start()

        for number in range(50):
            await queue.put(make_trade(f"trade-{number}"))

        await processor.wait_until_idle()

        assert len(received) == 50
        assert len(set(received)) == 50
        assert processor.metrics.processed == 50
        assert processor.metrics.failed == 0

        await processor.stop()

    asyncio.run(scenario())


def test_processor_retries_transient_handler_failure():
    async def scenario():
        queue = AsyncEventQueue()
        attempts = {}

        async def handler(event):
            attempts[event.trade_id] = attempts.get(event.trade_id, 0) + 1

            if attempts[event.trade_id] < 3:
                raise ValueError("Temporary processing error")

        processor = EventProcessor(
            queue,
            handler,
            max_attempts=3,
            retry_base_delay=0,
        )

        await processor.start()
        await queue.put(make_trade("trade-retry"))
        await processor.wait_until_idle()

        assert attempts["trade-retry"] == 3
        assert processor.metrics.processed == 1
        assert processor.metrics.failed == 0
        assert processor.metrics.retry_attempts == 2
        assert processor.metrics.dead_lettered == 0
        assert processor.dead_letters == ()

        await processor.stop()

    asyncio.run(scenario())


def test_processor_moves_exhausted_event_to_dead_letter():
    async def scenario():
        queue = AsyncEventQueue()
        attempts = []

        async def handler(event):
            attempts.append(event.trade_id)
            raise ValueError("Permanent processing error")

        processor = EventProcessor(
            queue,
            handler,
            max_attempts=3,
            retry_base_delay=0,
        )

        event = make_trade("trade-dead")

        await processor.start()
        await queue.put(event)
        await processor.wait_until_idle()

        assert attempts == ["trade-dead"] * 3
        assert processor.metrics.processed == 0
        assert processor.metrics.failed == 1
        assert processor.metrics.retry_attempts == 2
        assert processor.metrics.dead_lettered == 1

        assert len(processor.dead_letters) == 1

        dead_letter = processor.dead_letters[0]
        assert dead_letter.event == event
        assert dead_letter.attempts == 3
        assert dead_letter.error_type == "ValueError"
        assert dead_letter.error_message == "Permanent processing error"

        await processor.stop()

    asyncio.run(scenario())


def test_processor_continues_after_event_is_dead_lettered():
    async def scenario():
        queue = AsyncEventQueue()
        received = []

        async def handler(event):
            if event.trade_id == "trade-fail":
                raise ValueError("Simulated processing error")

            received.append(event.trade_id)

        processor = EventProcessor(
            queue,
            handler,
            max_attempts=3,
            retry_base_delay=0,
        )

        await processor.start()

        await queue.put(make_trade("trade-fail"))
        await queue.put(make_trade("trade-success"))

        await processor.wait_until_idle()

        assert received == ["trade-success"]
        assert processor.metrics.processed == 1
        assert processor.metrics.failed == 1
        assert processor.metrics.retry_attempts == 2
        assert processor.metrics.dead_lettered == 1

        await processor.stop()

    asyncio.run(scenario())


def test_processor_stop_drains_pending_events():
    async def scenario():
        queue = AsyncEventQueue(maxsize=100)
        received = []

        async def handler(event):
            await asyncio.sleep(0.001)
            received.append(event.trade_id)

        processor = EventProcessor(
            queue,
            handler,
            worker_count=2,
        )

        await processor.start()

        for number in range(20):
            await queue.put(make_trade(f"trade-{number}"))

        await processor.stop()

        assert len(received) == 20
        assert processor.metrics.processed == 20
        assert queue.size == 0
        assert not processor.metrics.running

    asyncio.run(scenario())


def test_processor_stop_waits_for_retries():
    async def scenario():
        queue = AsyncEventQueue()
        attempts = []

        async def handler(event):
            attempts.append(event.trade_id)

            if len(attempts) < 2:
                raise ValueError("Temporary error")

        processor = EventProcessor(
            queue,
            handler,
            max_attempts=3,
            retry_base_delay=0,
        )

        await processor.start()
        await queue.put(make_trade("trade-retry"))

        await processor.stop()

        assert attempts == ["trade-retry", "trade-retry"]
        assert processor.metrics.processed == 1
        assert processor.metrics.retry_attempts == 1
        assert queue.size == 0

    asyncio.run(scenario())


def test_processor_stop_is_idempotent():
    async def scenario():
        queue = AsyncEventQueue()

        async def handler(event):
            pass

        processor = EventProcessor(queue, handler)

        await processor.start()
        await processor.stop()
        await processor.stop()

        assert not processor.metrics.running

    asyncio.run(scenario())


def test_processor_can_restart_after_stop():
    async def scenario():
        queue = AsyncEventQueue()
        received = []

        async def handler(event):
            received.append(event.trade_id)

        processor = EventProcessor(queue, handler)

        await processor.start()
        await queue.put(make_trade("trade-001"))
        await processor.stop()

        await processor.start()
        await queue.put(make_trade("trade-002"))
        await processor.stop()

        assert received == ["trade-001", "trade-002"]
        assert processor.metrics.processed == 2

    asyncio.run(scenario())


def test_processor_rejects_invalid_retry_configuration():
    queue = AsyncEventQueue()

    async def handler(event):
        pass

    for invalid_attempts in (0, -1):
        with pytest.raises(ValueError):
            EventProcessor(
                queue,
                handler,
                max_attempts=invalid_attempts,
            )

    for invalid_attempts in (1.5, True, "3"):
        with pytest.raises(TypeError):
            EventProcessor(
                queue,
                handler,
                max_attempts=invalid_attempts,
            )

    for invalid_delay in (-0.1, float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            EventProcessor(
                queue,
                handler,
                retry_base_delay=invalid_delay,
            )

    for invalid_delay in (True, "0.5"):
        with pytest.raises(TypeError):
            EventProcessor(
                queue,
                handler,
                retry_base_delay=invalid_delay,
            )
