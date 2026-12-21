
"""Asynchronous workers for processing market-data events."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from core.events.async_queue import AsyncEventQueue
from core.events.models import TradeEvent


EventHandler = Callable[[TradeEvent], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class ProcessorMetrics:
    """Snapshot of event processor activity."""

    processed: int
    failed: int
    active_workers: int
    total_workers: int
    running: bool


class EventProcessor:
    """
    Processes TradeEvent objects using asynchronous workers.

    Each worker retrieves an event, passes it to the configured handler,
    and acknowledges the queue item. Ordinary handler exceptions are
    recorded without terminating the worker.

    Shutdown waits for queued and currently-processing events to finish.
    """

    def __init__(
        self,
        event_queue: AsyncEventQueue,
        handler: EventHandler,
        worker_count: int = 1,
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

        self._queue = event_queue
        self._handler = handler
        self._worker_count = worker_count

        self._processed = 0
        self._failed = 0

        self._tasks: list[asyncio.Task[None]] = []
        self._running = False

    async def start(self) -> None:
        """Start the configured number of event-processing workers."""

        if self._running:
            raise RuntimeError("Event processor is already running")

        if any(not task.done() for task in self._tasks):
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

        This method is safe to call when the processor is already stopped.
        """

        if not self._running:
            return

        self._running = False

        # Do not cancel workers until all queued work is complete.
        await self._queue.join()

        for task in self._tasks:
            task.cancel()

        await asyncio.gather(
            *self._tasks,
            return_exceptions=True,
        )

        self._tasks = []

    async def wait_until_idle(self) -> None:
        """Wait until all currently queued work is acknowledged."""

        await self._queue.join()

    async def _worker(self) -> None:
        """Continuously consume and process events."""

        while True:
            event = await self._queue.get()

            try:
                await self._handler(event)
                self._processed += 1

            except asyncio.CancelledError:
                raise

            except Exception:
                # Isolate ordinary processing failures.
                self._failed += 1

            finally:
                self._queue.task_done()

    @property
    def metrics(self) -> ProcessorMetrics:
        """Return a snapshot of processor activity."""

        active_workers = sum(
            1 for task in self._tasks if not task.done()
        )

        return ProcessorMetrics(
            processed=self._processed,
            failed=self._failed,
            active_workers=active_workers,
            total_workers=self._worker_count,
            running=self._running,
        )
