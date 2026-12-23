
"""Integrated asynchronous market-data ingestion pipeline."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from core.events.async_queue import AsyncEventQueue, QueueMetrics
from core.events.models import TradeEvent
from core.events.processor import (
    DeadLetterEvent,
    EventProcessor,
    ProcessorMetrics,
)
from core.events.sequence_tracker import (
    TradeSequenceSnapshot,
    TradeSequenceTracker,
)
from core.events.statistics import (
    MarketStatistics,
    MarketStatisticsSnapshot,
)
from core.storage.dead_letter_log import DeadLetterLog
from core.storage.sqlite_trade_store import SQLiteTradeStore


@dataclass(frozen=True, slots=True)
class PipelineMetrics:
    """Combined operational metrics for the ingestion pipeline."""

    queue: QueueMetrics
    processor: ProcessorMetrics
    instrument_count: int


class MarketDataPipeline:
    """Connect an asynchronous queue, processor, statistics and storage."""

    _SEQUENCE_RESTORE_BATCH_SIZE = 1_000

    def __init__(
        self,
        max_queue_size: int = 10_000,
        worker_count: int = 1,
        window_seconds: int = 60,
        database_path: str | Path | None = None,
        storage_source: str = "unknown",
    ) -> None:
        self._storage_source = storage_source

        self._queue = AsyncEventQueue(maxsize=max_queue_size)

        self._statistics = MarketStatistics(
            window_seconds=window_seconds
        )

        self._sequence_tracker = TradeSequenceTracker()
        self._sequence_tracking_skipped: dict[str, int] = {}
        self._sequence_state_restored = False

        self._trade_store = (
            SQLiteTradeStore(database_path)
            if database_path is not None
            else None
        )

        self._storage_lock = asyncio.Lock()
        # Beside the database: market_data.db -> market_data.dead_letters.jsonl
        self._dead_letter_log = (
            DeadLetterLog(Path(database_path).with_suffix(".dead_letters.jsonl"))
            if database_path is not None and str(database_path) != ":memory:"
            else None
        )

        self._processor = EventProcessor(
            event_queue=self._queue,
            handler=self._handle_event,
            worker_count=worker_count,
            on_dead_letter=(
                self._persist_dead_letter
                if self._dead_letter_log is not None
                else None
            ),
        )

        self._lifecycle_lock = asyncio.Lock()
        self._accepting_events = False
        self._storage_closed = False

    async def start(self) -> None:
        """Restore persisted sequence state, then start event processing."""

        async with self._lifecycle_lock:
            if self._accepting_events:
                raise RuntimeError(
                    "Market data pipeline is already running"
                )

            if self._storage_closed:
                raise RuntimeError(
                    "Pipeline storage has been closed"
                )

            if not self._sequence_state_restored:
                await self._restore_sequence_state()

            await self._processor.start()
            self._accepting_events = True

    async def _restore_sequence_state(self) -> None:
        """Rebuild sequence tracking from persisted trades in ID order."""

        if self._trade_store is None:
            self._sequence_state_restored = True
            return

        instrument_ids = await asyncio.to_thread(
            self._trade_store.get_instrument_ids
        )

        for instrument_id in instrument_ids:
            offset = 0

            while True:
                events = await asyncio.to_thread(
                    self._trade_store.get_trades_by_trade_id,
                    instrument_id,
                    self._SEQUENCE_RESTORE_BATCH_SIZE,
                    offset,
                )

                if not events:
                    break

                for event in events:
                    try:
                        self._sequence_tracker.observe(event)
                    except ValueError:
                        key = event.instrument_id.strip().upper()
                        self._sequence_tracking_skipped[key] = (
                            self._sequence_tracking_skipped.get(key, 0) + 1
                        )

                offset += len(events)

                if len(events) < self._SEQUENCE_RESTORE_BATCH_SIZE:
                    break

        self._sequence_state_restored = True

    async def publish(self, event: TradeEvent) -> None:
        """Submit an event for processing."""

        if not isinstance(event, TradeEvent):
            raise TypeError("event must be a TradeEvent")

        async with self._lifecycle_lock:
            if not self._accepting_events:
                raise RuntimeError(
                    "Cannot publish events: pipeline is not running"
                )

            await self._queue.put(event)

            # With storage, a trade counts as seen only once it is saved.
            if self._trade_store is None:
                self._track_sequence(event)

    def _track_sequence(self, event: TradeEvent) -> None:
        """Record the event's ID, counting IDs that cannot be tracked."""

        try:
            self._sequence_tracker.observe(event)
        except ValueError:
            instrument_id = event.instrument_id.strip().upper()
            self._sequence_tracking_skipped[instrument_id] = (
                self._sequence_tracking_skipped.get(instrument_id, 0) + 1
            )

    async def wait_until_idle(self) -> None:
        """Wait until all queued events have been acknowledged."""

        await self._queue.join()

    async def stop(self) -> None:
        """Stop accepting events and drain accepted work."""

        async with self._lifecycle_lock:
            # Always ask the processor: an earlier call may have been
            # cancelled while draining. It returns at once if stopped.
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
        """Return market statistics for one instrument."""

        return self._statistics.snapshot(instrument_id)

    def snapshots(self) -> dict[str, MarketStatisticsSnapshot]:
        """Return market statistics for every tracked instrument."""

        return self._statistics.snapshots()

    def sequence_snapshot(
        self,
        instrument_id: str,
    ) -> TradeSequenceSnapshot:
        """Return trade sequence information for one instrument."""

        return self._sequence_tracker.snapshot(instrument_id)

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
    def sequence_tracker(self) -> TradeSequenceTracker:
        """Expose the shared tracker for coordinated recovery."""

        return self._sequence_tracker

    @property
    def trade_store(self) -> SQLiteTradeStore | None:
        """Expose the shared store for coordinated recovery."""

        return self._trade_store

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
    def sequence_tracking_skipped_count(self) -> int:
        """Return the number of events with non-numeric trade IDs."""

        return sum(self._sequence_tracking_skipped.values())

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

    async def _persist_dead_letter(self, dead_letter: DeadLetterEvent) -> None:
        """Write a failed event to the dead-letter file."""

        await asyncio.to_thread(
            self._dead_letter_log.append,
            dead_letter.event,
            source=self._storage_source,
            attempts=dead_letter.attempts,
            error_type=dead_letter.error_type,
            error_message=dead_letter.error_message,
        )

    async def _handle_event(self, event: TradeEvent) -> None:
        """Persist an event before updating idempotent live statistics.

        SQLite ignores duplicate inserts. Statistics independently identify
        duplicate events, so they can safely be updated even when persistence
        reports that the event was already stored.

        This also allows a retry to complete statistics accounting if an
        earlier attempt committed the trade but was interrupted before
        recording its statistics.
        """

        if self._trade_store is not None:
            async with self._storage_lock:
                await asyncio.to_thread(
                    self._trade_store.save,
                    event,
                    self._storage_source,
                )

        self._statistics.record(event)

        if self._trade_store is not None:
            self._track_sequence(event)
