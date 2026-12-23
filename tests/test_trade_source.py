"""Tests for trade provenance and the schema migration."""

import asyncio
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.quality.trade_report import analyze_trades
from core.storage.sqlite_trade_store import SQLiteTradeStore
from market_data.recovery.binance_historical import BinanceTradeRecovery

INSTRUMENT = "BINANCE:BTCUSDT"


def make_event(trade_id):
    now = datetime.now(timezone.utc)
    return TradeEvent(
        instrument_id=INSTRUMENT,
        venue="BINANCE",
        price=Decimal("1"),
        quantity=Decimal("1"),
        trade_id=str(trade_id),
        exchange_timestamp=now,
        received_timestamp=now,
        buyer_is_maker=True,
    )


def make_old_database(path):
    connection = sqlite3.connect(path)
    with connection:
        connection.execute(
            "CREATE TABLE trades (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " instrument_id TEXT NOT NULL, venue TEXT NOT NULL,"
            " price TEXT NOT NULL, quantity TEXT NOT NULL,"
            " trade_id TEXT NOT NULL, exchange_timestamp TEXT NOT NULL,"
            " received_timestamp TEXT NOT NULL, buyer_is_maker INTEGER NOT NULL,"
            " UNIQUE (instrument_id, venue, trade_id))"
        )
        connection.execute(
            "INSERT INTO trades VALUES (1, ?, 'BINANCE', '1', '1', '1',"
            " '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', 1)",
            (INSTRUMENT,),
        )
    connection.close()


def sources(path):
    connection = sqlite3.connect(path)
    rows = connection.execute(
        "SELECT trade_id, source FROM trades ORDER BY CAST(trade_id AS INTEGER)"
    ).fetchall()
    connection.close()
    return rows


def test_old_database_migrates_without_losing_rows_and_is_repeatable(tmp_path):
    path = tmp_path / "old.db"
    make_old_database(path)

    # The read-only report works before migration and does not migrate.
    assert analyze_trades(path)[0].sources == {"unknown": 1}

    SQLiteTradeStore(path).close()
    SQLiteTradeStore(path).close()

    assert sources(path) == [("1", "unknown")]


def test_first_source_wins(tmp_path):
    path = tmp_path / "trades.db"
    with SQLiteTradeStore(path) as store:
        assert store.save(make_event(1), source="live")
        assert not store.save(make_event(1), source="recovery")

    assert sources(path) == [("1", "live")]


def test_invalid_source_is_rejected(tmp_path):
    with SQLiteTradeStore(tmp_path / "trades.db") as store:
        try:
            store.save(make_event(1), source="guess")
        except ValueError:
            pass
        else:
            raise AssertionError("Expected ValueError")
        assert store.count() == 0


def test_live_and_recovered_trades_are_labelled(tmp_path):
    class Client:
        async def fetch_trades(self, symbol, from_id, limit):
            return [
                {"id": i, "time": 0, "price": "1", "qty": "1", "isBuyerMaker": True}
                for i in range(from_id, from_id + limit)
            ]

    path = tmp_path / "trades.db"

    async def scenario():
        pipeline = MarketDataPipeline(database_path=path, storage_source="live")
        await pipeline.start()
        try:
            await pipeline.publish(make_event(1))
            await pipeline.publish(make_event(3))
            await pipeline.wait_until_idle()
            recovery = BinanceTradeRecovery(
                Client(), pipeline.trade_store, pipeline.sequence_tracker, "BTCUSDT"
            )
            await recovery.recover_missing(INSTRUMENT)
        finally:
            await pipeline.close()

    asyncio.run(scenario())

    assert sources(path) == [("1", "live"), ("2", "recovery"), ("3", "live")]
