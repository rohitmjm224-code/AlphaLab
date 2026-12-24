"""The common OHLCV bar dataset.

``timestamp`` is the UTC opening time of a bar. A bar's values are only known
at ``timestamp + timeframe``, so nothing may use them before then. Gaps are
kept and reported, never filled.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

TIMEFRAMES = {
    "1m": pd.Timedelta(minutes=1),
    "5m": pd.Timedelta(minutes=5),
    "15m": pd.Timedelta(minutes=15),
    "1h": pd.Timedelta(hours=1),
    "4h": pd.Timedelta(hours=4),
    "1d": pd.Timedelta(days=1),
}
REQUIRED = ("timestamp", "open", "high", "low", "close", "volume")
OPTIONAL = ("buy_volume", "sell_volume", "trades", "vwap")
PRICES = ("open", "high", "low", "close")


class BarDataError(ValueError):
    """The data does not satisfy the bar dataset rules."""


def _utc_timestamps(values: pd.Series) -> pd.Series:
    try:
        parsed = pd.to_datetime(values, errors="raise")
    except (ValueError, TypeError) as error:
        raise BarDataError(f"Invalid timestamps: {error}") from error
    if not isinstance(parsed.dtype, pd.DatetimeTZDtype):
        raise BarDataError("Timestamps need a time zone, for example a Z suffix.")
    if parsed.isna().any():
        raise BarDataError("Timestamps contain missing values.")
    return parsed.dt.tz_convert("UTC")


@dataclass(frozen=True)
class BarDataset:
    """Validated bars for one instrument. Build it with ``from_frame``."""

    instrument_id: str
    timeframe: pd.Timedelta
    source: str
    _bars: pd.DataFrame

    @classmethod
    def from_frame(
        cls,
        data: pd.DataFrame,
        *,
        instrument_id: str,
        timeframe: str,
        source: str,
    ) -> "BarDataset":
        """Validate a frame. Columns outside the format are dropped."""

        if timeframe not in TIMEFRAMES:
            raise BarDataError(f"timeframe must be one of {sorted(TIMEFRAMES)}.")
        if not instrument_id.strip():
            raise BarDataError("instrument_id cannot be empty.")
        missing = [column for column in REQUIRED if column not in data.columns]
        if missing:
            raise BarDataError(f"Missing columns: {missing}")
        if data.empty:
            raise BarDataError("There are no bars.")

        columns = list(REQUIRED) + [c for c in OPTIONAL if c in data.columns]
        bars = data[columns].reset_index(drop=True).copy()
        bars["timestamp"] = _utc_timestamps(bars["timestamp"])

        step = TIMEFRAMES[timeframe]
        times = bars["timestamp"]
        if times.duplicated().any() or not times.is_monotonic_increasing:
            raise BarDataError("Timestamps must be unique and in time order.")
        epoch = pd.Timestamp("1970-01-01", tz="UTC")
        if ((times - epoch) % step != pd.Timedelta(0)).any():
            raise BarDataError(f"Timestamps must fall on {timeframe} boundaries.")

        for column in columns[1:]:
            try:
                values = pd.to_numeric(bars[column], errors="raise").astype(float)
            except (ValueError, TypeError) as error:
                raise BarDataError(f"{column} must be numeric.") from error
            if not np.isfinite(values).all() or (values < 0).any():
                raise BarDataError(f"{column} must be finite and not negative.")
            bars[column] = values

        if (bars[list(PRICES)] <= 0).any().any():
            raise BarDataError("Prices must be greater than zero.")
        if (bars["high"] < bars[["open", "close", "low"]].max(axis=1)).any():
            raise BarDataError("A high is below another price in its bar.")
        if (bars["low"] > bars[["open", "close", "high"]].min(axis=1)).any():
            raise BarDataError("A low is above another price in its bar.")

        return cls(instrument_id.strip(), step, source, bars)

    @property
    def frame(self) -> pd.DataFrame:
        """A copy of the bars, so callers cannot alter the validated data."""
        return self._bars.copy()

    @property
    def close_times(self) -> pd.Series:
        """When each bar is complete and may first be used."""
        return self._bars["timestamp"] + self.timeframe

    def gaps(self) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
        """First and last missing bar time of each gap."""
        times = self._bars["timestamp"]
        return [
            (before + self.timeframe, after - self.timeframe)
            for before, after in zip(times, times.iloc[1:])
            if after - before > self.timeframe
        ]

    @property
    def missing_bars(self) -> int:
        return sum(
            int((last - first) / self.timeframe) + 1 for first, last in self.gaps()
        )
