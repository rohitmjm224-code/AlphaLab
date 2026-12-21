
import numpy as np
import pandas as pd


def calculate_returns(prices: pd.Series) -> pd.DataFrame:
    """
    Calculate simple and logarithmic returns.

    Parameters:
        prices: Series containing closing prices.

    Returns:
        DataFrame containing simple and log returns.
    """

    results = pd.DataFrame(index=prices.index)

    # TODO 1: Calculate simple returns

    # TODO 2: Calculate logarithmic returns

    return results
