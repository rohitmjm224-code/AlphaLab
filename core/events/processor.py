
"""Asynchronous workers for processing market-data events."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent


EventHandler = Callable[[TradeEvent], Awaitable[None]]
logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ProcessorMetrics:
    """Snapshot of event processor activity."""

    processed: int
    failed: int
    retry_attempts: int
    dead_lettered: int
    active_workers: int
    total_workers: int
    running: bool


@dataclass(frozen=True, slots=True)
class DeadLetterEvent:
    """An event that exhausted its configured processing attempts."""

    event: TradeEvent
    attempts: int
    error_type: str
    error_message: str


class EventProcessor:
    """
    Process TradeEvent objects using asynchronous workers.

    Each event receives up to max_attempts handler attempts. Failed
    attempts are retried with exponential backoff. Events that exhaust
    their attempts are retained in an in-memory dead-letter collection.

    Queue items are acknowledged only after successful processing or
    after being transferred to the dead-letter collection.
    """

    def __init__(
        self,
        event_queue: AsyncEventQueue,
        handler: EventHandler,
        worker_count: int = 1,
        max_attempts: int = 3,
        retry_base_delay: float = 0.5,
        on_dead_letter: (
            Callable[[DeadLetterEvent], Awaitable[None]] | None
        ) = None,
    ) -> None:
        if not isinstance(event_queue, AsyncEventQueue):
            raise TypeError("event_queue must be an AsyncEventQueue")

        if not callable(handler):
            raise TypeError("handler must be callable")

        if (
            not isinstance(worker_count, int)
            or isinstance(worker_count, bool)
        ):
            raise TypeError("worker_count must be an integer")

        if worker_count <= 0:
            raise ValueError("worker_count must be greater than zero")

        if (
            not isinstance(max_attempts, int)
            or isinstance(max_attempts, bool)
        ):
            raise TypeError("max_attempts must be an integer")

        if max_attempts <= 0:
            raise ValueError("max_attempts must be greater than zero")

        if (
            not isinstance(retry_base_delay, (int, float))
            or isinstance(retry_base_delay, bool)
        ):
            raise TypeError("retry_base_delay must be a number")

        if (
            not math.isfinite(retry_base_delay)
            or retry_base_delay < 0
        ):
            raise ValueError(
                "retry_base_delay must be finite and non-negative"
            )

        self._queue = event_queue
        self._handler = handler
        self._on_dead_letter = on_dead_letter
        self._worker_count = worker_count
        self._max_attempts = max_attempts
        self._retry_base_delay = float(retry_base_delay)

        self._processed = 0
        self._failed = 0
        self._retry_attempts = 0
        self._dead_letters: list[DeadLetterEvent] = []

        self._tasks: list[asyncio.Task[None]] = []
        self._running = False

    async def start(self) -> None:
        """Start the configured number of event-processing workers."""

        # A processor whose workers were all cancelled may be started again.
        if any(not task.done() for task in self._tasks):
            if self._running:
                raise RuntimeError("Event processor is already running")
            raise RuntimeError("Previous workers have not fully stopped")

        self._tasks = []
        self._running = True

        try:
            for worker_number in range(self._worker_count):
                task = asyncio.create_task(
                    self._worker(),
                    name=f"alphalab-event-worker-{worker_number + 1}",
                )
                self._tasks.append(task)

        except BaseException:
            self._running = False

            for task in self._tasks:
                task.cancel()

            await asyncio.gather(
                *self._tasks,
                return_exceptions=True,
            )
            self._tasks = []
            raise

    async def stop(self) -> None:
        """
        Stop workers after all queued events have been acknowledged.

        Retries remain part of the current queue task, so shutdown waits
        for their completion before cancelling idle workers. The processor
        stays marked as running until the workers have stopped, so a
        cancelled call can safely be made again.
        """

        if not self._running:
            return

        # join() would wait forever if no worker is left to drain the queue.
        if self._queue.size and all(task.done() for task in self._tasks):
            raise RuntimeError(
                "No active workers to drain the queue; call start() first"
            )

        await self._queue.join()

        for task in self._tasks:
            task.cancel()

        await asyncio.gather(
            *self._tasks,
            return_exceptions=True,
        )

        self._tasks = []
        self._running = False

    async def wait_until_idle(self) -> None:
        """Wait until all currently queued work is acknowledged."""

        await self._queue.join()

    async def _process_event(self, event: TradeEvent) -> None:
        """Process one event, retrying failures before dead-lettering."""

        last_error: Exception | None = None

        for attempt in range(1, self._max_attempts + 1):
            try:
                await self._handler(event)
                self._processed += 1
                return

            except asyncio.CancelledError:
                raise

            except Exception as error:
                last_error = error

                if attempt == self._max_attempts:
                    break

                self._retry_attempts += 1

                delay = self._retry_base_delay * (2 ** (attempt - 1))

                if delay > 0:
                    await asyncio.sleep(delay)

        self._failed += 1

        assert last_error is not None

        dead_letter = DeadLetterEvent(
            event=event,
            attempts=self._max_attempts,
            error_type=type(last_error).__name__,
            error_message=str(last_error),
        )
        self._dead_letters.append(dead_letter)

        if self._on_dead_letter is not None:
            try:
                await self._on_dead_letter(dead_letter)
            except Exception:
                logger.exception(
                    "Could not persist dead letter for trade %s; "
                    "it is held in memory only.",
                    event.trade_id,
                )

    async def _worker(self) -> None:
        """Continuously consume and process events."""

        while True:
            event = await self._queue.get()

            try:
                await self._process_event(event)
            except asyncio.CancelledError:
                self._queue.requeue(event)
                raise
            except BaseException:
                self._queue.task_done()
                raise
            else:
                self._queue.task_done()

    @property
    def dead_letters(self) -> tuple[DeadLetterEvent, ...]:
        """Return an immutable snapshot of dead-letter events."""

        return tuple(self._dead_letters)

    @property
    def metrics(self) -> ProcessorMetrics:
        """Return a snapshot of processor activity."""

        active_workers = sum(
            1 for task in self._tasks if not task.done()
        )

        return ProcessorMetrics(
            processed=self._processed,
            failed=self._failed,
            retry_attempts=self._retry_attempts,
            dead_lettered=len(self._dead_letters),
            active_workers=active_workers,
            total_workers=self._worker_count,
            running=self._running,
        )
