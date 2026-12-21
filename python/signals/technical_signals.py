"""Causal technical trading signals for AlphaLab."""

import pandas as pd

from python.analytics.data_validation import validate_price_data


def generate_signals(
    data: pd.DataFrame,
    fast_window: int = 10,
    slow_window: int = 30,
    momentum_window: int = 20,
) -> pd.DataFrame:
    """
    Generate moving-average and momentum signals.

    Signals are calculated using information available at the current close.
    Positions are shifted by one row so they apply from the next trading day.

    Position convention:
        1 = long
        0 = cash
    """

    for name, value in {
        "fast_window": fast_window,
        "slow_window": slow_window,
        "momentum_window": momentum_window,
    }.items():
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer.")

    if fast_window >= slow_window:
        raise ValueError("fast_window must be smaller than slow_window.")

    validated = validate_price_data(data)

    result = validated.copy()

    result["fast_ma"] = result["close"].rolling(
        window=fast_window,
        min_periods=fast_window,
    ).mean()

    result["slow_ma"] = result["close"].rolling(
        window=slow_window,
        min_periods=slow_window,
    ).mean()

    result["momentum"] = (
        result["close"] / result["close"].shift(momentum_window)
    ) - 1.0

    # Signals are determined using the current day's closing information.
    result["ma_signal"] = (
        result["fast_ma"] > result["slow_ma"]
    ).astype(int)

    result["momentum_signal"] = (
        result["momentum"] > 0
    ).astype(int)

    # Positions are delayed by one row to prevent look-ahead bias.
    result["ma_position"] = (
        result["ma_signal"].shift(1).fillna(0).astype(int)
    )

    result["momentum_position"] = (
        result["momentum_signal"].shift(1).fillna(0).astype(int)
    )

    return result