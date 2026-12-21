
"""SQLite-backed persistent storage for market trade events."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Iterable

from core.events.models import TradeEvent


class SQLiteTradeStore:
    """Store and retrieve TradeEvent records using SQLite."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)

        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(
                parents=True,
                exist_ok=True,
            )

        self._connection = sqlite3.connect(
            self.database_path,
            timeout=30.0,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        """Create the trade table and indexes if they do not exist."""

        with self._connection:
            self._connection.execute(
                """
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    instrument_id TEXT NOT NULL,
                    venue TEXT NOT NULL,
                    price TEXT NOT NULL,
                    quantity TEXT NOT NULL,
                    trade_id TEXT NOT NULL,
                    exchange_timestamp TEXT NOT NULL,
                    received_timestamp TEXT NOT NULL,
                    buyer_is_maker INTEGER NOT NULL,
                    UNIQUE (instrument_id, venue, trade_id)
                )
                """
            )
            self._connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_trades_instrument_exchange_time
                ON trades (instrument_id, exchange_timestamp)
                """
            )
            self._connection.execute(
                """
                CREATE INDEX IF NOT EXISTS
                idx_trades_venue_exchange_time
                ON trades (venue, exchange_timestamp)
                """
            )

    @staticmethod
    def _serialize_timestamp(value: datetime) -> str:
        """Normalize an aware timestamp to UTC ISO 8601."""

        if not isinstance(value, datetime):
            raise TypeError("Timestamp must be a datetime")

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Trade timestamps must be timezone-aware")

        return value.astimezone(timezone.utc).isoformat()

    @staticmethod
    def _serialize_event(event: TradeEvent) -> tuple:
        """Convert a TradeEvent into SQLite-compatible values."""

        if not isinstance(event, TradeEvent):
            raise TypeError(
                "All stored events must be TradeEvent instances"
            )

        return (
            event.instrument_id,
            event.venue,
            str(event.price),
            str(event.quantity),
            event.trade_id,
            SQLiteTradeStore._serialize_timestamp(
                event.exchange_timestamp
            ),
            SQLiteTradeStore._serialize_timestamp(
                event.received_timestamp
            ),
            int(event.buyer_is_maker),
        )

    def save(self, event: TradeEvent) -> bool:
        """Save one event. Return False if it is already stored."""

        return self.save_many([event]) == 1

    def save_many(self, events: Iterable[TradeEvent]) -> int:
        """Save multiple events in one transaction.

        Duplicate events are ignored. Returns the number of inserted rows.
        """

        rows = [self._serialize_event(event) for event in events]

        if not rows:
            return 0

        with self._connection:
            cursor = self._connection.executemany(
                """
                INSERT OR IGNORE INTO trades (
                    instrument_id,
                    venue,
                    price,
                    quantity,
                    trade_id,
                    exchange_timestamp,
                    received_timestamp,
                    buyer_is_maker
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )

        return cursor.rowcount

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> TradeEvent:
        """Convert a database row back into a TradeEvent."""

        return TradeEvent(
            instrument_id=row["instrument_id"],
            venue=row["venue"],
            price=Decimal(row["price"]),
            quantity=Decimal(row["quantity"]),
            trade_id=row["trade_id"],
            exchange_timestamp=datetime.fromisoformat(
                row["exchange_timestamp"]
            ),
            received_timestamp=datetime.fromisoformat(
                row["received_timestamp"]
            ),
            buyer_is_maker=bool(row["buyer_is_maker"]),
        )

    def get_trades(
        self,
        instrument_id: str,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        limit: int | None = None,
    ) -> list[TradeEvent]:
        """Retrieve trades for an instrument in exchange-time order."""

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string")

        if limit is not None:
            if (
                isinstance(limit, bool)
                or not isinstance(limit, int)
                or limit <= 0
            ):
                raise ValueError("limit must be a positive integer")

        if start_time is not None and end_time is not None:
            start_utc = start_time
            end_utc = end_time

            if (
                start_utc.tzinfo is None
                or start_utc.utcoffset() is None
                or end_utc.tzinfo is None
                or end_utc.utcoffset() is None
            ):
                raise ValueError("Time filters must be timezone-aware")

            if start_utc > end_utc:
                raise ValueError("start_time cannot be later than end_time")

        parameters: list = [instrument_id.strip().upper()]
        conditions = ["instrument_id = ?"]

        if start_time is not None:
            conditions.append("exchange_timestamp >= ?")
            parameters.append(self._serialize_timestamp(start_time))

        if end_time is not None:
            conditions.append("exchange_timestamp <= ?")
            parameters.append(self._serialize_timestamp(end_time))

        query = (
            "SELECT * FROM trades WHERE "
            + " AND ".join(conditions)
            + " ORDER BY exchange_timestamp ASC, id ASC"
        )

        if limit is not None:
            query += " LIMIT ?"
            parameters.append(limit)

        rows = self._connection.execute(
            query,
            parameters,
        ).fetchall()

        return [self._row_to_event(row) for row in rows]

    def count(self, instrument_id: str | None = None) -> int:
        """Return the total number of stored trades."""

        if instrument_id is None:
            row = self._connection.execute(
                "SELECT COUNT(*) AS total FROM trades"
            ).fetchone()
        else:
            if not isinstance(instrument_id, str) or not instrument_id.strip():
                raise ValueError("instrument_id must be a non-empty string")

            row = self._connection.execute(
                """
                SELECT COUNT(*) AS total
                FROM trades
                WHERE instrument_id = ?
                """,
                (instrument_id.strip().upper(),),
            ).fetchone()

        return int(row["total"])

    def close(self) -> None:
        """Close the database connection."""

        self._connection.close()

    def __enter__(self) -> SQLiteTradeStore:
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
