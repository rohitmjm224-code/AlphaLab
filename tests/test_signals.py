
import numpy as np
import pandas as pd
import pytest

from python.signals.technical_signals import generate_signals


@pytest.fixture
def sample_data():
    dates = pd.date_range("2025-01-01", periods=80, freq="D")
    prices = np.linspace(100, 180, 80)

    return pd.DataFrame({
        "date": dates,
        "close": prices,
    })


def test_signal_columns_are_created(sample_data):
    result = generate_signals(sample_data)

    expected_columns = [
        "fast_ma",
        "slow_ma",
        "momentum",
        "ma_signal",
        "momentum_signal",
        "ma_position",
        "momentum_position",
    ]

    for column in expected_columns:
        assert column in result.columns


def test_input_data_is_not_modified(sample_data):
    original = sample_data.copy(deep=True)

    generate_signals(sample_data)

    pd.testing.assert_frame_equal(sample_data, original)


def test_positions_are_only_long_or_cash(sample_data):
    result = generate_signals(sample_data)

    assert set(result["ma_position"].unique()).issubset({0, 1})
    assert set(result["momentum_position"].unique()).issubset({0, 1})


def test_positions_are_lagged_by_one_day(sample_data):
    result = generate_signals(sample_data)

    expected_ma_position = (
        result["ma_signal"].shift(1).fillna(0).astype(int)
        .rename("ma_position")
    )

    expected_momentum_position = (
        result["momentum_signal"].shift(1).fillna(0).astype(int)
        .rename("momentum_position")
    )

    pd.testing.assert_series_equal(
        result["ma_position"],
        expected_ma_position,
    )

    pd.testing.assert_series_equal(
        result["momentum_position"],
        expected_momentum_position,
    )


def test_first_position_is_zero(sample_data):
    result = generate_signals(sample_data)

    assert result["ma_position"].iloc[0] == 0
    assert result["momentum_position"].iloc[0] == 0


def test_moving_average_parameters(sample_data):
    result = generate_signals(
        sample_data,
        fast_window=5,
        slow_window=15,
    )

    assert result["fast_ma"].iloc[14] == pytest.approx(
        sample_data["close"].iloc[10:15].mean()
    )

    assert result["slow_ma"].iloc[14] == pytest.approx(
        sample_data["close"].iloc[0:15].mean()
    )


def test_invalid_fast_window_is_rejected(sample_data):
    with pytest.raises(ValueError):
        generate_signals(sample_data, fast_window=0)


def test_fast_window_must_be_smaller(sample_data):
    with pytest.raises(ValueError):
        generate_signals(
            sample_data,
            fast_window=30,
            slow_window=10,
        )


def test_invalid_momentum_window_is_rejected(sample_data):
    with pytest.raises(ValueError):
        generate_signals(sample_data, momentum_window=-5)


def test_empty_data_is_rejected():
    empty_data = pd.DataFrame(columns=["date", "close"])

    with pytest.raises(ValueError):
        generate_signals(empty_data)
