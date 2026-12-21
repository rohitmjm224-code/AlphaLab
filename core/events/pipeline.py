
"""Integrated asynchronous market-data ingestion pipeline."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from core.events.async_queue import AsyncEventQueue, QueueMetrics
from core.events.models import TradeEvent
from core.events.processor import EventProcessor, ProcessorMetrics
from core.events.statistics import (
    MarketStatistics,
    MarketStatisticsSnapshot,
)
from core.storage.sqlite_trade_store import SQLiteTradeStore


@dataclass(frozen=True, slots=True)
class PipelineMetrics:
    """Combined operational metrics for the ingestion pipeline."""

    queue: QueueMetrics
    processor: ProcessorMetrics
    instrument_count: int


class MarketDataPipeline:
    """Connect an asynchronous queue, processor, statistics and storage."""

    def __init__(
        self,
        max_queue_size: int = 10_000,
        worker_count: int = 1,
        window_seconds: int = 60,
        database_path: str | Path | None = None,
    ) -> None:
        self._queue = AsyncEventQueue(maxsize=max_queue_size)

        self._statistics = MarketStatistics(
            window_seconds=window_seconds
        )

        self._trade_store = (
            SQLiteTradeStore(database_path)
            if database_path is not None
            else None
        )

        self._storage_lock = asyncio.Lock()

        self._processor = EventProcessor(
            event_queue=self._queue,
            handler=self._handle_event,
            worker_count=worker_count,
        )

        self._lifecycle_lock = asyncio.Lock()
        self._accepting_events = False
        self._storage_closed = False

    async def start(self) -> None:
        """Start the background event-processing workers."""

        async with self._lifecycle_lock:
            if self._accepting_events:
                raise RuntimeError(
                    "Market data pipeline is already running"
                )

            if self._storage_closed:
                raise RuntimeError(
                    "Pipeline storage has been closed"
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
        """Wait until all queued events have been acknowledged."""

        await self._queue.join()

    async def stop(self) -> None:
        """Stop accepting events and drain accepted work."""

        async with self._lifecycle_lock:
            if not self._accepting_events:
                return

            self._accepting_events = False
            await self._processor.stop()

    async def close(self) -> None:
        """Stop the pipeline if needed and close persistent storage."""

        await self.stop()

        async with self._lifecycle_lock:
            if self._storage_closed:
                return

            if self._trade_store is not None:
                async with self._storage_lock:
                    await asyncio.to_thread(
                        self._trade_store.close
                    )

            self._storage_closed = True

    def snapshot(
        self,
        instrument_id: str,
    ) -> MarketStatisticsSnapshot:
        """Return statistics for one instrument."""

        return self._statistics.snapshot(instrument_id)

    def snapshots(self) -> dict[str, MarketStatisticsSnapshot]:
        """Return snapshots for every tracked instrument."""

        return self._statistics.snapshots()

    def get_stored_trades(
        self,
        instrument_id: str,
        start_time=None,
        end_time=None,
        limit: int | None = None,
    ) -> list[TradeEvent]:
        """Retrieve persisted trades from the configured database."""

        if self._trade_store is None:
            raise RuntimeError(
                "Persistent storage is not enabled"
            )

        if self._storage_closed:
            raise RuntimeError(
                "Pipeline storage has been closed"
            )

        return self._trade_store.get_trades(
            instrument_id=instrument_id,
            start_time=start_time,
            end_time=end_time,
            limit=limit,
        )

    @property
    def stored_trade_count(self) -> int:
        """Return the number of persisted trades."""

        if self._trade_store is None:
            return 0

        if self._storage_closed:
            raise RuntimeError(
                "Pipeline storage has been closed"
            )

        return self._trade_store.count()

    @property
    def storage_enabled(self) -> bool:
        """Indicate whether persistent storage is configured."""

        return self._trade_store is not None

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
        """Persist an event before updating live statistics."""

        if self._trade_store is not None:
            async with self._storage_lock:
                await asyncio.to_thread(
                    self._trade_store.save,
                    event,
                )

        self._statistics.record(event)
