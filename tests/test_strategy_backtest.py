"""Turning probabilities into positions, with costs counted honestly."""

import numpy as np
import pandas as pd
import pytest

from strategy.backtest import buy_and_hold, run_backtest, summarize

COST = 0.0011  # 10 bps fee + 1 bps slippage per position change


def predictions(probability, returns, hours=None):
    hours = range(len(probability)) if hours is None else hours
    start = pd.Timestamp("2026-03-01T00:00:00Z")
    return pd.DataFrame({
        "timestamp": [start + pd.Timedelta(hours=h) for h in hours],
        "probability_up": probability,
        "next_return": returns,
    })


EXAMPLE = predictions([0.6, 0.7, 0.4, 0.6], [0.01, -0.02, 0.5, 0.03])


def test_hold_only_when_probability_is_above_one_half():
    table = run_backtest(predictions([0.5, 0.5001, 0.49], [0.0, 0.0, 0.0]))

    assert list(table["position"]) == [0, 1, 0]


def test_costs_are_charged_on_every_position_change():
    table = run_backtest(EXAMPLE)

    # Buy, hold, sell, then buy again and sell at the end.
    np.testing.assert_allclose(table["cost"], [COST, 0, COST, 2 * COST])
    np.testing.assert_allclose(table["gross_return"], [0.01, -0.02, 0, 0.03])
    np.testing.assert_allclose(
        table["net_return"], [0.01 - COST, -0.02, -COST, 0.03 - 2 * COST]
    )
    assert table["net_equity"].iloc[-1] == pytest.approx(
        np.prod(1 + table["net_return"])
    )


def test_without_costs_net_equals_gross():
    table = run_backtest(EXAMPLE, fee_bps=0, slippage_bps=0)

    np.testing.assert_allclose(table["net_return"], table["gross_return"])


def test_outcomes_never_change_decisions():
    other = EXAMPLE.assign(next_return=-EXAMPLE["next_return"])

    pd.testing.assert_series_equal(
        run_backtest(other)["position"], run_backtest(EXAMPLE)["position"]
    )


def test_buy_and_hold_pays_to_enter_and_leave_once():
    table = buy_and_hold(EXAMPLE)

    assert list(table["position"]) == [1, 1, 1, 1]
    np.testing.assert_allclose(table["cost"], [COST, 0, 0, COST])


def test_a_gap_closes_the_position():
    table = run_backtest(
        predictions([0.9, 0.9, 0.9], [0.0, 0.0, 0.0], hours=[0, 1, 5])
    )

    np.testing.assert_allclose(table["cost"], [COST, COST, 2 * COST])


def test_summary_of_the_example():
    summary = summarize(run_backtest(EXAMPLE))

    assert summary["trades"] == 2
    assert summary["exposure"] == 0.75
    assert summary["win_rate"] == 0.5
    assert summary["total_cost"] == pytest.approx(4 * COST)
    first_trade = (1 + 0.01 - COST) * (1 - 0.02) * (1 - COST) - 1
    second_trade = 0.03 - 2 * COST
    assert summary["profit_factor"] == pytest.approx(second_trade / -first_trade)


def test_drawdown_and_returns():
    table = run_backtest(
        predictions([0.9] * 3, [0.10, -0.50, 0.10]), fee_bps=0, slippage_bps=0
    )
    summary = summarize(table)

    assert summary["gross_return"] == pytest.approx(1.1 * 0.5 * 1.1 - 1)
    assert summary["net_return"] == pytest.approx(summary["gross_return"])
    assert summary["max_drawdown"] == pytest.approx(0.5)


def test_a_loss_in_the_first_hour_counts_as_drawdown():
    table = run_backtest(predictions([0.9], [-0.2]), fee_bps=0, slippage_bps=0)

    assert summarize(table)["max_drawdown"] == pytest.approx(0.2)


def test_never_trading():
    summary = summarize(run_backtest(predictions([0.1] * 5, [0.01] * 5)))

    assert (summary["trades"], summary["net_return"], summary["sharpe"]) == (0, 0, 0)
    assert summary["win_rate"] is None
    assert summary["profit_factor"] is None


@pytest.mark.parametrize("hours", [[1, 0], [0, 0]])
def test_unordered_or_repeated_times_are_rejected(hours):
    with pytest.raises(ValueError):
        run_backtest(predictions([0.9, 0.9], [0.0, 0.0], hours=hours))


def test_negative_costs_are_rejected():
    with pytest.raises(ValueError):
        run_backtest(EXAMPLE, fee_bps=-1)
