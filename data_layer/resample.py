"""Combine bars into a larger timeframe.

A period is kept only when every one of its source bars is present. Periods
with some bars missing are reported, so partial data never looks complete.
Periods with no bars at all show up as gaps in the result.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from data_layer.bars import TIMEFRAMES, BarDataError, BarDataset

SUMMED = ("volume", "buy_volume", "sell_volume", "trades")


@dataclass(frozen=True)
class ResampleResult:
    """The complete bars, and the start times of the periods dropped."""

    dataset: BarDataset
    incomplete: tuple[pd.Timestamp, ...]


def resample(source: BarDataset, timeframe: str) -> ResampleResult:
    """Resample to a larger timeframe, aligned to UTC."""
    if timeframe not in TIMEFRAMES:
        raise BarDataError(f"timeframe must be one of {sorted(TIMEFRAMES)}.")
    step = TIMEFRAMES[timeframe]
    if step <= source.timeframe or step % source.timeframe != pd.Timedelta(0):
        raise BarDataError("The target must be a larger multiple of the source.")

    bars = source.frame
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    period = bars["timestamp"] - (bars["timestamp"] - epoch) % step

    rules = {"open": "first", "high": "max", "low": "min", "close": "last"}
    rules.update({c: "sum" for c in SUMMED if c in bars.columns})
    if "vwap" in bars.columns:
        bars["notional"] = bars["vwap"] * bars["volume"]
        rules["notional"] = "sum"

    groups = bars.groupby(period)
    combined = groups.agg(rules)
    counts = groups.size()
    complete = counts == step // source.timeframe
    combined = combined[complete]
    if combined.empty:
        raise BarDataError("No period has all of its source bars.")

    if "vwap" in bars.columns:
        traded = combined["volume"] > 0
        combined["vwap"] = combined["close"]
        combined.loc[traded, "vwap"] = (
            combined.loc[traded, "notional"] / combined.loc[traded, "volume"]
        )

    combined = combined.rename_axis("timestamp").reset_index()
    dataset = BarDataset.from_frame(
        combined,
        instrument_id=source.instrument_id,
        timeframe=timeframe,
        source=f"{source.source}|resampled:{timeframe}",
    )
    return ResampleResult(dataset, tuple(counts[~complete].index))
