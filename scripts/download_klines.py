"""Build a year of hourly BTCUSDT bars from Binance public candle files.

Downloads December 2025 to November 2026 and verifies every file. It then
compares Binance's candles for 9 to 22 December 2026 with hourly bars built
from our own one-minute data, if that file exists.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_layer.binance_klines import (
    day_urls,
    download_verified,
    load_klines,
    month_urls,
)
from data_layer.loaders import load_alphalab_bars
from data_layer.resample import resample

SYMBOL = "BTCUSDT"
INSTRUMENT_ID = f"BINANCE:{SYMBOL}"
FIRST_MONTH, LAST_MONTH = "2025-12", "2026-11"
CHECK_FIRST, CHECK_LAST = "2026-12-09", "2026-12-22"
COMPARED = ("open", "high", "low", "close", "volume", "buy_volume", "trades", "vwap")
RELATIVE_TOLERANCE = 1e-8


def download(urls: list[str]) -> list[Path]:
    paths = []
    for url in urls:
        paths.append(download_verified(url, PROJECT_ROOT / "data" / "klines"))
        print(f"verified: {paths[-1].name}")
    return paths


def cross_check(minute_path: Path) -> None:
    official = load_klines(
        download(day_urls(SYMBOL, "1h", CHECK_FIRST, CHECK_LAST)),
        instrument_id=INSTRUMENT_ID,
        timeframe="1h",
    ).frame.set_index("timestamp")
    ours = resample(
        load_alphalab_bars(minute_path, instrument_id=INSTRUMENT_ID), "1h"
    ).dataset.frame.set_index("timestamp")

    shared = official.index.intersection(ours.index)
    print(f"\nCross-check hours: {len(shared)} of {len(official)} official")
    for column in COMPARED:
        difference = (official.loc[shared, column] - ours.loc[shared, column]).abs()
        limit = official.loc[shared, column].abs() * RELATIVE_TOLERANCE
        print(f"  {column:<11} mismatched hours: {int((difference > limit).sum())}")


def main() -> None:
    dataset = load_klines(
        download(month_urls(SYMBOL, "1h", FIRST_MONTH, LAST_MONTH)),
        instrument_id=INSTRUMENT_ID,
        timeframe="1h",
    )
    frame = dataset.frame
    output = PROJECT_ROOT / "data" / "research" / f"{SYMBOL}_1h.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output, index=False)

    print(f"\nBars: {len(frame):,}")
    print(f"Missing bars: {dataset.missing_bars:,}")
    print(f"First: {frame['timestamp'].iloc[0]}")
    print(f"Last:  {frame['timestamp'].iloc[-1]}")
    for first, last in dataset.gaps():
        print(f"  gap: {first} to {last}")
    print(f"Saved: {output}")

    minute_path = PROJECT_ROOT / "data" / "research" / f"{SYMBOL}_1m.csv"
    if minute_path.is_file():
        cross_check(minute_path)


if __name__ == "__main__":
    main()
