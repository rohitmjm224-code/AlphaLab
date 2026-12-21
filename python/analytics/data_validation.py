
import numpy as np
import pandas as pd


def validate_price_data(data: pd.DataFrame) -> pd.DataFrame:
    """
    Validate market price data.

    Required columns:
        date: Trading date
        close: Closing price

    Returns:
        A validated copy of the DataFrame.

    Raises:
        TypeError: If input is not a pandas DataFrame.
        ValueError: If the data contains invalid values.
    """

    # 1. Check input type
    if not isinstance(data, pd.DataFrame):
        raise TypeError("Input must be a pandas DataFrame")

    # 2. Reject empty datasets
    if data.empty:
        raise ValueError("Market data cannot be empty")

    # 3. Check required columns
    required_columns = {"date", "close"}
    missing_columns = required_columns - set(data.columns)

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {sorted(missing_columns)}"
        )

    # Work on a copy to avoid modifying the original DataFrame.
    validated = data.copy()

    # 4. Validate dates
    if validated["date"].isna().any():
        raise ValueError("Date column contains missing values")

    try:
        validated["date"] = pd.to_datetime(
            validated["date"],
            errors="raise"
        )
    except (ValueError, TypeError) as error:
        raise ValueError("Date column contains invalid dates") from error

    if validated["date"].isna().any():
        raise ValueError("Date column contains missing or invalid dates")

    # 5. Reject duplicate dates
    if validated["date"].duplicated().any():
        raise ValueError("Duplicate dates found in market data")

    # 6. Check chronological ordering
    if not validated["date"].is_monotonic_increasing:
        raise ValueError(
            "Market data must be sorted in chronological order"
        )

    # 7. Validate closing prices
    try:
        validated["close"] = pd.to_numeric(
            validated["close"],
            errors="raise"
        ).astype(float)
    except (ValueError, TypeError) as error:
        raise ValueError("Closing prices must be numeric") from error

    # 8. Reject NaN and infinite values
    if not np.isfinite(validated["close"]).all():
        raise ValueError(
            "Closing prices must contain only finite values"
        )

    # 9. Reject zero and negative prices
    if (validated["close"] <= 0).any():
        raise ValueError(
            "Closing prices must be greater than zero"
        )

    return validated
