
"""Abstract interfaces and connection monitoring for market-data providers."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from core.events.models import TradeEvent


@dataclass(frozen=True, slots=True)
class ConnectionMetrics:
    """Immutable snapshot of provider connection health."""

    connection_attempts: int
    successful_connections: int
    reconnects: int
    disconnects: int
    is_connected: bool
    total_downtime_seconds: float
    current_downtime_seconds: float
    last_disconnect_reason: str | None
    last_error: str | None


class ConnectionMonitor:
    """Track connection attempts, interruptions and downtime.

    Downtime is measured with a monotonic clock. Failed initial connection
    attempts contribute to downtime, but do not count as disconnects.
    Deliberate shutdown does not count as an unexpected disconnect.
    """

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._connection_attempts = 0
        self._successful_connections = 0
        self._disconnects = 0
        self._is_connected = False
        self._connected_at: float | None = None
        self._disconnected_at: float | None = None
        self._total_downtime_seconds = 0.0
        self._last_disconnect_reason: str | None = None
        self._last_error: str | None = None

    def record_attempt(self) -> None:
        """Record an attempt to establish a connection."""
        self._connection_attempts += 1

    def record_connected(self) -> None:
        """Record a successful connection."""
        now = self._clock()

        if self._is_connected:
            return

        if self._disconnected_at is not None:
            downtime = max(0.0, now - self._disconnected_at)
            self._total_downtime_seconds += downtime
            self._disconnected_at = None

        self._successful_connections += 1
        self._connected_at = now
        self._is_connected = True
        self._last_error = None

    def record_connection_failure(self, reason: str) -> None:
        """Record a failed attempt made while not connected."""
        self._last_error = reason

        if not self._is_connected and self._disconnected_at is None:
            self._disconnected_at = self._clock()

    def record_disconnected(self, reason: str) -> None:
        """Record an unexpected interruption of an established connection."""
        if not self._is_connected:
            self.record_connection_failure(reason)
            return

        self._disconnects += 1
        self._last_disconnect_reason = reason
        self._last_error = reason
        self._is_connected = False
        self._connected_at = None
        self._disconnected_at = self._clock()

    def record_stopped(self) -> None:
        """Record deliberate shutdown without counting a disconnect."""
        self._is_connected = False
        self._connected_at = None
        self._disconnected_at = None

    @property
    def metrics(self) -> ConnectionMetrics:
        """Return an immutable snapshot of connection health."""
        now = self._clock()

        current_downtime = 0.0
        if self._disconnected_at is not None:
            current_downtime = max(0.0, now - self._disconnected_at)

        reconnects = max(0, self._successful_connections - 1)

        return ConnectionMetrics(
            connection_attempts=self._connection_attempts,
            successful_connections=self._successful_connections,
            reconnects=reconnects,
            disconnects=self._disconnects,
            is_connected=self._is_connected,
            total_downtime_seconds=self._total_downtime_seconds,
            current_downtime_seconds=current_downtime,
            last_disconnect_reason=self._last_disconnect_reason,
            last_error=self._last_error,
        )


class MarketDataProvider(ABC):
    """Common interface for live trade-data providers."""

    @abstractmethod
    def stream_trades(
        self, symbol: str
    ) -> AsyncIterator[TradeEvent]:
        """Stream normalized trades for a provider-specific symbol."""
        raise NotImplementedError
