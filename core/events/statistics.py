
"""Per-instrument market statistics calculated from trade events."""

from __future__ import annotations

from bisect import bisect_left, insort
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from core.events.models import TradeEvent


@dataclass(slots=True)
class _InstrumentState:
    """Mutable internal statistics for one instrument."""

    trade_count: int = 0
    total_quantity: Decimal = Decimal("0")
    total_notional: Decimal = Decimal("0")
    first_exchange_timestamp: datetime | None = None
    latest_exchange_timestamp: datetime | None = None
    latest_received_timestamp: datetime | None = None
    recent_received_timestamps: list[datetime] = field(default_factory=list)
    seen_event_ids: set[tuple[str, str]] = field(default_factory=set)


@dataclass(frozen=True, slots=True)
class MarketStatisticsSnapshot:
    """Immutable snapshot of market statistics for one instrument."""

    instrument_id: str
    trade_count: int
    total_quantity: Decimal
    total_notional: Decimal
    vwap: Decimal | None
    trades_per_second: Decimal
    window_trade_count: int
    first_exchange_timestamp: datetime | None
    latest_exchange_timestamp: datetime | None
    latest_received_timestamp: datetime | None


class MarketStatistics:
    """
    Aggregate trade statistics independently for each instrument.

    Duplicate events are identified by their venue and trade ID within
    each instrument. Repeated events do not change aggregate statistics.

    The rolling trade rate is calculated from received timestamps over
    a fixed-size time window. The denominator is always the configured
    window length, even during the initial warm-up period.

    Event identities are retained in memory for the lifetime of each
    instrument's statistics state. This provides exact duplicate detection
    but means memory usage grows with the number of unique trades recorded.
    """

    def __init__(self, window_seconds: int = 60) -> None:
        if (
            not isinstance(window_seconds, int)
            or isinstance(window_seconds, bool)
        ):
            raise TypeError("window_seconds must be an integer")

        if window_seconds <= 0:
            raise ValueError("window_seconds must be greater than zero")

        self._window = timedelta(seconds=window_seconds)
        self._window_seconds = Decimal(window_seconds)
        self._states: dict[str, _InstrumentState] = {}

    def record(self, event: TradeEvent) -> None:
        """Add a trade event once to its instrument's statistics."""

        if not isinstance(event, TradeEvent):
            raise TypeError("event must be a TradeEvent")

        state = self._states.setdefault(
            event.instrument_id,
            _InstrumentState(),
        )

        event_identity = (event.venue, event.trade_id)

        if event_identity in state.seen_event_ids:
            return

        state.seen_event_ids.add(event_identity)

        state.trade_count += 1
        state.total_quantity += event.quantity
        state.total_notional += event.notional

        exchange_timestamp = event.exchange_timestamp
        received_timestamp = event.received_timestamp

        if (
            state.first_exchange_timestamp is None
            or exchange_timestamp < state.first_exchange_timestamp
        ):
            state.first_exchange_timestamp = exchange_timestamp

        if (
            state.latest_exchange_timestamp is None
            or exchange_timestamp > state.latest_exchange_timestamp
        ):
            state.latest_exchange_timestamp = exchange_timestamp

        if (
            state.latest_received_timestamp is None
            or received_timestamp > state.latest_received_timestamp
        ):
            state.latest_received_timestamp = received_timestamp

        # Keep timestamps sorted because events may arrive out of order.
        insort(state.recent_received_timestamps, received_timestamp)

        # Prune relative to the greatest received timestamp observed.
        cutoff = state.latest_received_timestamp - self._window
        first_valid_index = bisect_left(
            state.recent_received_timestamps,
            cutoff,
        )

        if first_valid_index:
            del state.recent_received_timestamps[:first_valid_index]

    def snapshot(self, instrument_id: str) -> MarketStatisticsSnapshot:
        """Return the current statistics for one instrument."""

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string")

        normalized_id = instrument_id.strip().upper()
        state = self._states.get(normalized_id)

        if state is None:
            return MarketStatisticsSnapshot(
                instrument_id=normalized_id,
                trade_count=0,
                total_quantity=Decimal("0"),
                total_notional=Decimal("0"),
                vwap=None,
                trades_per_second=Decimal("0"),
                window_trade_count=0,
                first_exchange_timestamp=None,
                latest_exchange_timestamp=None,
                latest_received_timestamp=None,
            )

        vwap = (
            state.total_notional / state.total_quantity
            if state.total_quantity > 0
            else None
        )

        window_trade_count = len(state.recent_received_timestamps)

        trades_per_second = (
            Decimal(window_trade_count) / self._window_seconds
        )

        return MarketStatisticsSnapshot(
            instrument_id=normalized_id,
            trade_count=state.trade_count,
            total_quantity=state.total_quantity,
            total_notional=state.total_notional,
            vwap=vwap,
            trades_per_second=trades_per_second,
            window_trade_count=window_trade_count,
            first_exchange_timestamp=state.first_exchange_timestamp,
            latest_exchange_timestamp=state.latest_exchange_timestamp,
            latest_received_timestamp=state.latest_received_timestamp,
        )

    def snapshots(self) -> dict[str, MarketStatisticsSnapshot]:
        """Return snapshots for all instruments currently being tracked."""

        return {
            instrument_id: self.snapshot(instrument_id)
            for instrument_id in sorted(self._states)
        }

    def reset(self, instrument_id: str | None = None) -> None:
        """Reset one instrument, or all instruments when no ID is supplied."""

        if instrument_id is None:
            self._states.clear()
            return

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string")

        self._states.pop(instrument_id.strip().upper(), None)

    @property
    def instrument_count(self) -> int:
        """Return the number of instruments currently being tracked."""

        return len(self._states)
