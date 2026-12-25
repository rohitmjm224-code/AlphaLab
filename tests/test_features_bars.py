"""Features must be correct and must never look into the future."""

import numpy as np
import pandas as pd

from data_layer.bars import BarDataset
from prediction.features import build_features


def make_dataset(closes, skip=(), volumes=None, taker=True, scale=1.0):
    count = len(closes)
    close = np.array(closes, dtype=float) * scale
    frame = pd.DataFrame({
        "timestamp": pd.date_range("2026-01-01", periods=count, freq="h", tz="UTC"),
        "open": close,
        "high": close * 1.01,
        "low": close * 0.99,
        "close": close,
        "volume": volumes if volumes is not None else np.full(count, 10.0),
    })
    if taker:
        frame["buy_volume"] = frame["volume"] * 0.75
        frame["sell_volume"] = frame["volume"] * 0.25
    return BarDataset.from_frame(
        frame.drop(index=list(skip)),
        instrument_id="TEST:BTCUSDT",
        timeframe="1h",
        source="test",
    )


def wavy(count=80):
    return [100 + 5 * np.sin(i / 3) + (i % 7) for i in range(count)]


def hour(index):
    return pd.Timestamp("2026-01-01T00:00:00Z") + pd.Timedelta(hours=index)


def test_first_and_last_rows():
    table, columns = build_features(make_dataset(wavy()))

    assert table["timestamp"].iloc[0] == hour(24)  # needs 24 earlier returns
    assert table["timestamp"].iloc[-1] == hour(78)  # the last bar has no target
    assert table["available_at"].iloc[0] == hour(25)
    assert not table[columns].isna().any().any()


def test_values_and_target():
    closes = wavy()
    table, _ = build_features(make_dataset(closes))
    row = table.set_index("timestamp").loc[hour(30)]

    assert np.isclose(row["return_1"], closes[30] / closes[29] - 1)
    assert np.isclose(row["return_24"], closes[30] / closes[6] - 1)
    assert np.isclose(row["ma_ratio_24"], closes[30] / np.mean(closes[7:31]) - 1)
    assert np.isclose(row["next_return"], closes[31] / closes[30] - 1)
    assert row["next_up"] == int(closes[31] > closes[30])
    assert np.isclose(row["imbalance"], 0.5)
    assert np.isclose(row["volume_ratio_24"], 1.0)


def test_future_bars_cannot_change_past_features():
    closes = wavy()
    changed = closes[:50] + [value * 3 for value in closes[50:]]
    volumes = np.full(80, 10.0)
    volumes[50:] = 999.0

    before, columns = build_features(make_dataset(closes))
    after, _ = build_features(make_dataset(changed, volumes=volumes))

    past = before["timestamp"] < hour(50)
    pd.testing.assert_frame_equal(
        before.loc[past, columns], after.loc[past, columns]
    )


def test_nothing_is_computed_across_a_gap():
    table, _ = build_features(make_dataset(wavy(), skip=[40]))
    times = set(table["timestamp"])

    assert hour(39) not in times  # its next hour is missing
    assert not any(hour(i) in times for i in range(41, 65))  # window has the gap
    assert hour(65) in times


def test_features_do_not_depend_on_the_price_level():
    cheap, columns = build_features(make_dataset(wavy()))
    dear, _ = build_features(make_dataset(wavy(), scale=1000))

    pd.testing.assert_frame_equal(cheap[columns], dear[columns])


def test_rsi_extremes():
    rising, _ = build_features(make_dataset(range(100, 180)))
    falling, _ = build_features(make_dataset(range(180, 100, -1)))
    flat, _ = build_features(make_dataset([100] * 80))

    assert (rising["rsi_14"] == 100).all()
    assert (falling["rsi_14"] == 0).all()
    assert (flat["rsi_14"] == 50).all()


def test_no_traded_volume_is_neutral():
    table, _ = build_features(make_dataset(wavy(), volumes=np.zeros(80)))

    assert (table["volume_ratio_24"] == 1).all()
    assert (table["imbalance"] == 0).all()


def test_imbalance_is_only_offered_when_the_data_has_it():
    _, columns = build_features(make_dataset(wavy(), taker=False))

    assert "imbalance" not in columns
