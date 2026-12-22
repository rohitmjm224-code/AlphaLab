
"""Concurrency tests for trade sequence tracking."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier

from core.events.models import TradeEvent
from core.events.sequence_tracker import (
    SequenceStatus,
    TradeSequenceTracker,
)


def make_event(
    trade_id: str,
    instrument_id: str = "BINANCE:BTCUSDT",
) -> TradeEvent:
    """Create a trade event for sequence tests."""

    timestamp = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    return TradeEvent(
        instrument_id=instrument_id,
        venue="BINANCE",
        price=Decimal("90000"),
        quantity=Decimal("0.01"),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=False,
    )


def test_concurrent_observations_resolve_missing_id_once():
    """Only one concurrent observation should resolve a missing ID."""

    tracker = TradeSequenceTracker()

    tracker.observe(make_event("101"))
    tracker.observe(make_event("104"))

    worker_count = 20
    barrier = Barrier(worker_count)

    def observe_missing_trade():
        barrier.wait()
        return tracker.observe(make_event("102"))

    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        observations = list(
            executor.map(
                lambda _: observe_missing_trade(),
                range(worker_count),
            )
        )

    statuses = [observation.status for observation in observations]

    assert statuses.count(SequenceStatus.LATE) == 1
    assert statuses.count(SequenceStatus.DUPLICATE) == worker_count - 1

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == ((103, 103),)
    assert snapshot.missing_count == 1
    assert snapshot.late_trade_count == 1
    assert snapshot.duplicate_count == worker_count - 1


def test_instrument_ids_are_normalized_consistently():
    """Different instrument-ID casing must refer to the same sequence."""

    tracker = TradeSequenceTracker()

    tracker.observe(make_event("101", "BINANCE:BTCUSDT"))
    observation = tracker.observe(
        make_event("102", "binance:btcusdt")
    )

    assert observation.status == SequenceStatus.IN_ORDER
    assert observation.instrument_id == "BINANCE:BTCUSDT"
    assert tracker.snapshot("binance:btcusdt").highest_trade_id == 102
    assert tracker.snapshot("BINANCE:BTCUSDT").total_observations == 2

    tracker.reset("binance:btcusdt")

    assert tracker.snapshot("BINANCE:BTCUSDT").highest_trade_id is None
