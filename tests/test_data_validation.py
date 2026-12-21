
import pandas as pd
import pytest

from python.analytics.data_validation import validate_price_data


def create_valid_data():
    return pd.DataFrame({
        "date": [
            "2026-12-14",
            "2026-12-15",
            "2026-12-16"
        ],
        "close": [90000, 91000, 92000]
    })


def test_valid_market_data():
    data = create_valid_data()

    result = validate_price_data(data)

    assert isinstance(result, pd.DataFrame)
    assert len(result) == 3
    assert result["close"].min() > 0
    assert result["date"].is_monotonic_increasing


def test_original_data_is_not_modified():
    data = create_valid_data()
    original = data.copy()

    validate_price_data(data)

    pd.testing.assert_frame_equal(data, original)


def test_missing_required_column():
    data = pd.DataFrame({
        "date": ["2026-12-14"]
    })

    with pytest.raises(ValueError, match="Missing required columns"):
        validate_price_data(data)


def test_missing_date():
    data = pd.DataFrame({
        "date": ["2026-12-14", None],
        "close": [90000, 91000]
    })

    with pytest.raises(ValueError, match="missing values"):
        validate_price_data(data)


def test_duplicate_dates():
    data = pd.DataFrame({
        "date": ["2026-12-14", "2026-12-14"],
        "close": [90000, 91000]
    })

    with pytest.raises(ValueError, match="Duplicate dates"):
        validate_price_data(data)


def test_unsorted_dates():
    data = pd.DataFrame({
        "date": ["2026-12-15", "2026-12-14"],
        "close": [91000, 90000]
    })

    with pytest.raises(ValueError, match="chronological order"):
        validate_price_data(data)


def test_zero_price():
    data = pd.DataFrame({
        "date": ["2026-12-14"],
        "close": [0]
    })

    with pytest.raises(ValueError, match="greater than zero"):
        validate_price_data(data)


def test_negative_price():
    data = pd.DataFrame({
        "date": ["2026-12-14"],
        "close": [-90000]
    })

    with pytest.raises(ValueError, match="greater than zero"):
        validate_price_data(data)


def test_missing_closing_price():
    data = pd.DataFrame({
        "date": ["2026-12-14"],
        "close": [float("nan")]
    })

    with pytest.raises(ValueError, match="finite values"):
        validate_price_data(data)


def test_infinite_closing_price():
    data = pd.DataFrame({
        "date": ["2026-12-14"],
        "close": [float("inf")]
    })

    with pytest.raises(ValueError, match="finite values"):
        validate_price_data(data)


def test_non_numeric_closing_price():
    data = pd.DataFrame({
        "date": ["2026-12-14"],
        "close": ["invalid"]
    })

    with pytest.raises(ValueError, match="must be numeric"):
        validate_price_data(data)


def test_empty_dataframe():
    data = pd.DataFrame(columns=["date", "close"])

    with pytest.raises(ValueError, match="cannot be empty"):
        validate_price_data(data)


def test_wrong_input_type():
    with pytest.raises(TypeError, match="pandas DataFrame"):
        validate_price_data([90000, 91000])
