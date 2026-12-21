
"""Tests for AlphaLab's global instrument master."""

from decimal import Decimal

import pytest

from core.instruments import AssetClass, Instrument, InstrumentRegistry


@pytest.fixture
def sample_instruments():
    return [
        Instrument(
            symbol="BTC/USDT",
            name="Bitcoin",
            asset_class=AssetClass.CRYPTO,
            venue="BINANCE",
            base_currency="BTC",
            quote_currency="USDT",
            tick_size="0.01",
            lot_size="0.00001",
        ),
        Instrument(
            symbol="RELIANCE",
            name="Reliance Industries",
            asset_class=AssetClass.EQUITY,
            venue="NSE",
            quote_currency="INR",
            tick_size="0.05",
            lot_size="1",
            timezone="Asia/Kolkata",
        ),
        Instrument(
            symbol="AAPL",
            name="Apple Inc.",
            asset_class=AssetClass.EQUITY,
            venue="NASDAQ",
            quote_currency="USD",
            tick_size="0.01",
            lot_size="1",
            timezone="America/New_York",
        ),
        Instrument(
            symbol="SPY",
            name="SPDR S&P 500 ETF",
            asset_class=AssetClass.ETF,
            venue="NYSE_ARCA",
            quote_currency="USD",
            tick_size="0.01",
            lot_size="1",
            timezone="America/New_York",
        ),
        Instrument(
            symbol="EUR/USD",
            name="Euro versus US Dollar",
            asset_class=AssetClass.FX,
            venue="FX",
            base_currency="EUR",
            quote_currency="USD",
            tick_size="0.00001",
            lot_size="1000",
        ),
    ]


def test_instrument_normalizes_identifiers():
    instrument = Instrument(
        symbol=" aapl ",
        name="Apple Inc.",
        asset_class=AssetClass.EQUITY,
        venue=" nasdaq ",
        quote_currency="usd",
        tick_size="0.01",
        lot_size="1",
    )

    assert instrument.symbol == "AAPL"
    assert instrument.venue == "NASDAQ"
    assert instrument.quote_currency == "USD"
    assert instrument.instrument_id == "NASDAQ:AAPL"


def test_instrument_uses_decimal_precision():
    instrument = Instrument(
        symbol="BTC/USDT",
        name="Bitcoin",
        asset_class=AssetClass.CRYPTO,
        venue="BINANCE",
        base_currency="BTC",
        quote_currency="USDT",
        tick_size="0.01",
        lot_size="0.00001",
    )

    assert instrument.tick_size == Decimal("0.01")
    assert instrument.lot_size == Decimal("0.00001")


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "invalid"])
def test_invalid_tick_size_is_rejected(value):
    with pytest.raises(ValueError):
        Instrument(
            symbol="AAPL",
            name="Apple Inc.",
            asset_class=AssetClass.EQUITY,
            venue="NASDAQ",
            quote_currency="USD",
            tick_size=value,
            lot_size="1",
        )


def test_invalid_lot_size_is_rejected():
    with pytest.raises(ValueError):
        Instrument(
            symbol="AAPL",
            name="Apple Inc.",
            asset_class=AssetClass.EQUITY,
            venue="NASDAQ",
            quote_currency="USD",
            tick_size="0.01",
            lot_size="0",
        )


def test_crypto_requires_base_currency():
    with pytest.raises(ValueError, match="base_currency is required"):
        Instrument(
            symbol="BTC/USDT",
            name="Bitcoin",
            asset_class=AssetClass.CRYPTO,
            venue="BINANCE",
            quote_currency="USDT",
            tick_size="0.01",
            lot_size="0.00001",
        )


def test_fx_requires_base_currency():
    with pytest.raises(ValueError, match="base_currency is required"):
        Instrument(
            symbol="EUR/USD",
            name="Euro versus US Dollar",
            asset_class=AssetClass.FX,
            venue="FX",
            quote_currency="USD",
            tick_size="0.00001",
            lot_size="1000",
        )


def test_base_and_quote_currency_must_differ():
    with pytest.raises(ValueError, match="must be different"):
        Instrument(
            symbol="USD/USD",
            name="Invalid currency pair",
            asset_class=AssetClass.FX,
            venue="FX",
            base_currency="USD",
            quote_currency="USD",
            tick_size="0.00001",
            lot_size="1000",
        )


def test_invalid_timezone_is_rejected():
    with pytest.raises(ValueError, match="Unknown timezone"):
        Instrument(
            symbol="AAPL",
            name="Apple Inc.",
            asset_class=AssetClass.EQUITY,
            venue="NASDAQ",
            quote_currency="USD",
            tick_size="0.01",
            lot_size="1",
            timezone="Invalid/Timezone",
        )


def test_instrument_is_immutable(sample_instruments):
    instrument = sample_instruments[0]

    with pytest.raises(AttributeError):
        instrument.symbol = "ETH/USDT"


def test_registry_register_and_retrieve(sample_instruments):
    registry = InstrumentRegistry()
    instrument = sample_instruments[0]

    registry.register(instrument)

    assert len(registry) == 1
    assert registry.get("BINANCE:BTC/USDT") == instrument


def test_registry_rejects_duplicate_instrument(sample_instruments):
    registry = InstrumentRegistry()
    instrument = sample_instruments[0]

    registry.register(instrument)

    with pytest.raises(ValueError, match="already registered"):
        registry.register(instrument)


def test_registry_rejects_non_instrument():
    registry = InstrumentRegistry()

    with pytest.raises(TypeError):
        registry.register("BTC/USDT")


def test_registry_lists_instruments_deterministically(sample_instruments):
    registry = InstrumentRegistry()

    for instrument in reversed(sample_instruments):
        registry.register(instrument)

    identifiers = [
        instrument.instrument_id
        for instrument in registry.list_all()
    ]

    assert identifiers == sorted(identifiers)


def test_registry_filters_by_asset_class(sample_instruments):
    registry = InstrumentRegistry()

    for instrument in sample_instruments:
        registry.register(instrument)

    equities = registry.filter_by_asset_class(AssetClass.EQUITY)

    assert len(equities) == 2
    assert all(
        instrument.asset_class == AssetClass.EQUITY
        for instrument in equities
    )


def test_registry_filters_by_venue(sample_instruments):
    registry = InstrumentRegistry()

    for instrument in sample_instruments:
        registry.register(instrument)

    instruments = registry.filter_by_venue("nasdaq")

    assert len(instruments) == 1
    assert instruments[0].symbol == "AAPL"


def test_registry_filters_by_currency(sample_instruments):
    registry = InstrumentRegistry()

    for instrument in sample_instruments:
        registry.register(instrument)

    instruments = registry.filter_by_currency("USD")

    assert {instrument.symbol for instrument in instruments} == {
        "AAPL",
        "SPY",
        "EUR/USD",
    }


def test_registry_contains(sample_instruments):
    registry = InstrumentRegistry()
    registry.register(sample_instruments[0])

    assert "binance:btc/usdt" in registry
    assert "NASDAQ:AAPL" not in registry


def test_registry_remove(sample_instruments):
    registry = InstrumentRegistry()
    instrument = sample_instruments[0]
    registry.register(instrument)

    removed = registry.remove("BINANCE:BTC/USDT")

    assert removed == instrument
    assert len(registry) == 0


def test_registry_get_missing_instrument():
    registry = InstrumentRegistry()

    with pytest.raises(KeyError, match="Instrument not found"):
        registry.get("NASDAQ:AAPL")
