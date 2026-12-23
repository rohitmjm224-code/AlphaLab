"""Aggregate Binance public spot trade files into one-minute bars.

Trades are streamed, so memory grows with the number of bars, not trades.
Prices and volumes use floats: these are research features, not accounting.
"""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from pathlib import Path

MICROSECONDS_PER_MINUTE = 60_000_000

COLUMNS = (
    "minute_utc_epoch_s", "open", "high", "low", "close", "volume",
    "buy_volume", "sell_volume", "trades", "vwap", "imbalance",
)


def verify_checksum(zip_path: Path) -> None:
    """Check a file against the .CHECKSUM downloaded beside it."""
    expected = Path(f"{zip_path}.CHECKSUM").read_text().split()[0].lower()
    digest = hashlib.sha256()
    with open(zip_path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"Checksum mismatch: {zip_path.name}")


def build_bars(zip_paths: list[Path]) -> tuple[list[list], dict]:
    """Build bars from daily files given in date order.

    Buyer-initiated volume is where the buyer was not the maker.
    Imbalance is (buy - sell) / (buy + sell), between -1 and 1.
    """
    bars: dict[int, list] = {}
    stats = {"trades": 0, "id_gaps": 0, "missing_ids": 0}
    previous_id = None

    for zip_path in zip_paths:
        with zipfile.ZipFile(zip_path) as archive:
            with archive.open(archive.namelist()[0]) as raw:
                for row in csv.reader(io.TextIOWrapper(raw, encoding="utf-8")):
                    trade_id = int(row[0])
                    if previous_id is not None and trade_id != previous_id + 1:
                        if trade_id <= previous_id:
                            raise ValueError("Trade IDs are repeated or out of order.")
                        stats["id_gaps"] += 1
                        stats["missing_ids"] += trade_id - previous_id - 1
                    previous_id = trade_id
                    stats["trades"] += 1

                    price, quantity = float(row[1]), float(row[2])
                    minute = int(row[4]) // MICROSECONDS_PER_MINUTE
                    bar = bars.get(minute)
                    if bar is None:
                        # open, high, low, close, volume, buy, trades, notional
                        bar = bars[minute] = [price, price, price, price, 0.0, 0.0, 0, 0.0]
                    bar[1] = max(bar[1], price)
                    bar[2] = min(bar[2], price)
                    bar[3] = price
                    bar[4] += quantity
                    if row[5].lower() == "false":
                        bar[5] += quantity
                    bar[6] += 1
                    bar[7] += price * quantity

    result = []
    for minute in sorted(bars):
        open_, high, low, close, volume, buy, count, notional = bars[minute]
        sell = volume - buy
        result.append([
            minute * 60, open_, high, low, close, volume, buy, sell, count,
            notional / volume, (buy - sell) / volume,
        ])

    stats["bars"] = len(result)
    stats["empty_minutes"] = (
        (result[-1][0] - result[0][0]) // 60 + 1 - len(result) if result else 0
    )
    return result, stats
