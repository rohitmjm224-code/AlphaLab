"""Turning small bars into larger ones without inventing or hiding data."""

import pandas as pd
import pytest

from data_layer.bars import BarDataError, BarDataset
from data_layer.resample import resample


def minute_bars(minutes, **extra):
    """One bar per minute offset; price and volume identify the minute."""
    start = pd.Timestamp("2026-01-01T00:00:00Z")
    price = [100.0 + minute for minute in minutes]
    frame = pd.DataFrame({
        "timestamp": [start + pd.Timedelta(minutes=m) for m in minutes],
        "open": price,
        "high": [p + 0.5 for p in price],
        "low": [p - 0.5 for p in price],
        "close": price,
        "volume": 2.0,
    })
    for column, value in extra.items():
        frame[column] = value
    return BarDataset.from_frame(
        frame, instrument_id="TEST:BTCUSDT", timeframe="1m", source="test"
    )


def test_prices_and_volume_are_combined_correctly():
    result = resample(minute_bars(range(10)), "5m")

    second = result.dataset.frame.iloc[1]
    assert second["timestamp"] == pd.Timestamp("2026-01-01T00:05:00Z")
    assert (second["open"], second["close"]) == (105.0, 109.0)
    assert (second["high"], second["low"]) == (109.5, 104.5)
    assert second["volume"] == 10.0
    assert result.incomplete == ()
    assert result.dataset.timeframe == pd.Timedelta(minutes=5)


def test_optional_columns_are_combined():
    source = minute_bars(
        range(5),
        buy_volume=1.5,
        sell_volume=0.5,
        trades=3,
        vwap=[100.0, 101.0, 102.0, 103.0, 104.0],
    )

    bar = resample(source, "5m").dataset.frame.iloc[0]

    assert (bar["buy_volume"], bar["sell_volume"], bar["trades"]) == (7.5, 2.5, 15)
    assert bar["vwap"] == 102.0


def test_vwap_is_weighted_by_volume():
    source = minute_bars(
        range(5),
        volume=[6.0, 1.0, 1.0, 1.0, 1.0],
        vwap=[100.0, 110.0, 110.0, 110.0, 110.0],
    )

    assert resample(source, "5m").dataset.frame.iloc[0]["vwap"] == 104.0


def test_incomplete_periods_are_dropped_and_reported():
    # Minute 7 is missing, and the last period has only two minutes.
    minutes = [m for m in range(17) if m != 7]

    result = resample(minute_bars(minutes), "5m")

    assert list(result.dataset.frame["timestamp"].dt.minute) == [0, 10]
    assert result.incomplete == (
        pd.Timestamp("2026-01-01T00:05:00Z"),
        pd.Timestamp("2026-01-01T00:15:00Z"),
    )
    assert result.dataset.missing_bars == 1


def test_source_and_instrument_are_recorded():
    dataset = resample(minute_bars(range(5)), "5m").dataset

    assert dataset.instrument_id == "TEST:BTCUSDT"
    assert dataset.source == "test|resampled:5m"


@pytest.mark.parametrize("target", ["1m", "7x"])
def test_target_must_be_a_larger_known_timeframe(target):
    with pytest.raises(BarDataError):
        resample(minute_bars(range(5)), target)


def test_no_complete_period_is_an_error():
    with pytest.raises(BarDataError):
        resample(minute_bars(range(4)), "5m")
