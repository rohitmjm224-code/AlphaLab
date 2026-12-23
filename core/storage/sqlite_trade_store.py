"""SQLite-backed persistent storage for market trade events."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from threading import RLock
from typing import Iterable

from core.events.models import TradeEvent


TRADE_SOURCES = ("live", "recovery", "unknown")


class SQLiteTradeStore:
    """Store and retrieve TradeEvent records using thread-safe SQLite access."""

    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        self._lock = RLock()
        self._closed = False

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

    def _ensure_open(self) -> None:
        """Reject operations after the connection has been closed."""

        if self._closed:
            raise RuntimeError("SQLite trade store is closed.")

    def _create_schema(self) -> None:
        """Create the trade table and indexes if they do not exist."""

        with self._lock:
            self._ensure_open()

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
                        source TEXT NOT NULL DEFAULT 'unknown',
                        UNIQUE (instrument_id, venue, trade_id)
                    )
                    """
                )
                # Databases created before provenance was recorded. Their rows
                # stay 'unknown' because the source cannot be reconstructed.
                columns = {
                    row["name"]
                    for row in self._connection.execute("PRAGMA table_info(trades)")
                }
                if "source" not in columns:
                    self._connection.execute(
                        "ALTER TABLE trades ADD COLUMN "
                        "source TEXT NOT NULL DEFAULT 'unknown'"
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
                self._connection.execute(
                    """
                    CREATE INDEX IF NOT EXISTS
                    idx_trades_instrument_trade_id
                    ON trades (instrument_id, trade_id)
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

    def save(self, event: TradeEvent, source: str = "unknown") -> bool:
        """Save one event. Return False if it is already stored."""

        return self.save_many([event], source) == 1

    def save_many(
        self, events: Iterable[TradeEvent], source: str = "unknown"
    ) -> int:
        """Save multiple events in one transaction.

        Duplicate events are ignored, so a row keeps the source that first
        stored it. Returns the number of inserted rows.
        """

        if source not in TRADE_SOURCES:
            raise ValueError(f"source must be one of {TRADE_SOURCES}.")

        rows = [(*self._serialize_event(event), source) for event in events]

        if not rows:
            return 0

        with self._lock:
            self._ensure_open()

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
                        buyer_is_maker,
                        source
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    rows,
                )

                inserted_count = cursor.rowcount

            return inserted_count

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

    def get_instrument_ids(self) -> list[str]:
        """Return distinct stored instrument IDs in normalized order."""

        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(
                """
                SELECT DISTINCT instrument_id
                FROM trades
                ORDER BY instrument_id COLLATE NOCASE ASC
                """
            ).fetchall()

        return [str(row["instrument_id"]) for row in rows]

    def get_trades_by_trade_id(
        self,
        instrument_id: str,
        limit: int = 1_000,
        offset: int = 0,
    ) -> list[TradeEvent]:
        """Retrieve a bounded page ordered by numeric trade ID.

        Numeric ordering is required when rebuilding sequence gaps. The
        SQLite row ID provides deterministic ordering when two venues have
        the same numeric trade ID for one instrument.
        """

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string")

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit <= 0
        ):
            raise ValueError("limit must be a positive integer")

        if (
            isinstance(offset, bool)
            or not isinstance(offset, int)
            or offset < 0
        ):
            raise ValueError("offset must be a non-negative integer")

        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(
                """
                SELECT *
                FROM trades
                WHERE UPPER(TRIM(instrument_id)) = ?
                ORDER BY
                    CASE
                        WHEN TRIM(trade_id) <> ''
                             AND TRIM(trade_id) NOT GLOB '*[^0-9]*'
                        THEN CAST(TRIM(trade_id) AS INTEGER)
                        ELSE 0
                    END ASC,
                    id ASC
                LIMIT ? OFFSET ?
                """,
                (instrument_id.strip().upper(), limit, offset),
            ).fetchall()

        return [self._row_to_event(row) for row in rows]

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
            if (
                start_time.tzinfo is None
                or start_time.utcoffset() is None
                or end_time.tzinfo is None
                or end_time.utcoffset() is None
            ):
                raise ValueError("Time filters must be timezone-aware")

            if start_time > end_time:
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

        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(
                query,
                parameters,
            ).fetchall()

        return [self._row_to_event(row) for row in rows]

    def count(self, instrument_id: str | None = None) -> int:
        """Return the total number of stored trades."""

        with self._lock:
            self._ensure_open()

            if instrument_id is None:
                row = self._connection.execute(
                    "SELECT COUNT(*) AS total FROM trades"
                ).fetchone()
            else:
                if (
                    not isinstance(instrument_id, str)
                    or not instrument_id.strip()
                ):
                    raise ValueError(
                        "instrument_id must be a non-empty string"
                    )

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
        """Close the database connection safely and idempotently."""

        with self._lock:
            if self._closed:
                return

            self._connection.close()
            self._closed = True

    def __enter__(self) -> SQLiteTradeStore:
        with self._lock:
            self._ensure_open()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
