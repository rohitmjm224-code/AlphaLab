"""Download, verify and load Binance Spot public candle (kline) files.

Columns: open time, open, high, low, close, volume, close time, quote volume,
trades, taker buy base volume, taker buy quote volume, ignored. There is no
header. Spot times are in microseconds from 2025 onwards.
"""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from pathlib import Path
from typing import Callable
from urllib.request import urlopen

import pandas as pd

from data_layer.bars import BarDataset

BASE_URL = "https://data.binance.vision/data/spot"


class ChecksumError(RuntimeError):
    """A downloaded file does not match its published checksum."""


def _urls(period: str, symbol: str, interval: str, names) -> list[str]:
    if len(names) == 0:
        raise ValueError("The end of the range is before its start.")
    return [
        f"{BASE_URL}/{period}/klines/{symbol}/{interval}/"
        f"{symbol}-{interval}-{name}.zip"
        for name in names
    ]


def month_urls(symbol: str, interval: str, first: str, last: str) -> list[str]:
    """URLs for the months YYYY-MM from first to last, inclusive."""
    months = pd.period_range(first, last, freq="M")
    return _urls("monthly", symbol, interval, [str(m) for m in months])


def day_urls(symbol: str, interval: str, first: str, last: str) -> list[str]:
    """URLs for the days YYYY-MM-DD from first to last, inclusive."""
    days = pd.date_range(first, last, freq="D")
    return _urls("daily", symbol, interval, [d.date().isoformat() for d in days])


def _fetch(url: str) -> bytes:
    with urlopen(url, timeout=60) as response:
        return response.read()


def download_verified(
    url: str,
    directory: str | Path,
    fetch: Callable[[str], bytes] = _fetch,
) -> Path:
    """Save a file only if it matches its CHECKSUM. Keep a good existing one."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / url.rsplit("/", 1)[-1]
    expected = fetch(f"{url}.CHECKSUM").decode().split()[0].lower()

    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        return path

    payload = fetch(url)
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ChecksumError(f"Checksum mismatch for {url}")
    partial = path.with_name(path.name + ".part")
    partial.write_bytes(payload)
    partial.replace(path)
    return path


def load_klines(
    paths: list[Path], *, instrument_id: str, timeframe: str
) -> BarDataset:
    """Combine candle files, in file name order, into one dataset."""
    rows = []
    for path in sorted(paths, key=lambda item: Path(item).name):
        with zipfile.ZipFile(path) as archive:
            with archive.open(archive.namelist()[0]) as raw:
                rows.extend(csv.reader(io.TextIOWrapper(raw, encoding="utf-8")))

    records = []
    for row in rows:
        opened = int(row[0])
        microseconds = opened if opened >= 10**14 else opened * 1000
        volume, taker_buy = float(row[5]), float(row[9])
        records.append({
            "timestamp": microseconds,
            "open": row[1],
            "high": row[2],
            "low": row[3],
            "close": row[4],
            "volume": volume,
            "buy_volume": taker_buy,
            "sell_volume": volume - taker_buy,
            "trades": row[8],
            "vwap": float(row[7]) / volume if volume else float(row[4]),
        })

    data = pd.DataFrame(records)
    if not data.empty:
        data["timestamp"] = pd.to_datetime(data["timestamp"], unit="us", utc=True)
    return BarDataset.from_frame(
        data,
        instrument_id=instrument_id,
        timeframe=timeframe,
        source=f"binance-klines:{len(paths)} files",
    )
