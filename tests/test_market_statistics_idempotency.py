from datetime import datetime, timedelta, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.statistics import MarketStatistics


BASE_TIME = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)


def make_trade(
    trade_id: str,
    instrument_id: str = "BTC/USDT",
    venue: str = "BINANCE",
    price: str = "100",
    quantity: str = "2",
    seconds_after: int = 0,
) -> TradeEvent:
    timestamp = BASE_TIME + timedelta(seconds=seconds_after)

    return TradeEvent(
        instrument_id=instrument_id,
        venue=venue,
        price=Decimal(price),
        quantity=Decimal(quantity),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=False,
    )


def test_duplicate_event_is_counted_only_once():
    statistics = MarketStatistics(window_seconds=60)
    event = make_trade("trade-001")

    statistics.record(event)
    statistics.record(event)

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.trade_count == 1
    assert snapshot.total_quantity == Decimal("2")
    assert snapshot.total_notional == Decimal("200")
    assert snapshot.window_trade_count == 1


def test_same_trade_id_on_different_instruments_is_counted_separately():
    statistics = MarketStatistics()

    statistics.record(make_trade("trade-001", instrument_id="BTC/USDT"))
    statistics.record(make_trade("trade-001", instrument_id="ETH/USDT"))

    assert statistics.snapshot("BTC/USDT").trade_count == 1
    assert statistics.snapshot("ETH/USDT").trade_count == 1


def test_same_trade_id_on_different_venues_is_counted_separately():
    statistics = MarketStatistics()

    statistics.record(make_trade("trade-001", venue="BINANCE"))
    statistics.record(make_trade("trade-001", venue="OTHER"))

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.trade_count == 2
    assert snapshot.total_quantity == Decimal("4")


def test_duplicate_does_not_change_timestamps_or_trade_rate():
    statistics = MarketStatistics(window_seconds=60)

    original = make_trade("trade-001", seconds_after=5)
    later = make_trade("trade-002", seconds_after=10)

    statistics.record(original)
    statistics.record(later)
    statistics.record(original)

    snapshot = statistics.snapshot("BTC/USDT")

    assert snapshot.trade_count == 2
    assert snapshot.window_trade_count == 2
    assert snapshot.latest_exchange_timestamp == BASE_TIME + timedelta(
        seconds=10
    )


def test_reset_instrument_also_allows_its_trade_ids_again():
    statistics = MarketStatistics()
    event = make_trade("trade-001")

    statistics.record(event)
    statistics.reset("BTC/USDT")
    statistics.record(event)

    assert statistics.snapshot("BTC/USDT").trade_count == 1


def test_reset_all_also_clears_recorded_trade_ids():
    statistics = MarketStatistics()
    event = make_trade("trade-001")

    statistics.record(event)
    statistics.reset()
    statistics.record(event)

    assert statistics.snapshot("BTC/USDT").trade_count == 1