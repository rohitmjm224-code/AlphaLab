
import pandas as pd
import pytest

from unittest.mock import patch

from python.analytics.market_data import download_market_data


def create_mock_history():
    dates = pd.date_range(
        "2026-01-01",
        periods=3,
        freq="D",
        tz="UTC"
    )

    return pd.DataFrame(
        {
            "Open": [100, 110, 120],
            "High": [110, 120, 130],
            "Low": [95, 105, 115],
            "Close": [105, 115, 125],
            "Volume": [1000, 1200, 1500],
            "Dividends": [0, 0, 0],
            "Stock Splits": [0, 0, 0]
        },
        index=dates
    )


@patch("python.analytics.market_data.yf.Ticker")
def test_download_market_data(mock_ticker):
    mock_ticker.return_value.history.return_value = (
        create_mock_history()
    )

    result = download_market_data("BTC-USD", "2y")

    assert len(result) == 3

    expected_columns = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]

    assert list(result.columns) == expected_columns
    assert result["close"].tolist() == [105.0, 115.0, 125.0]
    assert result["volume"].tolist() == [1000.0, 1200.0, 1500.0]


@patch("python.analytics.market_data.yf.Ticker")
def test_download_uses_requested_ticker(mock_ticker):
    mock_ticker.return_value.history.return_value = (
        create_mock_history()
    )

    download_market_data("ETH-USD", "1y")

    mock_ticker.assert_called_once_with("ETH-USD")

    mock_ticker.return_value.history.assert_called_once_with(
        period="1y",
        interval="1d",
        auto_adjust=True
    )


@patch("python.analytics.market_data.yf.Ticker")
def test_empty_download_is_rejected(mock_ticker):
    mock_ticker.return_value.history.return_value = pd.DataFrame()

    with pytest.raises(ValueError, match="No historical market data"):
        download_market_data()


@patch("python.analytics.market_data.yf.Ticker")
def test_invalid_ohlc_relationship_is_rejected(mock_ticker):
    history = create_mock_history()

    history.loc[history.index[0], "High"] = 90

    mock_ticker.return_value.history.return_value = history

    with pytest.raises(ValueError, match="High price is inconsistent"):
        download_market_data()


@patch("python.analytics.market_data.yf.Ticker")
def test_negative_volume_is_rejected(mock_ticker):
    history = create_mock_history()

    history.loc[history.index[0], "Volume"] = -100

    mock_ticker.return_value.history.return_value = history

    with pytest.raises(ValueError, match="Volume cannot be negative"):
        download_market_data()


def test_empty_ticker_is_rejected():
    with pytest.raises(ValueError, match="Ticker"):
        download_market_data("")


def test_empty_period_is_rejected():
    with pytest.raises(ValueError, match="Period"):
        download_market_data("BTC-USD", "")


@patch("python.analytics.market_data.yf.Ticker")
def test_lowercase_columns_are_supported(mock_ticker):
    history = create_mock_history()

    history.columns = [
        column.lower()
        for column in history.columns
    ]

    mock_ticker.return_value.history.return_value = history

    result = download_market_data()

    assert "close" in result.columns
    assert result["close"].tolist() == [105.0, 115.0, 125.0]


@patch("python.analytics.market_data.yf.Ticker")
def test_output_dates_are_timezone_naive(mock_ticker):
    mock_ticker.return_value.history.return_value = (
        create_mock_history()
    )

    result = download_market_data()

    assert result["date"].dt.tz is None


@patch("python.analytics.market_data.yf.Ticker")
def test_downloaded_dates_are_chronological(mock_ticker):
    mock_ticker.return_value.history.return_value = (
        create_mock_history()
    )

    result = download_market_data()

    assert result["date"].is_monotonic_increasing


@patch("python.analytics.market_data.yf.Ticker")
def test_duplicate_dates_are_rejected(mock_ticker):
    history = create_mock_history()

    history.index = pd.DatetimeIndex([
        "2026-01-01",
        "2026-01-01",
        "2026-01-03"
    ], tz="UTC")

    mock_ticker.return_value.history.return_value = history

    with pytest.raises(ValueError, match="Duplicate dates"):
        download_market_data()
