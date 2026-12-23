"""Read-only data-quality analysis of the SQLite trade table."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

# A trade received this long after it executed was not delivered promptly.
# The table does not record the source, so this cannot prove it was backfilled.
DELAYED_ARRIVAL_SECONDS = 60


@dataclass
class InstrumentQuality:
    """Quality measurements for one instrument on one venue."""

    instrument_id: str
    venue: str
    rows: int = 0
    first_id: int | None = None
    last_id: int | None = None
    unique_ids: int = 0
    non_numeric_ids: int = 0
    repeated_numeric_ids: int = 0
    gaps: list[tuple[int, int]] = field(default_factory=list)
    invalid_prices: int = 0
    invalid_quantities: int = 0
    invalid_timestamps: int = 0
    timestamp_regressions: int = 0
    received_before_exchange: int = 0
    delayed_arrivals: int = 0
    sources: dict[str, int] = field(default_factory=dict)

    @property
    def missing_ids(self) -> int:
        return sum(end - start + 1 for start, end in self.gaps)

    @property
    def completeness(self) -> float | None:
        """Share of IDs present between the first and last stored ID."""
        if self.first_id is None or self.last_id is None:
            return None
        return self.unique_ids / (self.last_id - self.first_id + 1)


def _is_positive_number(text: str) -> bool:
    try:
        value = Decimal(text)
    except (InvalidOperation, TypeError, ValueError):
        return False
    return value.is_finite() and value > 0


def _parse_timestamp(text: str) -> datetime | None:
    try:
        value = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    return value if value.utcoffset() is not None else None


def analyze_trades(database_path: str | Path) -> list[InstrumentQuality]:
    """Analyze every instrument without modifying the database.

    IDs are assumed to be sequential per instrument, as for Binance Spot.
    Trades missing before the first or after the last stored ID are invisible.
    """

    path = Path(database_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")

    connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    reports: dict[tuple[str, str], InstrumentQuality] = {}
    previous_time: dict[tuple[str, str], datetime] = {}

    try:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(trades)")
        }
        # This connection is read-only, so an old table is not migrated here.
        source_column = "source" if "source" in columns else "'unknown'"
        cursor = connection.execute(
            f"""
            SELECT instrument_id, venue, trade_id, price, quantity,
                   exchange_timestamp, received_timestamp, {source_column}
            FROM trades
            ORDER BY instrument_id, venue, CAST(trade_id AS INTEGER)
            """
        )
        for instrument, venue, trade_id, price, quantity, sent, received, source in cursor:
            key = (instrument, venue)
            report = reports.setdefault(key, InstrumentQuality(instrument, venue))
            report.rows += 1
            report.sources[source] = report.sources.get(source, 0) + 1
            report.invalid_prices += not _is_positive_number(price)
            report.invalid_quantities += not _is_positive_number(quantity)

            exchange_time = _parse_timestamp(sent)
            received_time = _parse_timestamp(received)
            if exchange_time is None or received_time is None:
                report.invalid_timestamps += 1
            else:
                delay = (received_time - exchange_time).total_seconds()
                report.received_before_exchange += delay < 0
                report.delayed_arrivals += delay > DELAYED_ARRIVAL_SECONDS

            if not (trade_id.isascii() and trade_id.isdigit()):
                report.non_numeric_ids += 1
                continue

            number = int(trade_id)
            if number == report.last_id:
                report.repeated_numeric_ids += 1
                continue

            if report.first_id is None:
                report.first_id = number
            elif number > report.last_id + 1:
                report.gaps.append((report.last_id + 1, number - 1))
            report.last_id = number
            report.unique_ids += 1

            if exchange_time is not None:
                if key in previous_time and exchange_time < previous_time[key]:
                    report.timestamp_regressions += 1
                previous_time[key] = exchange_time
    finally:
        connection.close()

    return list(reports.values())
