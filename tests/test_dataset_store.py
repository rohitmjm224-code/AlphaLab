"""Saving a dataset with its description, and getting the same one back."""

import pandas as pd
import pytest

from data_layer.bars import BarDataError, BarDataset
from data_layer.store import list_datasets, load_dataset, save_dataset


def make_dataset(close=105.0, instrument="TEST:BTCUSDT"):
    frame = pd.DataFrame({
        "timestamp": ["2026-01-01T00:00:00Z", "2026-01-01T02:00:00Z"],
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": [close, 0.1 + 0.2 + 100],  # not exact in short decimals
        "volume": [1 / 3, 2 / 3],
    })
    return BarDataset.from_frame(
        frame, instrument_id=instrument, timeframe="1h", source="test-source"
    )


def test_round_trip_is_exact(tmp_path):
    original = make_dataset()
    save_dataset(original, tmp_path, "btc_1h")

    loaded = load_dataset(tmp_path, "btc_1h")

    pd.testing.assert_frame_equal(loaded.frame, original.frame, check_exact=True)
    assert loaded.instrument_id == "TEST:BTCUSDT"
    assert loaded.timeframe == pd.Timedelta(hours=1)
    assert loaded.source == "test-source"
    assert loaded.missing_bars == 1


def test_saved_datasets_are_listed_with_their_description(tmp_path):
    save_dataset(make_dataset(instrument="TEST:ETHUSDT"), tmp_path, "eth")
    save_dataset(make_dataset(), tmp_path, "btc")

    listed = list_datasets(tmp_path)

    assert [item["name"] for item in listed] == ["btc", "eth"]
    assert listed[0]["instrument_id"] == "TEST:BTCUSDT"
    assert listed[0]["timeframe"] == "1h"
    assert listed[0]["bars"] == 2
    assert listed[0]["missing_bars"] == 1


def test_listing_an_absent_folder_is_empty(tmp_path):
    assert list_datasets(tmp_path / "none") == []


def test_an_existing_dataset_is_not_overwritten_by_accident(tmp_path):
    save_dataset(make_dataset(), tmp_path, "btc")

    with pytest.raises(FileExistsError):
        save_dataset(make_dataset(close=101.0), tmp_path, "btc")

    assert load_dataset(tmp_path, "btc").frame.loc[0, "close"] == 105.0
    save_dataset(make_dataset(close=101.0), tmp_path, "btc", overwrite=True)
    assert load_dataset(tmp_path, "btc").frame.loc[0, "close"] == 101.0


def test_a_changed_data_file_is_detected(tmp_path):
    save_dataset(make_dataset(), tmp_path, "btc")
    path = tmp_path / "btc.csv"
    path.write_text(path.read_text().replace("105.0", "106.0"))

    with pytest.raises(BarDataError):
        load_dataset(tmp_path, "btc")


@pytest.mark.parametrize("name", ["", "../escape", "a/b", "with space", ".hidden"])
def test_unsafe_names_are_rejected(tmp_path, name):
    with pytest.raises(ValueError):
        save_dataset(make_dataset(), tmp_path, name)


def test_unknown_dataset(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset(tmp_path, "missing")
