
import numpy as np
import pandas as pd
import pytest

from python.features.technical import engineer_features


def create_market_data(rows=40):
    dates = pd.date_range(
        start="2026-01-01",
        periods=rows,
        freq="B"
    )

    close = [
        100 + (i * 2) + (i % 4)
        for i in range(rows)
    ]

    return pd.DataFrame({
        "date": dates,
        "close": close
    })


def test_feature_columns_are_created():
    data = create_market_data()

    result = engineer_features(data)

    expected_columns = [
        "daily_return",
        "sma_5",
        "sma_10",
        "sma_20",
        "ema_5",
        "ema_10",
        "ema_20",
        "momentum_5",
        "momentum_10",
        "momentum_20",
        "volatility_20"
    ]

    for column in expected_columns:
        assert column in result.columns


def test_daily_return_calculation():
    data = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=3, freq="D"),
        "close": [100, 110, 121]
    })

    result = engineer_features(
        data,
        sma_windows=(2,),
        ema_windows=(2,),
        momentum_windows=(1,),
        volatility_window=2
    )

    assert np.isnan(result.loc[0, "daily_return"])
    assert result.loc[1, "daily_return"] == pytest.approx(0.10)
    assert result.loc[2, "daily_return"] == pytest.approx(0.10)


def test_sma_calculation():
    data = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=3, freq="D"),
        "close": [100, 110, 120]
    })

    result = engineer_features(
        data,
        sma_windows=(2,),
        ema_windows=(2,),
        momentum_windows=(1,),
        volatility_window=2
    )

    assert np.isnan(result.loc[0, "sma_2"])
    assert result.loc[1, "sma_2"] == pytest.approx(105)
    assert result.loc[2, "sma_2"] == pytest.approx(115)


def test_momentum_calculation():
    data = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=3, freq="D"),
        "close": [100, 110, 120]
    })

    result = engineer_features(
        data,
        sma_windows=(2,),
        ema_windows=(2,),
        momentum_windows=(1,),
        volatility_window=2
    )

    assert result.loc[1, "momentum_1"] == pytest.approx(0.10)
    assert result.loc[2, "momentum_1"] == pytest.approx(
        120 / 110 - 1
    )


def test_ema_calculation():
    data = pd.DataFrame({
        "date": pd.date_range("2026-01-01", periods=3, freq="D"),
        "close": [100, 110, 120]
    })

    result = engineer_features(
        data,
        sma_windows=(2,),
        ema_windows=(2,),
        momentum_windows=(1,),
        volatility_window=2
    )

    # EMA with span=2 has alpha = 2 / (2 + 1).
    expected_ema = (110 * (2 / 3)) + (100 * (1 / 3))

    assert np.isnan(result.loc[0, "ema_2"])
    assert result.loc[1, "ema_2"] == pytest.approx(expected_ema)


def test_volatility_is_non_negative():
    data = create_market_data()

    result = engineer_features(
        data,
        sma_windows=(5,),
        ema_windows=(5,),
        momentum_windows=(5,),
        volatility_window=5
    )

    valid_volatility = result["volatility_5"].dropna()

    assert len(valid_volatility) > 0
    assert (valid_volatility >= 0).all()


def test_features_do_not_modify_original_data():
    data = create_market_data()
    original = data.copy()

    engineer_features(data)

    pd.testing.assert_frame_equal(data, original)


def test_invalid_window_is_rejected():
    data = create_market_data()

    with pytest.raises(ValueError):
        engineer_features(data, sma_windows=(0,))


def test_duplicate_windows_are_rejected():
    data = create_market_data()

    with pytest.raises(ValueError):
        engineer_features(data, sma_windows=(5, 5))


def test_invalid_volatility_window_is_rejected():
    data = create_market_data()

    with pytest.raises(ValueError):
        engineer_features(data, volatility_window=1)
