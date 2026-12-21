
"""Integrated asynchronous market-data ingestion pipeline."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from core.events.async_queue import AsyncEventQueue, QueueMetrics
from core.events.models import TradeEvent
from core.events.processor import EventProcessor, ProcessorMetrics
from core.events.statistics import (
    MarketStatistics,
    MarketStatisticsSnapshot,
)


@dataclass(frozen=True, slots=True)
class PipelineMetrics:
    """Combined operational metrics for the ingestion pipeline."""

    queue: QueueMetrics
    processor: ProcessorMetrics
    instrument_count: int


class MarketDataPipeline:
    """Connect an asynchronous queue, processor and statistics engine."""

    def __init__(
        self,
        max_queue_size: int = 10_000,
        worker_count: int = 1,
        window_seconds: int = 60,
    ) -> None:
        self._queue = AsyncEventQueue(maxsize=max_queue_size)
        self._statistics = MarketStatistics(
            window_seconds=window_seconds
        )
        self._processor = EventProcessor(
            event_queue=self._queue,
            handler=self._handle_event,
            worker_count=worker_count,
        )

        self._lifecycle_lock = asyncio.Lock()
        self._accepting_events = False

    async def start(self) -> None:
        """Start the background event-processing workers."""

        async with self._lifecycle_lock:
            if self._accepting_events:
                raise RuntimeError(
                    "Market data pipeline is already running"
                )

            await self._processor.start()
            self._accepting_events = True

    async def publish(self, event: TradeEvent) -> None:
        """Submit a trade event, waiting if the bounded queue is full."""

        if not isinstance(event, TradeEvent):
            raise TypeError("event must be a TradeEvent")

        async with self._lifecycle_lock:
            if not self._accepting_events:
                raise RuntimeError(
                    "Cannot publish events: pipeline is not running"
                )

            await self._queue.put(event)

    async def wait_until_idle(self) -> None:
        """Wait until all currently queued events are acknowledged."""

        await self._queue.join()

    async def stop(self) -> None:
        """Stop accepting events and drain accepted work before shutdown."""

        async with self._lifecycle_lock:
            if not self._accepting_events:
                return

            self._accepting_events = False

            # Keep the lifecycle lock until workers have completely stopped.
            # This prevents a concurrent start() from overlapping shutdown.
            await self._processor.stop()

    def snapshot(
        self,
        instrument_id: str,
    ) -> MarketStatisticsSnapshot:
        """Return statistics for one instrument."""

        return self._statistics.snapshot(instrument_id)

    def snapshots(self) -> dict[str, MarketStatisticsSnapshot]:
        """Return snapshots for every tracked instrument."""

        return self._statistics.snapshots()

    @property
    def metrics(self) -> PipelineMetrics:
        """Return combined queue, processor and instrument metrics."""

        return PipelineMetrics(
            queue=self._queue.metrics,
            processor=self._processor.metrics,
            instrument_count=self._statistics.instrument_count,
        )

    @property
    def is_running(self) -> bool:
        """Return whether the pipeline is accepting events."""

        return self._accepting_events

    async def _handle_event(self, event: TradeEvent) -> None:
        """Update statistics for one consumed trade."""

        self._statistics.record(event)
