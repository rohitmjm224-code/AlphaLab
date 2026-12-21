
import numpy as np
import pandas as pd

from python.analytics.data_validation import validate_price_data


def engineer_features(
    data: pd.DataFrame,
    sma_windows=(5, 10, 20),
    ema_windows=(5, 10, 20),
    momentum_windows=(5, 10, 20),
    volatility_window=20
) -> pd.DataFrame:
    """
    Generate technical features from daily closing prices.

    Required input columns:
        date
        close

    Generated features:
        daily_return
        sma_{window}
        ema_{window}
        momentum_{window}
        volatility_{window}

    Volatility is annualized using 252 trading days.

    Returns:
        A new DataFrame containing original data and features.
    """

    # Validate input market data.
    result = validate_price_data(data)

    # Validate window parameters.
    for name, windows in [
        ("sma_windows", sma_windows),
        ("ema_windows", ema_windows),
        ("momentum_windows", momentum_windows)
    ]:
        if not isinstance(windows, (tuple, list)) or not windows:
            raise ValueError(f"{name} must be a non-empty tuple or list")

        if any(
            not isinstance(window, int)
            or isinstance(window, bool)
            or window <= 0
            for window in windows
        ):
            raise ValueError(f"All values in {name} must be positive integers")

        if len(set(windows)) != len(windows):
            raise ValueError(f"{name} cannot contain duplicate windows")

    if (
        not isinstance(volatility_window, int)
        or isinstance(volatility_window, bool)
        or volatility_window <= 1
    ):
        raise ValueError("volatility_window must be an integer greater than 1")

    close = result["close"]

    # 1. Daily simple returns.
    result["daily_return"] = close.pct_change(fill_method=None)

    # 2. Simple Moving Averages.
    for window in sma_windows:
        result[f"sma_{window}"] = close.rolling(
            window=window,
            min_periods=window
        ).mean()

    # 3. Exponential Moving Averages.
    for window in ema_windows:
        result[f"ema_{window}"] = close.ewm(
            span=window,
            adjust=False,
            min_periods=window
        ).mean()

    # 4. Momentum.
    for window in momentum_windows:
        result[f"momentum_{window}"] = (
            close / close.shift(window)
        ) - 1.0

    # 5. Annualized rolling volatility.
    rolling_std = result["daily_return"].rolling(
        window=volatility_window,
        min_periods=volatility_window
    ).std(ddof=1)

    result[f"volatility_{volatility_window}"] = (
        rolling_std * np.sqrt(252)
    )

    return result
