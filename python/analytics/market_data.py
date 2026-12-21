
import numpy as np
import pandas as pd
import yfinance as yf

from python.analytics.data_validation import validate_price_data


def _normalize_history_columns(history: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize Yahoo Finance column names.

    Handles:
    - Capitalized columns: Open, High, Low, Close, Volume
    - Lowercase columns
    - MultiIndex columns returned by some yfinance versions.
    """

    history = history.copy()

    if isinstance(history.columns, pd.MultiIndex):
        normalized_columns = []

        for column in history.columns:
            parts = [str(part).strip().lower() for part in column]

            recognized = next(
                (
                    part
                    for part in parts
                    if part in {
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "date",
                        "datetime"
                    }
                ),
                None
            )

            normalized_columns.append(
                recognized if recognized is not None else "_".join(parts)
            )

        history.columns = normalized_columns

    else:
        history.columns = [
            str(column).strip().lower()
            for column in history.columns
        ]

    return history


def download_market_data(
    ticker: str = "BTC-USD",
    period: str = "2y"
) -> pd.DataFrame:
    """
    Download and validate historical daily OHLCV market data.

    Parameters:
        ticker: Yahoo Finance ticker symbol.
        period: Historical download period.

    Returns:
        DataFrame containing:
        date, open, high, low, close, volume.
    """

    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError("Ticker must be a non-empty string")

    if not isinstance(period, str) or not period.strip():
        raise ValueError("Period must be a non-empty string")

    ticker = ticker.strip()
    period = period.strip()

    try:
        history = yf.Ticker(ticker).history(
            period=period,
            interval="1d",
            auto_adjust=True
        )
    except Exception as error:
        raise RuntimeError(
            f"Failed to download market data for {ticker}"
        ) from error

    if not isinstance(history, pd.DataFrame) or history.empty:
        raise ValueError(
            f"No historical market data returned for {ticker}"
        )

    # Preserve the original datetime index before resetting it.
    if isinstance(history.index, pd.DatetimeIndex):
        data = history.copy()

        data.insert(
            0,
            "date",
            history.index
        )

        data = data.reset_index(drop=True)

    else:
        data = history.reset_index()

        # Find the date column even if its name is "index".
        date_column = next(
            (
                column
                for column in data.columns
                if str(column).strip().lower()
                in ("date", "datetime", "index")
            ),
            None
        )

        if date_column is None:
            raise ValueError(
                "Downloaded data does not contain a date column"
            )

        data = data.rename(columns={date_column: "date"})

    # Normalize column names.
    data = _normalize_history_columns(data)

    required_columns = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]

    missing_columns = set(required_columns) - set(data.columns)

    if missing_columns:
        raise ValueError(
            f"Downloaded data is missing columns: "
            f"{sorted(missing_columns)}"
        )

    data = data[required_columns].copy()

    # Normalize timestamps to timezone-naive UTC.
    try:
        data["date"] = (
            pd.to_datetime(data["date"], utc=True, errors="raise")
            .dt.tz_convert(None)
        )
    except (ValueError, TypeError) as error:
        raise ValueError(
            "Downloaded data contains invalid dates"
        ) from error

    # Convert all market values to numeric.
    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "volume"
    ]

    for column in numeric_columns:
        try:
            data[column] = pd.to_numeric(
                data[column],
                errors="raise"
            ).astype(float)
        except (ValueError, TypeError) as error:
            raise ValueError(
                f"{column} values must be numeric"
            ) from error

    # Validate dates and closing prices.
    data = validate_price_data(data)

    # Validate all remaining OHLCV values.
    for column in ["open", "high", "low", "volume"]:
        if not np.isfinite(data[column]).all():
            raise ValueError(
                f"{column} contains non-finite values"
            )

    for column in ["open", "high", "low"]:
        if (data[column] <= 0).any():
            raise ValueError(
                f"{column} prices must be greater than zero"
            )

    if (data["volume"] < 0).any():
        raise ValueError("Volume cannot be negative")

    # Validate OHLC price relationships.
    highest_required = data[
        ["open", "close", "low"]
    ].max(axis=1)

    lowest_required = data[
        ["open", "close", "high"]
    ].min(axis=1)

    if (data["high"] < highest_required).any():
        raise ValueError(
            "High price is inconsistent with OHLC data"
        )

    if (data["low"] > lowest_required).any():
        raise ValueError(
            "Low price is inconsistent with OHLC data"
        )

    return data.reset_index(drop=True)
