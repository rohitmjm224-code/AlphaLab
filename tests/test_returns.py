
import pandas as pd
import pytest

from python.analytics.returns import calculate_returns


def test_simple_returns():

    prices = pd.Series([100, 110, 105])

    results = calculate_returns(prices)

    assert pd.isna(results["simple_return"].iloc[0])

    assert results["simple_return"].iloc[1] == pytest.approx(0.10)

    assert results["simple_return"].iloc[2] == pytest.approx(-0.04545454545)


def test_log_returns():

    prices = pd.Series([100, 110])

    results = calculate_returns(prices)

    assert results["log_return"].iloc[1] == pytest.approx(
        0.0953101798
    )
