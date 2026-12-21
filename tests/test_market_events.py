
"""Tests for normalized market events and Binance trade streams."""

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from market_data.providers.binance import BinanceTradeStream


@pytest.fixture
def received_time():
    return datetime(2026, 12, 21, 12, 0, 1, tzinfo=timezone.utc)


@pytest.fixture
def binance_message():
    return {
        "e": "trade",
        "E": 1797854401000,
        "s": "BTCUSDT",
        "t": 123456789,
        "p": "90000.50",
        "q": "0.002",
        "T": 1797854400000,
        "m": True,
        "M": True,
    }


def test_trade_event_calculates_notional(received_time):
    event = TradeEvent(
        instrument_id="BINANCE:BTCUSDT",
        venue="BINANCE",
        price=Decimal("90000"),
        quantity=Decimal("0.002"),
        trade_id="123",
        exchange_timestamp=received_time,
        received_timestamp=received_time,
        buyer_is_maker=True,
    )

    assert event.notional == Decimal("180.000")


def test_trade_event_normalizes_identifiers(received_time):
    event = TradeEvent(
        instrument_id=" binance:btcusdt ",
        venue=" binance ",
        price="100",
        quantity="2",
        trade_id="123",
        exchange_timestamp=received_time,
        received_timestamp=received_time,
        buyer_is_maker=False,
    )

    assert event.instrument_id == "BINANCE:BTCUSDT"
    assert event.venue == "BINANCE"


def test_trade_event_rejects_zero_price(received_time):
    with pytest.raises(ValueError, match="price must be positive"):
        TradeEvent(
            instrument_id="BINANCE:BTCUSDT",
            venue="BINANCE",
            price="0",
            quantity="1",
            trade_id="123",
            exchange_timestamp=received_time,
            received_timestamp=received_time,
            buyer_is_maker=False,
        )


def test_trade_event_rejects_negative_quantity(received_time):
    with pytest.raises(ValueError, match="quantity must be positive"):
        TradeEvent(
            instrument_id="BINANCE:BTCUSDT",
            venue="BINANCE",
            price="100",
            quantity="-1",
            trade_id="123",
            exchange_timestamp=received_time,
            received_timestamp=received_time,
            buyer_is_maker=False,
        )


def test_trade_event_rejects_naive_timestamp():
    naive_time = datetime(2026, 12, 21, 12, 0, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        TradeEvent(
            instrument_id="BINANCE:BTCUSDT",
            venue="BINANCE",
            price="100",
            quantity="1",
            trade_id="123",
            exchange_timestamp=naive_time,
            received_timestamp=naive_time,
            buyer_is_maker=False,
        )


def test_trade_event_rejects_invalid_side_type(received_time):
    with pytest.raises(ValueError, match="must be a boolean"):
        TradeEvent(
            instrument_id="BINANCE:BTCUSDT",
            venue="BINANCE",
            price="100",
            quantity="1",
            trade_id="123",
            exchange_timestamp=received_time,
            received_timestamp=received_time,
            buyer_is_maker="true",
        )


def test_trade_event_calculates_latency(received_time):
    exchange_time = datetime(
        2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc
    )

    event = TradeEvent(
        instrument_id="BINANCE:BTCUSDT",
        venue="BINANCE",
        price="100",
        quantity="1",
        trade_id="123",
        exchange_timestamp=exchange_time,
        received_timestamp=received_time,
        buyer_is_maker=False,
    )

    assert event.latency_ms == 1000.0


def test_binance_builds_stream_url():
    adapter = BinanceTradeStream()

    assert adapter.build_stream_url("BTCUSDT") == (
        "wss://stream.binance.com:9443/ws/btcusdt@trade"
    )


def test_binance_rejects_invalid_symbol():
    adapter = BinanceTradeStream()

    with pytest.raises(ValueError):
        adapter.build_stream_url("BTC/USDT")


def test_binance_normalizes_trade_message(
    binance_message, received_time
):
    adapter = BinanceTradeStream()

    event = adapter.parse_trade_message(
        binance_message,
        received_timestamp=received_time,
    )

    assert event.instrument_id == "BINANCE:BTCUSDT"
    assert event.price == Decimal("90000.50")
    assert event.quantity == Decimal("0.002")
    assert event.trade_id == "123456789"
    assert event.buyer_is_maker is True


def test_binance_maps_exchange_symbol(binance_message, received_time):
    adapter = BinanceTradeStream(
        symbol_map={"BTCUSDT": "BTC/USDT"}
    )

    event = adapter.parse_trade_message(
        binance_message,
        received_timestamp=received_time,
    )

    assert event.instrument_id == "BINANCE:BTC/USDT"


def test_binance_accepts_json_string(binance_message, received_time):
    import json

    adapter = BinanceTradeStream()

    event = adapter.parse_trade_message(
        json.dumps(binance_message),
        received_timestamp=received_time,
    )

    assert event.price == Decimal("90000.50")


def test_binance_rejects_invalid_json():
    adapter = BinanceTradeStream()

    with pytest.raises(ValueError, match="Invalid JSON"):
        adapter.parse_trade_message("{invalid-json")


def test_binance_rejects_non_trade_message():
    adapter = BinanceTradeStream()

    with pytest.raises(ValueError, match="not a Binance trade"):
        adapter.parse_trade_message({"e": "kline"})


def test_binance_rejects_incomplete_message():
    adapter = BinanceTradeStream()

    with pytest.raises(ValueError, match="missing valid required fields"):
        adapter.parse_trade_message({"e": "trade", "s": "BTCUSDT"})


def test_binance_rejects_naive_receipt_timestamp(
    binance_message,
):
    adapter = BinanceTradeStream()
    naive_time = datetime(2026, 12, 21, 12, 0, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        adapter.parse_trade_message(
            binance_message,
            received_timestamp=naive_time,
        )


def test_binance_rejects_invalid_reconnect_settings():
    with pytest.raises(ValueError):
        BinanceTradeStream(reconnect_initial_delay=0)

    with pytest.raises(ValueError):
        BinanceTradeStream(
            reconnect_initial_delay=5,
            reconnect_max_delay=2,
        )
