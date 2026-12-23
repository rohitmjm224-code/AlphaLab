"""Compare a Binance public daily trade file with stored trades (read-only).

Usage: python scripts/verify_public_trades.py BTCUSDT-trades-YYYY-MM-DD.zip

Spot file columns: id, price, qty, quoteQty, time, isBuyerMaker, isBestMatch.
There is no header, and times from 2025 onwards are in microseconds.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def load_stored(database_path: Path, instrument_id: str, day: str) -> dict:
    connection = sqlite3.connect(f"{database_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT trade_id, price, quantity, exchange_timestamp, buyer_is_maker"
            " FROM trades WHERE instrument_id = ? AND exchange_timestamp >= ?"
            " AND exchange_timestamp < date(?, '+1 day')",
            (instrument_id, day, day),
        ).fetchall()
    finally:
        connection.close()

    stored = {}
    for trade_id, price, quantity, timestamp, maker in rows:
        microseconds = (datetime.fromisoformat(timestamp) - EPOCH) // timedelta(
            microseconds=1
        )
        stored[int(trade_id)] = (
            Decimal(price),
            Decimal(quantity),
            round(microseconds / 1000),
            bool(maker),
        )
    return stored


def compare(zip_path: Path, stored: dict) -> dict:
    result = {"file_rows": 0, "matched": 0, "mismatched": 0, "examples": []}
    seen = set()

    with zipfile.ZipFile(zip_path) as archive:
        with archive.open(archive.namelist()[0]) as raw:
            for row in csv.reader(io.TextIOWrapper(raw, encoding="utf-8")):
                result["file_rows"] += 1
                trade_id = int(row[0])
                if trade_id not in stored:
                    continue
                seen.add(trade_id)
                public = (
                    Decimal(row[1]),
                    Decimal(row[2]),
                    int(row[4]) // 1000,  # microseconds to milliseconds
                    row[5].lower() == "true",
                )
                if public == stored[trade_id]:
                    result["matched"] += 1
                else:
                    result["mismatched"] += 1
                    if len(result["examples"]) < 3:
                        result["examples"].append((trade_id, stored[trade_id], public))

    result["stored_not_in_file"] = len(stored.keys() - seen)
    return result


def main() -> None:
    zip_path = Path(sys.argv[1])
    found = re.match(r"([A-Z0-9]+)-trades-(\d{4}-\d{2}-\d{2})", zip_path.name)
    if not found:
        raise SystemExit("Expected a file named SYMBOL-trades-YYYY-MM-DD.zip")
    symbol, day = found.groups()
    stored = load_stored(
        PROJECT_ROOT / "data" / "market_data.db", f"BINANCE:{symbol}", day
    )
    result = compare(zip_path, stored)
    print(f"Stored trades on {day}: {len(stored):,}")
    for key in ("file_rows", "matched", "mismatched", "stored_not_in_file"):
        print(f"{key}: {result[key]:,}")
    for example in result["examples"]:
        print("mismatch (id, stored, public):", example)


if __name__ == "__main__":
    main()
