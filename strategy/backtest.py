"""Long-or-cash backtest of next-bar predictions.

A row's probability decides the position held over the following bar, and only
the probability is used to decide it. Trades are assumed to fill at the closing
price of the decision bar, which is slightly optimistic. Cost is charged on each
position change, including closing out at the end or before a gap.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

HOURS_PER_YEAR = 24 * 365  # crypto trades every day
BAR = pd.Timedelta(hours=1)


def _simulate(
    predictions: pd.DataFrame,
    position: np.ndarray,
    fee_bps: float,
    slippage_bps: float,
) -> pd.DataFrame:
    if fee_bps < 0 or slippage_bps < 0:
        raise ValueError("Costs cannot be negative.")
    times = predictions["timestamp"].reset_index(drop=True)
    if times.empty or times.duplicated().any() or not times.is_monotonic_increasing:
        raise ValueError("Predictions need unique times in order.")

    held = pd.Series(position, dtype=float)
    starts = times.diff() != BAR  # the first row, and any row after a gap
    ends = starts.shift(-1, fill_value=True)
    previous = held.shift(1, fill_value=0.0).mask(starts, 0.0)
    turnover = (held - previous).abs() + held.where(ends, 0.0)

    table = pd.DataFrame({"timestamp": times, "position": held.astype(int)})
    table["asset_return"] = predictions["next_return"].to_numpy(dtype=float)
    table["cost"] = turnover * (fee_bps + slippage_bps) / 10_000
    table["gross_return"] = held * table["asset_return"]
    table["net_return"] = table["gross_return"] - table["cost"]
    table["gross_equity"] = (1 + table["gross_return"]).cumprod()
    table["net_equity"] = (1 + table["net_return"]).cumprod()
    return table


def run_backtest(
    predictions: pd.DataFrame,
    *,
    fee_bps: float = 10.0,
    slippage_bps: float = 1.0,
    threshold: float = 0.5,
) -> pd.DataFrame:
    """Hold the asset when probability_up is above the threshold, else cash."""
    position = (predictions["probability_up"] > threshold).to_numpy(dtype=int)
    return _simulate(predictions, position, fee_bps, slippage_bps)


def buy_and_hold(
    predictions: pd.DataFrame,
    *,
    fee_bps: float = 10.0,
    slippage_bps: float = 1.0,
) -> pd.DataFrame:
    """The benchmark over the same bars and costs."""
    position = np.ones(len(predictions), dtype=int)
    return _simulate(predictions, position, fee_bps, slippage_bps)


def _trade_returns(table: pd.DataFrame) -> list[float]:
    """Net return of each holding period, including its entry and exit cost."""
    held = table["position"].to_numpy()
    gap = (table["timestamp"].diff() != BAR).to_numpy()
    trades: list[float] = []
    is_open = False
    for index, net in enumerate(table["net_return"].to_numpy()):
        if held[index]:
            if not is_open or gap[index]:
                trades.append(1.0)
                is_open = True
            trades[-1] *= 1 + net
        elif is_open:
            if not gap[index]:
                trades[-1] *= 1 + net  # the exit cost
            is_open = False
    return [value - 1 for value in trades]


def summarize(table: pd.DataFrame, periods_per_year: int = HOURS_PER_YEAR) -> dict:
    """Headline figures. Sharpe assumes a zero risk-free rate.

    win_rate is None without trades; profit_factor is None without a losing
    trade.
    """
    net = table["net_return"]
    deviation = float(net.std()) if len(net) > 1 else 0.0
    equity = np.concatenate([[1.0], table["net_equity"].to_numpy()])
    drawdown = 1 - equity / np.maximum.accumulate(equity)
    trades = _trade_returns(table)
    losses = -sum(value for value in trades if value < 0)
    gains = sum(value for value in trades if value > 0)
    return {
        "gross_return": float(table["gross_equity"].iloc[-1] - 1),
        "net_return": float(table["net_equity"].iloc[-1] - 1),
        "total_cost": float(table["cost"].sum()),
        "trades": len(trades),
        "exposure": float(table["position"].mean()),
        "win_rate": (
            sum(value > 0 for value in trades) / len(trades) if trades else None
        ),
        "profit_factor": gains / losses if losses else None,
        "volatility": deviation * math.sqrt(periods_per_year),
        "sharpe": (
            float(net.mean()) / deviation * math.sqrt(periods_per_year)
            if deviation
            else 0.0
        ),
        "max_drawdown": float(drawdown.max()),
    }
