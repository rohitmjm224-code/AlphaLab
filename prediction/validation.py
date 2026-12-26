"""Time-ordered splits, with the final months sealed off.

A row's answer is only known one bar after the row becomes available, so
training rows must have their answers known before the test period starts.
"""

from __future__ import annotations

from typing import Iterator

import pandas as pd

HOLDOUT_START = pd.Timestamp("2026-09-01", tz="UTC")
FIRST_TEST_MONTH = pd.Timestamp("2026-03-01", tz="UTC")


def answer_known_at(table: pd.DataFrame) -> pd.Series:
    """When each row's target can first be observed."""
    bar = table["available_at"] - table["timestamp"]
    return table["available_at"] + bar


def walk_forward(
    table: pd.DataFrame,
) -> Iterator[tuple[pd.DataFrame, pd.DataFrame]]:
    """Yield (train, test) per month, March to August 2026.

    Training data expands from the first row. Nothing that depends on the
    holdout is ever returned.
    """
    development = table[answer_known_at(table) <= HOLDOUT_START]
    start = FIRST_TEST_MONTH
    while start < HOLDOUT_START:
        end = start + pd.DateOffset(months=1)
        train = development[answer_known_at(development) <= start]
        test = development[
            (development["timestamp"] >= start)
            & (development["timestamp"] < end)
        ]
        if train.empty or test.empty:
            raise ValueError(f"No training or test rows for {start:%Y-%m}.")
        yield train, test
        start = end
