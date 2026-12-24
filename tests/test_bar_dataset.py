"""Behaviour of the common bar dataset and its loaders."""

import pandas as pd
import pytest

from data_layer.bars import BarDataError, BarDataset
from data_layer.loaders import from_daily_history, load_alphalab_bars, load_csv


def make_frame(times, **overrides):
    frame = pd.DataFrame({
        "timestamp": times,
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": 105.0,
        "volume": 1.0,
    })
    for column, value in overrides.items():
        frame[column] = value
    return frame


HOURS = ["2026-01-01T00:00:00Z", "2026-01-01T01:00:00Z", "2026-01-01T02:00:00Z"]


def build(frame, timeframe="1h"):
    return BarDataset.from_frame(
        frame, instrument_id="TEST:BTCUSDT", timeframe=timeframe, source="test"
    )


def test_valid_bars_are_accepted_in_utc():
    dataset = build(make_frame(HOURS))

    assert str(dataset.frame["timestamp"].dt.tz) == "UTC"
    assert dataset.timeframe == pd.Timedelta(hours=1)
    assert dataset.missing_bars == 0
    assert dataset.gaps() == []


def test_close_times_say_when_each_bar_becomes_usable():
    dataset = build(make_frame(HOURS))

    assert dataset.close_times.iloc[0] == pd.Timestamp("2026-01-01T01:00:00Z")


def test_gaps_are_reported_and_not_filled():
    dataset = build(make_frame([HOURS[0], "2026-01-01T04:00:00Z"]))

    assert len(dataset.frame) == 2
    assert dataset.missing_bars == 3
    assert dataset.gaps() == [(
        pd.Timestamp("2026-01-01T01:00:00Z"),
        pd.Timestamp("2026-01-01T03:00:00Z"),
    )]


def test_the_callers_frame_is_not_shared():
    frame = make_frame(HOURS)
    dataset = build(frame)
    frame.loc[0, "close"] = 1.0
    handed_out = dataset.frame
    handed_out.loc[0, "close"] = 2.0

    assert dataset.frame.loc[0, "close"] == 105.0


@pytest.mark.parametrize("overrides", [
    {"high": 100.0},  # below the close
    {"low": 101.0},  # above the open
    {"close": -1.0},
    {"open": float("nan")},
    {"volume": -1.0},
    {"volume": float("inf")},
])
def test_impossible_values_are_rejected(overrides):
    with pytest.raises(BarDataError):
        build(make_frame(HOURS, **overrides))


@pytest.mark.parametrize("times", [
    [HOURS[0], HOURS[0]],  # duplicate
    [HOURS[1], HOURS[0]],  # unordered
    ["2026-01-01T00:30:00Z"],  # not on the hour
    ["2026-01-01T00:00:00"],  # no time zone
    [],
])
def test_bad_timestamps_are_rejected(times):
    with pytest.raises(BarDataError):
        build(make_frame(times))


def test_missing_column_and_unknown_timeframe_are_rejected():
    with pytest.raises(BarDataError):
        build(make_frame(HOURS).drop(columns="volume"))
    with pytest.raises(BarDataError):
        build(make_frame(HOURS), timeframe="7x")


def test_csv_upload(tmp_path):
    path = tmp_path / "bars.csv"
    make_frame(HOURS).to_csv(path, index=False)

    dataset = load_csv(path, instrument_id="TEST:BTCUSDT", timeframe="1h")

    assert len(dataset.frame) == 3
    assert dataset.source == "csv:bars.csv"


def test_alphalab_one_minute_bars(tmp_path):
    path = tmp_path / "bars.csv"
    path.write_text(
        "minute_utc_epoch_s,open,high,low,close,volume,"
        "buy_volume,sell_volume,trades,vwap,imbalance\n"
        "0,1,2,0.5,1.5,10,6,4,3,1.2,0.2\n"
    )

    dataset = load_alphalab_bars(path, instrument_id="BINANCE:BTCUSDT")

    assert dataset.timeframe == pd.Timedelta(minutes=1)
    assert dataset.frame.loc[0, "timestamp"] == pd.Timestamp("1970-01-01T00:00:00Z")
    assert dataset.frame.loc[0, "buy_volume"] == 6.0


def test_daily_history_from_alphalab_1():
    history = make_frame(pd.to_datetime(["2026-01-01", "2026-01-02"]))
    history = history.rename(columns={"timestamp": "date"})

    dataset = from_daily_history(history, instrument_id="YAHOO:BTC-USD")

    assert dataset.timeframe == pd.Timedelta(days=1)
    assert dataset.frame.loc[1, "timestamp"] == pd.Timestamp("2026-01-02T00:00:00Z")
