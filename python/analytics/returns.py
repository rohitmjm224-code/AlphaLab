
import numpy as np
import pandas as pd


def calculate_returns(prices: pd.Series) -> pd.DataFrame:
    """
    Calculate simple and logarithmic returns from closing prices.

    Parameters:
        prices: pandas Series containing positive closing prices.

    Returns:
        DataFrame containing simple_return and log_return.
    """

    if not isinstance(prices, pd.Series):
        raise TypeError("prices must be a pandas Series")

    if prices.empty:
        raise ValueError("prices cannot be empty")

    prices = pd.to_numeric(prices, errors="raise").astype(float)

    if not np.isfinite(prices).all():
        raise ValueError("prices must contain only finite values")

    if (prices <= 0).any():
        raise ValueError("prices must be greater than zero")

    results = pd.DataFrame(index=prices.index)

    # Simple return: (Today's price / Yesterday's price) - 1
    results["simple_return"] = prices.pct_change(fill_method=None)

    # Log return: ln(Today's price / Yesterday's price)
    results["log_return"] = np.log(prices / prices.shift(1))

    return results
