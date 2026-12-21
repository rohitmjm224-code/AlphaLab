
import numpy as np
import pandas as pd
import pytest

from python.backtesting.engine import run_backtest


@pytest.fixture
def backtest_data():
    return pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=5, freq="D"),
        "close": [100.0, 110.0, 105.0, 115.0, 120.0],
        "position": [0, 1, 1, 0, 1],
    })


def test_backtest_creates_expected_columns(backtest_data):
    result = run_backtest(backtest_data, "position")

    expected = [
        "market_return",
        "gross_strategy_return",
        "turnover",
        "transaction_cost",
        "net_strategy_return",
        "buy_hold_return",
        "strategy_equity",
        "buy_hold_equity",
    ]

    for column in expected:
        assert column in result.columns


def test_market_returns_are_calculated_correctly(backtest_data):
    result = run_backtest(backtest_data, "position")

    assert result["market_return"].iloc[0] == 0.0
    assert result["market_return"].iloc[1] == pytest.approx(0.10)
    assert result["market_return"].iloc[2] == pytest.approx(
        105 / 110 - 1
    )


def test_strategy_uses_supplied_positions_without_shifting(backtest_data):
    result = run_backtest(
        backtest_data,
        "position",
        fee_bps=0,
        slippage_bps=0,
    )

    expected = (
        backtest_data["position"]
        * result["market_return"]
    )

    np.testing.assert_allclose(
        result["gross_strategy_return"],
        expected,
    )


def test_turnover_is_calculated_correctly(backtest_data):
    result = run_backtest(backtest_data, "position")

    expected = [0, 1, 0, 1, 1]

    assert result["turnover"].tolist() == expected


def test_transaction_costs_are_calculated(backtest_data):
    result = run_backtest(
        backtest_data,
        "position",
        fee_bps=10,
        slippage_bps=5,
    )

    expected_costs = [0, 0.0015, 0, 0.0015, 0.0015]

    np.testing.assert_allclose(
        result["transaction_cost"],
        expected_costs,
    )


def test_net_return_equals_gross_return_minus_cost(backtest_data):
    result = run_backtest(backtest_data, "position")

    expected = (
        result["gross_strategy_return"]
        - result["transaction_cost"]
    )

    np.testing.assert_allclose(
        result["net_strategy_return"],
        expected,
    )


def test_buy_and_hold_matches_market_returns(backtest_data):
    result = run_backtest(backtest_data, "position")

    np.testing.assert_allclose(
        result["buy_hold_return"],
        result["market_return"],
    )


def test_equity_curves_start_at_one(backtest_data):
    result = run_backtest(backtest_data, "position")

    assert result["strategy_equity"].iloc[0] == pytest.approx(1.0)
    assert result["buy_hold_equity"].iloc[0] == pytest.approx(1.0)


def test_input_data_is_not_modified(backtest_data):
    original = backtest_data.copy(deep=True)

    run_backtest(backtest_data, "position")

    pd.testing.assert_frame_equal(backtest_data, original)


def test_missing_position_column_is_rejected(backtest_data):
    with pytest.raises(ValueError):
        run_backtest(backtest_data, "unknown_position")


def test_invalid_positions_are_rejected(backtest_data):
    backtest_data.loc[2, "position"] = 2

    with pytest.raises(ValueError):
        run_backtest(backtest_data, "position")


def test_negative_cost_is_rejected(backtest_data):
    with pytest.raises(ValueError):
        run_backtest(
            backtest_data,
            "position",
            fee_bps=-1,
        )


def test_invalid_slippage_is_rejected(backtest_data):
    with pytest.raises(ValueError):
        run_backtest(
            backtest_data,
            "position",
            slippage_bps=float("nan"),
        )


def test_non_numeric_position_is_rejected(backtest_data):
    backtest_data["position"] = backtest_data["position"].astype(object)
    backtest_data.loc[2, "position"] = "invalid"

    with pytest.raises(ValueError):
        run_backtest(backtest_data, "position")
