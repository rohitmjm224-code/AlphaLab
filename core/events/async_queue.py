
"""Bounded asynchronous queue for market-data events."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from core.events.models import TradeEvent


@dataclass(frozen=True, slots=True)
class QueueMetrics:
    """A snapshot of the event queue's operating metrics."""

    published: int
    consumed: int
    current_size: int
    capacity: int
    high_watermark: int


class AsyncEventQueue:
    """
    A bounded asyncio queue for TradeEvent objects.

    Producers wait when the queue is full. Consumers retrieve events
    independently, allowing ingestion and processing to run concurrently.

    Call task_done() after processing each event. Use join() to wait until
    all published events have been marked as processed.
    """

    def __init__(self, maxsize: int = 10_000) -> None:
        if not isinstance(maxsize, int) or isinstance(maxsize, bool):
            raise TypeError("maxsize must be an integer")

        if maxsize <= 0:
            raise ValueError("maxsize must be greater than zero")

        self._queue: asyncio.Queue[TradeEvent] = asyncio.Queue(
            maxsize=maxsize
        )

        self._published = 0
        self._consumed = 0
        self._high_watermark = 0

    async def put(self, event: TradeEvent) -> None:
        """Publish an event, waiting if the queue is full."""

        if not isinstance(event, TradeEvent):
            raise TypeError("event must be a TradeEvent")

        await self._queue.put(event)

        self._published += 1
        self._high_watermark = max(
            self._high_watermark,
            self._queue.qsize(),
        )

    async def get(self) -> TradeEvent:
        """Retrieve the next available event."""

        event = await self._queue.get()
        self._consumed += 1
        return event

    def task_done(self) -> None:
        """Mark one retrieved event as processed."""

        self._queue.task_done()

    async def join(self) -> None:
        """Wait until every published event has been marked as processed."""

        await self._queue.join()

    @property
    def size(self) -> int:
        """Return the number of events currently waiting in the queue."""

        return self._queue.qsize()

    @property
    def capacity(self) -> int:
        """Return the maximum queue capacity."""

        return self._queue.maxsize

    @property
    def is_full(self) -> bool:
        """Return whether the queue has reached its capacity."""

        return self._queue.full()

    @property
    def is_empty(self) -> bool:
        """Return whether the queue contains no waiting events."""

        return self._queue.empty()

    @property
    def metrics(self) -> QueueMetrics:
        """Return a snapshot of queue activity."""

        return QueueMetrics(
            published=self._published,
            consumed=self._consumed,
            current_size=self._queue.qsize(),
            capacity=self._queue.maxsize,
            high_watermark=self._high_watermark,
        )
