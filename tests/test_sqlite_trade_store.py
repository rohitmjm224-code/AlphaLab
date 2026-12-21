
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.storage.sqlite_trade_store import SQLiteTradeStore


def make_event(
    trade_id: str = "trade-1",
    instrument_id: str = "BTC/USDT",
    venue: str = "BINANCE",
    price: str = "50000.25",
    quantity: str = "0.5",
    timestamp: datetime | None = None,
) -> TradeEvent:
    exchange_timestamp = timestamp or datetime(
        2026, 12, 21, 10, 0, tzinfo=timezone.utc
    )

    return TradeEvent(
        instrument_id=instrument_id,
        venue=venue,
        price=Decimal(price),
        quantity=Decimal(quantity),
        trade_id=trade_id,
        exchange_timestamp=exchange_timestamp,
        received_timestamp=exchange_timestamp + timedelta(milliseconds=50),
        buyer_is_maker=True,
    )


@pytest.fixture
def store(tmp_path):
    database_path = tmp_path / "market_data" / "trades.db"
    trade_store = SQLiteTradeStore(database_path)

    yield trade_store

    trade_store.close()


def test_new_database_has_zero_trades(store):
    assert store.count() == 0


def test_save_one_trade(store):
    event = make_event()

    assert store.save(event) is True
    assert store.count() == 1


def test_save_returns_false_for_duplicate(store):
    event = make_event()

    assert store.save(event) is True
    assert store.save(event) is False
    assert store.count() == 1


def test_duplicate_key_includes_instrument_and_venue(store):
    first = make_event(trade_id="123")
    second = make_event(
        trade_id="123",
        instrument_id="ETH/USDT",
    )
    third = make_event(
        trade_id="123",
        venue="OTHER_EXCHANGE",
    )

    assert store.save_many([first, second, third]) == 3
    assert store.count() == 3


def test_save_many_inserts_multiple_trades(store):
    events = [
        make_event(trade_id="1"),
        make_event(trade_id="2"),
        make_event(trade_id="3"),
    ]

    assert store.save_many(events) == 3
    assert store.count() == 3


def test_save_many_ignores_duplicates(store):
    events = [
        make_event(trade_id="1"),
        make_event(trade_id="1"),
        make_event(trade_id="2"),
    ]

    assert store.save_many(events) == 2
    assert store.count() == 2


def test_save_many_empty_list(store):
    assert store.save_many([]) == 0
    assert store.count() == 0


def test_retrieve_trade(store):
    event = make_event()
    store.save(event)

    retrieved = store.get_trades("BTC/USDT")

    assert len(retrieved) == 1
    assert retrieved[0] == event


def test_retrieved_decimal_values_are_exact(store):
    event = make_event(
        price="50123.12345678",
        quantity="0.00001234",
    )
    store.save(event)

    retrieved = store.get_trades("BTC/USDT")[0]

    assert retrieved.price == Decimal("50123.12345678")
    assert retrieved.quantity == Decimal("0.00001234")


def test_retrieve_is_case_insensitive_for_instrument_id(store):
    store.save(make_event())

    assert len(store.get_trades("btc/usdt")) == 1


def test_retrieve_multiple_trades_in_chronological_order(store):
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    events = [
        make_event(trade_id="3", timestamp=base + timedelta(seconds=3)),
        make_event(trade_id="1", timestamp=base + timedelta(seconds=1)),
        make_event(trade_id="2", timestamp=base + timedelta(seconds=2)),
    ]

    store.save_many(events)
    retrieved = store.get_trades("BTC/USDT")

    assert [event.trade_id for event in retrieved] == ["1", "2", "3"]


def test_filter_by_start_time(store):
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    store.save_many([
        make_event(trade_id="1", timestamp=base),
        make_event(trade_id="2", timestamp=base + timedelta(seconds=10)),
        make_event(trade_id="3", timestamp=base + timedelta(seconds=20)),
    ])

    result = store.get_trades(
        "BTC/USDT",
        start_time=base + timedelta(seconds=10),
    )

    assert [event.trade_id for event in result] == ["2", "3"]


def test_filter_by_end_time(store):
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    store.save_many([
        make_event(trade_id="1", timestamp=base),
        make_event(trade_id="2", timestamp=base + timedelta(seconds=10)),
        make_event(trade_id="3", timestamp=base + timedelta(seconds=20)),
    ])

    result = store.get_trades(
        "BTC/USDT",
        end_time=base + timedelta(seconds=10),
    )

    assert [event.trade_id for event in result] == ["1", "2"]


def test_filter_by_time_range(store):
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    store.save_many([
        make_event(trade_id="1", timestamp=base),
        make_event(trade_id="2", timestamp=base + timedelta(seconds=10)),
        make_event(trade_id="3", timestamp=base + timedelta(seconds=20)),
    ])

    result = store.get_trades(
        "BTC/USDT",
        start_time=base + timedelta(seconds=5),
        end_time=base + timedelta(seconds=15),
    )

    assert [event.trade_id for event in result] == ["2"]


def test_limit_results(store):
    base = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    store.save_many([
        make_event(
            trade_id=str(i),
            timestamp=base + timedelta(seconds=i),
        )
        for i in range(5)
    ])

    result = store.get_trades("BTC/USDT", limit=2)

    assert len(result) == 2
    assert [event.trade_id for event in result] == ["0", "1"]


def test_count_by_instrument(store):
    store.save_many([
        make_event(trade_id="1"),
        make_event(trade_id="2"),
        make_event(trade_id="3", instrument_id="ETH/USDT"),
    ])

    assert store.count("BTC/USDT") == 2
    assert store.count("ETH/USDT") == 1
    assert store.count() == 3


def test_different_instruments_are_isolated(store):
    store.save_many([
        make_event(trade_id="1", instrument_id="BTC/USDT"),
        make_event(trade_id="2", instrument_id="ETH/USDT"),
    ])

    assert len(store.get_trades("BTC/USDT")) == 1
    assert len(store.get_trades("ETH/USDT")) == 1


def test_reject_invalid_event_type(store):
    with pytest.raises(TypeError):
        store.save("not a trade event")


def test_save_many_rejects_invalid_event_without_partial_insert(store):
    events = [
        make_event(trade_id="1"),
        "invalid event",
    ]

    with pytest.raises(TypeError):
        store.save_many(events)

    assert store.count() == 0


def test_reject_empty_instrument_id(store):
    with pytest.raises(ValueError):
        store.get_trades(" ")

    with pytest.raises(ValueError):
        store.count(" ")


@pytest.mark.parametrize("limit", [0, -1, 1.5, True])
def test_reject_invalid_limit(store, limit):
    with pytest.raises(ValueError):
        store.get_trades("BTC/USDT", limit=limit)


def test_reject_naive_time_filter(store):
    naive_time = datetime(2026, 12, 21, 10, 0)

    with pytest.raises(ValueError):
        store.get_trades(
            "BTC/USDT",
            start_time=naive_time,
        )


def test_reject_reversed_time_range(store):
    start = datetime(2026, 12, 21, 11, 0, tzinfo=timezone.utc)
    end = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    with pytest.raises(ValueError):
        store.get_trades(
            "BTC/USDT",
            start_time=start,
            end_time=end,
        )


def test_timestamps_are_normalized_to_utc(store):
    india_time = datetime(
        2026, 12, 21, 15, 30,
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )

    store.save(make_event(timestamp=india_time))
    retrieved = store.get_trades("BTC/USDT")[0]

    assert retrieved.exchange_timestamp.tzinfo == timezone.utc
    assert retrieved.exchange_timestamp.hour == 10
    assert retrieved.exchange_timestamp.minute == 0


def test_time_filter_works_across_timezones(store):
    base_utc = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    store.save_many([
        make_event(trade_id="1", timestamp=base_utc),
        make_event(trade_id="2", timestamp=base_utc + timedelta(seconds=10)),
    ])

    india_start = datetime(
        2026, 12, 21, 15, 30, 5,
        tzinfo=timezone(timedelta(hours=5, minutes=30)),
    )

    result = store.get_trades(
        "BTC/USDT",
        start_time=india_start,
    )

    assert [event.trade_id for event in result] == ["2"]


def test_database_persists_after_reopening(tmp_path):
    database_path = tmp_path / "persistent.db"

    first_store = SQLiteTradeStore(database_path)
    first_store.save(make_event())
    first_store.close()

    second_store = SQLiteTradeStore(database_path)

    try:
        assert second_store.count() == 1
        assert len(second_store.get_trades("BTC/USDT")) == 1
    finally:
        second_store.close()


def test_context_manager_closes_store(tmp_path):
    database_path = tmp_path / "context.db"

    with SQLiteTradeStore(database_path) as trade_store:
        trade_store.save(make_event())
        assert trade_store.count() == 1

    assert trade_store._connection is not None
