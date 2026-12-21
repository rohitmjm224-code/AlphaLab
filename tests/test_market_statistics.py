
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.statistics import MarketStatistics


BASE_TIME = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)


def make_trade(
    trade_id: str = "trade-001",
    instrument_id: str = "BTC/USDT",
    price: str = "100",
    quantity: str = "2",
    seconds_after: int = 0,
) -> TradeEvent:
    timestamp = BASE_TIME + timedelta(seconds=seconds_after)

    return TradeEvent(
        instrument_id=instrument_id,
        venue="BINANCE",
        price=Decimal(price),
        quantity=Decimal(quantity),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=False,
    )


def test_statistics_initial_state():
    statistics = MarketStatistics(window_seconds=60)

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.instrument_id == "BTC/USDT"
    assert snapshot.trade_count == 0
    assert snapshot.total_quantity == Decimal("0")
    assert snapshot.total_notional == Decimal("0")
    assert snapshot.vwap is None
    assert snapshot.trades_per_second == Decimal("0")
    assert snapshot.window_trade_count == 0
    assert statistics.instrument_count == 0


def test_record_single_trade():
    statistics = MarketStatistics()

    statistics.record(make_trade(price="100", quantity="2"))

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.trade_count == 1
    assert snapshot.total_quantity == Decimal("2")
    assert snapshot.total_notional == Decimal("200")
    assert snapshot.vwap == Decimal("100")


def test_calculates_vwap_correctly():
    statistics = MarketStatistics()

    statistics.record(
        make_trade("trade-001", price="100", quantity="2")
    )
    statistics.record(
        make_trade("trade-002", price="110", quantity="3")
    )

    snapshot = statistics.snapshot("BTC/USDT")

    # VWAP = (100 * 2 + 110 * 3) / (2 + 3)
    assert snapshot.total_notional == Decimal("530")
    assert snapshot.total_quantity == Decimal("5")
    assert snapshot.vwap == Decimal("106")


def test_tracks_trade_count():
    statistics = MarketStatistics()

    for number in range(10):
        statistics.record(
            make_trade(
                trade_id=f"trade-{number}",
                price="100",
                quantity="1",
                seconds_after=number,
            )
        )

    assert statistics.snapshot("BTC/USDT").trade_count == 10


def test_tracks_multiple_instruments_independently():
    statistics = MarketStatistics()

    statistics.record(
        make_trade(
            instrument_id="BTC/USDT",
            price="100",
            quantity="2",
        )
    )
    statistics.record(
        make_trade(
            instrument_id="ETH/USDT",
            price="50",
            quantity="4",
        )
    )

    btc = statistics.snapshot("BTC/USDT")
    eth = statistics.snapshot("ETH/USDT")

    assert btc.total_notional == Decimal("200")
    assert btc.total_quantity == Decimal("2")

    assert eth.total_notional == Decimal("200")
    assert eth.total_quantity == Decimal("4")

    assert statistics.instrument_count == 2


def test_calculates_fixed_window_trade_rate():
    statistics = MarketStatistics(window_seconds=10)

    statistics.record(
        make_trade("trade-001", seconds_after=0)
    )
    statistics.record(
        make_trade("trade-002", seconds_after=1)
    )
    statistics.record(
        make_trade("trade-003", seconds_after=2)
    )

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.window_trade_count == 3
    assert snapshot.trades_per_second == Decimal("0.3")


def test_excludes_events_outside_rolling_window():
    statistics = MarketStatistics(window_seconds=10)

    statistics.record(
        make_trade("trade-001", seconds_after=0)
    )
    statistics.record(
        make_trade("trade-002", seconds_after=5)
    )
    statistics.record(
        make_trade("trade-003", seconds_after=11)
    )

    snapshot = statistics.snapshot("BTC/USDT")

    # The event at second 0 is outside the window ending at second 11.
    assert snapshot.trade_count == 3
    assert snapshot.window_trade_count == 2
    assert snapshot.trades_per_second == Decimal("0.2")


def test_out_of_order_events_are_handled():
    statistics = MarketStatistics(window_seconds=10)

    statistics.record(
        make_trade("trade-003", seconds_after=8)
    )
    statistics.record(
        make_trade("trade-001", seconds_after=1)
    )
    statistics.record(
        make_trade("trade-002", seconds_after=5)
    )

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.trade_count == 3
    assert snapshot.window_trade_count == 3
    assert snapshot.first_exchange_timestamp == BASE_TIME + timedelta(
        seconds=1
    )
    assert snapshot.latest_exchange_timestamp == BASE_TIME + timedelta(
        seconds=8
    )


def test_tracks_first_and_latest_exchange_timestamps():
    statistics = MarketStatistics()

    statistics.record(
        make_trade("trade-002", seconds_after=5)
    )
    statistics.record(
        make_trade("trade-001", seconds_after=1)
    )
    statistics.record(
        make_trade("trade-003", seconds_after=9)
    )

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.first_exchange_timestamp == BASE_TIME + timedelta(
        seconds=1
    )
    assert snapshot.latest_exchange_timestamp == BASE_TIME + timedelta(
        seconds=9
    )


def test_returns_snapshots_for_all_instruments():
    statistics = MarketStatistics()

    statistics.record(
        make_trade(instrument_id="BTC/USDT")
    )
    statistics.record(
        make_trade(instrument_id="ETH/USDT")
    )

    snapshots = statistics.snapshots()

    assert set(snapshots) == {"BTC/USDT", "ETH/USDT"}
    assert snapshots["BTC/USDT"].trade_count == 1
    assert snapshots["ETH/USDT"].trade_count == 1


def test_reset_one_instrument():
    statistics = MarketStatistics()

    statistics.record(
        make_trade(instrument_id="BTC/USDT")
    )
    statistics.record(
        make_trade(instrument_id="ETH/USDT")
    )

    statistics.reset("BTC/USDT")

    assert statistics.snapshot("BTC/USDT").trade_count == 0
    assert statistics.snapshot("ETH/USDT").trade_count == 1
    assert statistics.instrument_count == 1


def test_reset_all_instruments():
    statistics = MarketStatistics()

    statistics.record(make_trade(instrument_id="BTC/USDT"))
    statistics.record(make_trade(instrument_id="ETH/USDT"))

    statistics.reset()

    assert statistics.instrument_count == 0
    assert statistics.snapshots() == {}


def test_rejects_invalid_window():
    with pytest.raises(ValueError):
        MarketStatistics(window_seconds=0)

    with pytest.raises(ValueError):
        MarketStatistics(window_seconds=-1)

    with pytest.raises(TypeError):
        MarketStatistics(window_seconds=1.5)

    with pytest.raises(TypeError):
        MarketStatistics(window_seconds=True)


def test_rejects_invalid_event():
    statistics = MarketStatistics()

    with pytest.raises(TypeError):
        statistics.record("not a TradeEvent")


def test_rejects_empty_instrument_id():
    statistics = MarketStatistics()

    with pytest.raises(ValueError):
        statistics.snapshot(" ")

    with pytest.raises(ValueError):
        statistics.reset(" ")
