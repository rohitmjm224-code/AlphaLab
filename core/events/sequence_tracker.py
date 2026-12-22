
"""Per-instrument trade sequence tracking and gap detection."""

from dataclasses import dataclass
from enum import Enum
from threading import RLock

from core.events.models import TradeEvent


class SequenceStatus(str, Enum):
    """Classification of an observed trade ID."""

    FIRST = "first"
    IN_ORDER = "in_order"
    GAP_DETECTED = "gap_detected"
    LATE = "late"
    DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class TradeSequenceObservation:
    """Result returned after observing one trade."""

    instrument_id: str
    trade_id: int
    status: SequenceStatus
    newly_missing_ranges: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True, slots=True)
class TradeSequenceSnapshot:
    """Immutable snapshot of sequence-tracking state."""

    instrument_id: str
    highest_trade_id: int | None
    total_observations: int
    in_order_count: int
    gap_detection_count: int
    late_trade_count: int
    duplicate_count: int
    missing_ranges: tuple[tuple[int, int], ...]

    @property
    def missing_count(self) -> int:
        """Number of currently missing trade IDs."""
        return sum(end - start + 1 for start, end in self.missing_ranges)


class TradeSequenceTracker:
    """Track individual numeric trade IDs independently per instrument.

    Trade IDs are assumed to be monotonically increasing and unique
    at the exchange for each instrument.

    The first observed ID establishes a baseline. The tracker cannot
    detect gaps that occurred before that first observation.
    """

    def __init__(self) -> None:
        self._lock = RLock()
        self._highest_ids: dict[str, int] = {}
        self._missing_ranges: dict[str, list[tuple[int, int]]] = {}

        self._total_observations: dict[str, int] = {}
        self._in_order_count: dict[str, int] = {}
        self._gap_detection_count: dict[str, int] = {}
        self._late_trade_count: dict[str, int] = {}
        self._duplicate_count: dict[str, int] = {}

    @staticmethod
    def _normalize_instrument_id(instrument_id: str) -> str:
        """Validate and normalize an instrument identifier."""

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string.")

        return instrument_id.strip().upper()

    @staticmethod
    def _parse_trade_id(trade_id: str) -> int:
        """Validate and convert a trade ID into a positive integer."""

        if not isinstance(trade_id, str) or not trade_id.strip():
            raise ValueError("trade_id must be a non-empty string.")

        try:
            parsed = int(trade_id)
        except ValueError:
            raise ValueError(
                "trade_id must contain a positive integer."
            ) from None

        if parsed <= 0:
            raise ValueError("trade_id must be positive.")

        return parsed

    @staticmethod
    def _contains_missing_id(
        ranges: list[tuple[int, int]],
        trade_id: int,
    ) -> bool:
        """Check whether an ID belongs to a missing interval."""

        for start, end in ranges:
            if start <= trade_id <= end:
                return True

            if trade_id < start:
                return False

        return False

    @staticmethod
    def _remove_missing_id(
        ranges: list[tuple[int, int]],
        trade_id: int,
    ) -> None:
        """Remove one recovered ID, splitting an interval if needed."""

        for index, (start, end) in enumerate(ranges):
            if start <= trade_id <= end:
                replacement = []

                if start < trade_id:
                    replacement.append((start, trade_id - 1))

                if trade_id < end:
                    replacement.append((trade_id + 1, end))

                ranges[index:index + 1] = replacement
                return

            if trade_id < start:
                return

    def observe(
        self,
        event: TradeEvent,
    ) -> TradeSequenceObservation:
        """Observe a trade and classify its sequence position."""

        if not isinstance(event, TradeEvent):
            raise TypeError("event must be a TradeEvent.")

        instrument_id = self._normalize_instrument_id(
            event.instrument_id
        )
        trade_id = self._parse_trade_id(event.trade_id)

        with self._lock:
            self._total_observations[instrument_id] = (
                self._total_observations.get(instrument_id, 0) + 1
            )

            ranges = self._missing_ranges.setdefault(
                instrument_id, []
            )

            highest = self._highest_ids.get(instrument_id)

            if highest is None:
                self._highest_ids[instrument_id] = trade_id

                return TradeSequenceObservation(
                    instrument_id=instrument_id,
                    trade_id=trade_id,
                    status=SequenceStatus.FIRST,
                )

            if trade_id > highest:
                if trade_id == highest + 1:
                    self._in_order_count[instrument_id] = (
                        self._in_order_count.get(instrument_id, 0) + 1
                    )

                    self._highest_ids[instrument_id] = trade_id

                    return TradeSequenceObservation(
                        instrument_id=instrument_id,
                        trade_id=trade_id,
                        status=SequenceStatus.IN_ORDER,
                    )

                new_range = (highest + 1, trade_id - 1)
                ranges.append(new_range)

                self._gap_detection_count[instrument_id] = (
                    self._gap_detection_count.get(instrument_id, 0) + 1
                )

                self._highest_ids[instrument_id] = trade_id

                return TradeSequenceObservation(
                    instrument_id=instrument_id,
                    trade_id=trade_id,
                    status=SequenceStatus.GAP_DETECTED,
                    newly_missing_ranges=(new_range,),
                )

            if self._contains_missing_id(ranges, trade_id):
                self._remove_missing_id(ranges, trade_id)

                self._late_trade_count[instrument_id] = (
                    self._late_trade_count.get(instrument_id, 0) + 1
                )

                return TradeSequenceObservation(
                    instrument_id=instrument_id,
                    trade_id=trade_id,
                    status=SequenceStatus.LATE,
                )

            self._duplicate_count[instrument_id] = (
                self._duplicate_count.get(instrument_id, 0) + 1
            )

            return TradeSequenceObservation(
                instrument_id=instrument_id,
                trade_id=trade_id,
                status=SequenceStatus.DUPLICATE,
            )

    def snapshot(
        self,
        instrument_id: str,
    ) -> TradeSequenceSnapshot:
        """Return the current tracking state for one instrument."""

        key = self._normalize_instrument_id(instrument_id)

        with self._lock:
            return TradeSequenceSnapshot(
                instrument_id=key,
                highest_trade_id=self._highest_ids.get(key),
                total_observations=self._total_observations.get(key, 0),
                in_order_count=self._in_order_count.get(key, 0),
                gap_detection_count=self._gap_detection_count.get(key, 0),
                late_trade_count=self._late_trade_count.get(key, 0),
                duplicate_count=self._duplicate_count.get(key, 0),
                missing_ranges=tuple(
                    self._missing_ranges.get(key, [])
                ),
            )

    def reset(self, instrument_id: str | None = None) -> None:
        """Reset one instrument or all tracking state."""

        with self._lock:
            if instrument_id is None:
                self._highest_ids.clear()
                self._missing_ranges.clear()
                self._total_observations.clear()
                self._in_order_count.clear()
                self._gap_detection_count.clear()
                self._late_trade_count.clear()
                self._duplicate_count.clear()
                return

            key = self._normalize_instrument_id(instrument_id)

            for mapping in (
                self._highest_ids,
                self._missing_ranges,
                self._total_observations,
                self._in_order_count,
                self._gap_detection_count,
                self._late_trade_count,
                self._duplicate_count,
            ):
                mapping.pop(key, None)
