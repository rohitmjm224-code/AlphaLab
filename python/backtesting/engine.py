
"""Vectorized long-only backtesting engine for AlphaLab."""

import numpy as np
import pandas as pd

from python.analytics.data_validation import validate_price_data


def run_backtest(
    data: pd.DataFrame,
    position_column: str,
    fee_bps: float = 10.0,
    slippage_bps: float = 5.0,
) -> pd.DataFrame:
    """
    Backtest a long-only strategy using precomputed positions.

    Positions must already be aligned to the day on which they are held.
    AlphaLab's signal generator shifts signals by one day to avoid
    look-ahead bias, so this function does not shift them again.

    Costs are charged on position changes:
        transaction cost = turnover * (fee_bps + slippage_bps) / 10_000

    Returns a copy of the input with daily returns, costs, and equity curves.
    """

    if not isinstance(data, pd.DataFrame):
        raise TypeError("data must be a pandas DataFrame.")

    if not isinstance(position_column, str) or not position_column.strip():
        raise ValueError("position_column must be a non-empty string.")

    for name, value in {
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
    }.items():
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not np.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"{name} must be a finite non-negative number.")

    if position_column not in data.columns:
        raise ValueError(
            f"Position column '{position_column}' was not found."
        )

    result = validate_price_data(data)

    if result.empty:
        raise ValueError("Cannot backtest an empty dataset.")

    positions = pd.to_numeric(
        result[position_column],
        errors="coerce",
    )

    if positions.isna().any() or not np.isfinite(positions).all():
        raise ValueError("Positions must contain finite numeric values.")

    if not positions.isin([0, 1]).all():
        raise ValueError("Positions must be either 0 (cash) or 1 (long).")

    result[position_column] = positions.astype(int)

    # Daily close-to-close market returns.
    result["market_return"] = (
        result["close"].pct_change().fillna(0.0)
    )

    # Positions are already shifted by the signal engine.
    result["gross_strategy_return"] = (
        result[position_column] * result["market_return"]
    )

    # Turnover is the absolute change in exposure.
    # The first observation is treated as a transition from cash.
    result["turnover"] = (
        result[position_column]
        .diff()
        .abs()
        .fillna(result[position_column].iloc[0])
    )

    total_cost_bps = fee_bps + slippage_bps
    cost_rate = total_cost_bps / 10_000.0

    result["transaction_cost"] = result["turnover"] * cost_rate

    result["net_strategy_return"] = (
        result["gross_strategy_return"] - result["transaction_cost"]
    )

    # Buy-and-hold benchmark. No recurring trading costs are assumed.
    result["buy_hold_return"] = result["market_return"]

    # Compound daily returns into equity curves starting at 1.0.
    result["strategy_equity"] = (
        1.0 + result["net_strategy_return"]
    ).cumprod()

    result["buy_hold_equity"] = (
        1.0 + result["buy_hold_return"]
    ).cumprod()

    return result
