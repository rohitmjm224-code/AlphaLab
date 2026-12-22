
"""Tests for per-instrument trade sequence tracking."""

from datetime import datetime, timezone

import pytest

from core.events.models import TradeEvent
from core.events.sequence_tracker import (
    SequenceStatus,
    TradeSequenceTracker,
)


@pytest.fixture
def tracker():
    return TradeSequenceTracker()


def make_event(trade_id: str, instrument_id: str = "BINANCE:BTCUSDT"):
    timestamp = datetime.now(timezone.utc)

    return TradeEvent(
        instrument_id=instrument_id,
        venue="BINANCE",
        price="90000",
        quantity="0.001",
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=False,
    )


def test_first_trade_is_classified_correctly(tracker):
    result = tracker.observe(make_event("100"))

    assert result.status == SequenceStatus.FIRST
    assert result.trade_id == 100


def test_consecutive_trade_is_in_order(tracker):
    tracker.observe(make_event("100"))

    result = tracker.observe(make_event("101"))

    assert result.status == SequenceStatus.IN_ORDER


def test_gap_is_detected(tracker):
    tracker.observe(make_event("100"))

    result = tracker.observe(make_event("105"))

    assert result.status == SequenceStatus.GAP_DETECTED
    assert result.newly_missing_ranges == ((101, 104),)


def test_snapshot_reports_missing_range(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("105"))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.highest_trade_id == 105
    assert snapshot.missing_ranges == ((101, 104),)
    assert snapshot.missing_count == 4


def test_late_trade_resolves_missing_id(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("105"))

    result = tracker.observe(make_event("102"))

    assert result.status == SequenceStatus.LATE

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == ((101, 101), (103, 104))
    assert snapshot.missing_count == 3


def test_late_trade_can_resolve_entire_gap(tracker):
    for trade_id in ("100", "105", "101", "102", "103", "104"):
        tracker.observe(make_event(trade_id))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == ()
    assert snapshot.missing_count == 0
    assert snapshot.late_trade_count == 4


def test_duplicate_trade_is_detected(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("101"))

    result = tracker.observe(make_event("100"))

    assert result.status == SequenceStatus.DUPLICATE


def test_duplicate_does_not_resolve_gap(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("105"))
    tracker.observe(make_event("100"))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == ((101, 104),)
    assert snapshot.duplicate_count == 1


def test_multiple_gaps_are_tracked(tracker):
    for trade_id in ("100", "105", "110"):
        tracker.observe(make_event(trade_id))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == (
        (101, 104),
        (106, 109),
    )
    assert snapshot.missing_count == 8


def test_instrument_sequences_are_independent(tracker):
    tracker.observe(make_event("100", "BINANCE:BTCUSDT"))
    tracker.observe(make_event("500", "BINANCE:ETHUSDT"))

    tracker.observe(make_event("105", "BINANCE:BTCUSDT"))

    btc = tracker.snapshot("BINANCE:BTCUSDT")
    eth = tracker.snapshot("BINANCE:ETHUSDT")

    assert btc.missing_ranges == ((101, 104),)
    assert eth.missing_ranges == ()


def test_observation_counters(tracker):
    for trade_id in ("100", "101", "105", "103", "103"):
        tracker.observe(make_event(trade_id))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.total_observations == 5
    assert snapshot.in_order_count == 1
    assert snapshot.gap_detection_count == 1
    assert snapshot.late_trade_count == 1
    assert snapshot.duplicate_count == 1


def test_large_gap_uses_one_range(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("1000000000"))

    snapshot = tracker.snapshot("BINANCE:BTCUSDT")

    assert snapshot.missing_ranges == ((101, 999999999),)
    assert snapshot.missing_count == 999999899


@pytest.mark.parametrize("invalid_id", ["", "abc", "0", "-1", "1.5"])
def test_invalid_trade_ids_are_rejected(tracker, invalid_id):
    with pytest.raises(ValueError):
        tracker.observe(make_event(invalid_id))


def test_non_trade_event_is_rejected(tracker):
    with pytest.raises(TypeError):
        tracker.observe({"trade_id": "100"})


def test_snapshot_for_unknown_instrument_is_empty(tracker):
    snapshot = tracker.snapshot("BINANCE:UNKNOWN")

    assert snapshot.highest_trade_id is None
    assert snapshot.total_observations == 0
    assert snapshot.missing_count == 0


def test_reset_one_instrument(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("105"))
    tracker.observe(make_event("500", "BINANCE:ETHUSDT"))

    tracker.reset("BINANCE:BTCUSDT")

    assert tracker.snapshot("BINANCE:BTCUSDT").highest_trade_id is None
    assert tracker.snapshot("BINANCE:ETHUSDT").highest_trade_id == 500


def test_reset_all_instruments(tracker):
    tracker.observe(make_event("100"))
    tracker.observe(make_event("500", "BINANCE:ETHUSDT"))

    tracker.reset()

    assert tracker.snapshot("BINANCE:BTCUSDT").total_observations == 0
    assert tracker.snapshot("BINANCE:ETHUSDT").total_observations == 0
