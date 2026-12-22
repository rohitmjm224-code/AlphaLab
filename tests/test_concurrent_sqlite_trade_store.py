
"""Concurrency tests for SQLite trade storage."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier

from core.events.models import TradeEvent
from core.storage.sqlite_trade_store import SQLiteTradeStore


def make_event(trade_id: str = "100") -> TradeEvent:
    """Create a deterministic trade event for testing."""

    timestamp = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    return TradeEvent(
        instrument_id="BINANCE:BTCUSDT",
        venue="BINANCE",
        price=Decimal("90000.50"),
        quantity=Decimal("0.01"),
        trade_id=trade_id,
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=False,
    )


def test_concurrent_duplicate_saves_insert_only_one_row(tmp_path):
    """Concurrent attempts to save one trade must not create duplicates."""

    store = SQLiteTradeStore(tmp_path / "concurrent_trades.db")
    event = make_event()
    worker_count = 16
    barrier = Barrier(worker_count)

    def save_event() -> bool:
        barrier.wait()
        return store.save(event)

    try:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            results = list(
                executor.map(
                    lambda _: save_event(),
                    range(worker_count),
                )
            )

        assert sum(results) == 1
        assert store.count("BINANCE:BTCUSDT") == 1
        assert len(store.get_trades("BINANCE:BTCUSDT")) == 1

    finally:
        store.close()


def test_concurrent_reads_and_writes_are_safe(tmp_path):
    """Concurrent database reads and writes must complete safely."""

    store = SQLiteTradeStore(tmp_path / "concurrent_reads_writes.db")

    events = [make_event(str(trade_id)) for trade_id in range(100, 120)]
    worker_count = 20
    barrier = Barrier(worker_count)

    def save_and_read(event: TradeEvent) -> int:
        barrier.wait()
        store.save(event)
        return store.count("BINANCE:BTCUSDT")

    try:
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            counts = list(executor.map(save_and_read, events))

        assert store.count("BINANCE:BTCUSDT") == 20
        assert all(1 <= count <= 20 for count in counts)

    finally:
        store.close()


def test_store_close_is_idempotent(tmp_path):
    """Calling close more than once must not raise an exception."""

    store = SQLiteTradeStore(tmp_path / "close_test.db")

    store.close()
    store.close()

    try:
        store.count()
    except RuntimeError as exc:
        assert "closed" in str(exc).lower()
    else:
        raise AssertionError("A closed store should reject database operations.")
