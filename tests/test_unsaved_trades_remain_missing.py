"""A trade that could not be saved must not be counted as seen."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline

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


def run(tmp_path, failures):
    """Publish IDs 1 to 3, failing to save ID 2 the given number of times."""

    async def scenario():
        pipeline = MarketDataPipeline(database_path=tmp_path / "trades.db")
        save = pipeline.trade_store.save
        remaining = [failures]

        def flaky_save(event, source):
            if event.trade_id == "2" and remaining[0] > 0:
                remaining[0] -= 1
                raise OSError("simulated disk failure")
            return save(event, source)

        pipeline.trade_store.save = flaky_save
        await pipeline.start()
        try:
            for trade_id in (1, 2, 3):
                await pipeline.publish(make_event(trade_id))
            await pipeline.wait_until_idle()
            return pipeline.sequence_snapshot(INSTRUMENT)
        finally:
            await pipeline.close()

    return asyncio.run(scenario())


def test_dead_lettered_trade_is_reported_missing(tmp_path):
    snapshot = run(tmp_path, failures=3)

    assert snapshot.missing_ranges == ((2, 2),)


def test_trade_saved_on_retry_is_not_missing_or_duplicated(tmp_path):
    snapshot = run(tmp_path, failures=1)

    assert snapshot.missing_count == 0
    assert snapshot.duplicate_count == 0
