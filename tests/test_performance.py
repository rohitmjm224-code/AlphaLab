
import numpy as np
import pandas as pd
import pytest

from python.analytics.performance import calculate_performance_metrics


@pytest.fixture
def sample_backtest():
    positions = [0, 1, 1, 0, 1]
    market_returns = [0.0, 0.10, -0.05, 0.0952380952, 0.0434782609]

    net_returns = [0.0, 0.0985, -0.05, -0.0015, 0.0419782609]

    strategy_equity = (1 + pd.Series(net_returns)).cumprod()
    buy_hold_equity = (1 + pd.Series(market_returns)).cumprod()

    return pd.DataFrame({
        "date": pd.date_range("2025-01-01", periods=5, freq="D"),
        "net_strategy_return": net_returns,
        "strategy_equity": strategy_equity,
        "buy_hold_return": market_returns,
        "buy_hold_equity": buy_hold_equity,
        "turnover": [0, 1, 0, 1, 1],
        "transaction_cost": [0, 0.0015, 0, 0.0015, 0.0015],
        "position": positions,
    })


def test_expected_metrics_are_returned(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    expected_keys = [
        "strategy_cagr",
        "benchmark_cagr",
        "strategy_annualized_volatility",
        "benchmark_annualized_volatility",
        "strategy_sharpe_ratio",
        "benchmark_sharpe_ratio",
        "strategy_max_drawdown",
        "benchmark_max_drawdown",
        "strategy_calmar_ratio",
        "benchmark_calmar_ratio",
        "win_rate",
        "market_exposure",
        "active_days",
        "total_turnover",
        "total_transaction_cost",
    ]

    for key in expected_keys:
        assert key in result


def test_active_days_are_calculated(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["active_days"] == 3


def test_market_exposure_is_calculated(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["market_exposure"] == pytest.approx(3 / 5)


def test_turnover_is_summed(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["total_turnover"] == pytest.approx(3.0)


def test_transaction_cost_is_summed(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["total_transaction_cost"] == pytest.approx(0.0045)


def test_win_rate_is_based_on_invested_days(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["win_rate"] == pytest.approx(2 / 3)


def test_max_drawdown_is_non_negative(sample_backtest):
    result = calculate_performance_metrics(
        sample_backtest,
        "position",
    )

    assert result["strategy_max_drawdown"] >= 0
    assert result["benchmark_max_drawdown"] >= 0


def test_input_data_is_not_modified(sample_backtest):
    original = sample_backtest.copy(deep=True)

    calculate_performance_metrics(sample_backtest, "position")

    pd.testing.assert_frame_equal(sample_backtest, original)


def test_invalid_annualization_is_rejected(sample_backtest):
    with pytest.raises(ValueError):
        calculate_performance_metrics(
            sample_backtest,
            "position",
            periods_per_year=0,
        )


def test_negative_risk_free_rate_is_rejected(sample_backtest):
    with pytest.raises(ValueError):
        calculate_performance_metrics(
            sample_backtest,
            "position",
            risk_free_rate=-0.01,
        )


def test_missing_column_is_rejected(sample_backtest):
    with pytest.raises(ValueError):
        calculate_performance_metrics(
            sample_backtest.drop(columns=["strategy_equity"]),
            "position",
        )


def test_invalid_positions_are_rejected(sample_backtest):
    sample_backtest.loc[2, "position"] = 2

    with pytest.raises(ValueError):
        calculate_performance_metrics(sample_backtest, "position")


def test_invalid_equity_is_rejected(sample_backtest):
    sample_backtest.loc[2, "strategy_equity"] = 0

    with pytest.raises(ValueError):
        calculate_performance_metrics(sample_backtest, "position")


def test_duplicate_dates_are_rejected(sample_backtest):
    sample_backtest.loc[2, "date"] = sample_backtest.loc[1, "date"]

    with pytest.raises(ValueError):
        calculate_performance_metrics(sample_backtest, "position")
