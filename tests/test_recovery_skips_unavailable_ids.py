"""An ID that Binance does not return must not block the IDs after it."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.sequence_tracker import TradeSequenceTracker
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


class FakeBinance:
    """Like the real endpoint: the first `limit` trades at or after from_id."""

    def __init__(self, unavailable):
        self.unavailable = set(unavailable)

    async def fetch_trades(self, symbol, from_id, limit):
        ids = []
        trade_id = from_id
        while len(ids) < limit and trade_id <= 100:
            if trade_id not in self.unavailable:
                ids.append(trade_id)
            trade_id += 1
        return [
            {"id": i, "time": 0, "price": "1", "qty": "1", "isBuyerMaker": True}
            for i in ids
        ]


def recover(tmp_path, seen, unavailable, batch_size=10):
    tracker = TradeSequenceTracker()
    for trade_id in seen:
        tracker.observe(make_event(trade_id))

    with SQLiteTradeStore(tmp_path / "trades.db") as store:
        recovery = BinanceTradeRecovery(
            FakeBinance(unavailable),
            store,
            tracker,
            "BTCUSDT",
            batch_size=batch_size,
            max_ids_per_run=100,
        )
        return asyncio.run(recovery.recover_missing(INSTRUMENT))


def test_ids_after_a_leading_hole_are_recovered(tmp_path):
    result = recover(tmp_path, seen=[1, 30], unavailable=[2])

    assert result.remaining_missing_ranges == ((2, 2),)
    assert result.recovered_ids == 27


def test_hole_in_the_middle_of_a_page_is_the_only_id_left(tmp_path):
    result = recover(tmp_path, seen=[1, 30], unavailable=[15])

    assert result.remaining_missing_ranges == ((15, 15),)


def test_a_page_with_no_available_ids_is_passed_over(tmp_path):
    result = recover(tmp_path, seen=[1, 30], unavailable=range(2, 14))

    assert result.remaining_missing_ranges == ((2, 13),)


def test_later_gaps_are_still_reached(tmp_path):
    result = recover(tmp_path, seen=[1, 3, 8], unavailable=[2])

    assert result.remaining_missing_ranges == ((2, 2),)
