"""Turn supported inputs into a BarDataset."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from data_layer.bars import BarDataset


def load_csv(path: str | Path, *, instrument_id: str, timeframe: str) -> BarDataset:
    """Load a CSV that already uses the dataset's column names."""
    path = Path(path)
    return BarDataset.from_frame(
        pd.read_csv(path),
        instrument_id=instrument_id,
        timeframe=timeframe,
        source=f"csv:{path.name}",
    )


def load_alphalab_bars(path: str | Path, *, instrument_id: str) -> BarDataset:
    """Load the one-minute bars written by scripts/build_bars.py."""
    path = Path(path)
    data = pd.read_csv(path)
    data["timestamp"] = pd.to_datetime(
        data["minute_utc_epoch_s"], unit="s", utc=True
    )
    return BarDataset.from_frame(
        data,
        instrument_id=instrument_id,
        timeframe="1m",
        source=f"alphalab:{path.name}",
    )


def from_daily_history(data: pd.DataFrame, *, instrument_id: str) -> BarDataset:
    """Adapt AlphaLab 1.0 daily data, whose naive dates are UTC.

    This suits round-the-clock markets. Exchange-session dates that are not
    at UTC midnight are rejected.
    """
    data = data.rename(columns={"date": "timestamp"})
    data["timestamp"] = pd.to_datetime(data["timestamp"], utc=True)
    return BarDataset.from_frame(
        data, instrument_id=instrument_id, timeframe="1d", source="alphalab-1.0"
    )
