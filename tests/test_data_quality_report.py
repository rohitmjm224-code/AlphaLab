"""Tests for the read-only trade data-quality report."""

import sqlite3

from core.quality.trade_report import analyze_trades
from core.storage.sqlite_trade_store import SQLiteTradeStore


def row(trade_id, price="100", quantity="1", second=0, received_second=None):
    received = second if received_second is None else received_second
    return (
        "BINANCE:BTCUSDT",
        "BINANCE",
        price,
        quantity,
        str(trade_id),
        f"2026-01-01T00:{second // 60:02d}:{second % 60:02d}+00:00",
        f"2026-01-01T00:{received // 60:02d}:{received % 60:02d}+00:00",
        1,
    )


def make_database(tmp_path, rows):
    path = tmp_path / "trades.db"
    SQLiteTradeStore(path).close()
    connection = sqlite3.connect(path)
    with connection:
        connection.executemany(
            "INSERT INTO trades (instrument_id, venue, price, quantity, trade_id,"
            " exchange_timestamp, received_timestamp, buyer_is_maker)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    connection.close()
    return path


def test_clean_data_is_complete(tmp_path):
    path = make_database(tmp_path, [row(i, second=i) for i in (9, 10, 11)])
    (report,) = analyze_trades(path)

    assert (report.rows, report.missing_ids, report.completeness) == (3, 0, 1.0)
    assert report.gaps == []
    assert report.timestamp_regressions == 0


def test_every_planted_fault_is_found(tmp_path):
    path = make_database(
        tmp_path,
        [
            row(1, second=10),
            row(2, price="-5", second=11),
            row(5, quantity="NaN", second=12),
            row("005", second=12),
            row(6, second=1),
            row(7, second=20, received_second=19),
            row(8, second=21, received_second=200),
            row("abc", second=22),
        ],
    )
    (report,) = analyze_trades(path)

    assert report.gaps == [(3, 4)]
    assert report.missing_ids == 2
    assert report.completeness == 6 / 8
    assert report.invalid_prices == 1
    assert report.invalid_quantities == 1
    assert report.repeated_numeric_ids == 1
    assert report.non_numeric_ids == 1
    assert report.timestamp_regressions == 1
    assert report.received_before_exchange == 1
    assert report.delayed_arrivals == 1


def test_unreadable_timestamp_is_counted(tmp_path):
    bad = list(row(1))
    bad[5] = "not a time"
    (report,) = analyze_trades(make_database(tmp_path, [tuple(bad)]))

    assert report.invalid_timestamps == 1


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "absent.db"

    try:
        analyze_trades(path)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("Expected FileNotFoundError")

    assert not path.exists()
