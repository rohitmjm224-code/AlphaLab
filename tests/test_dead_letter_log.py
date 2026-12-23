"""Dead letters must survive after the pipeline has closed."""

import asyncio
import json
from datetime import datetime, timezone
from decimal import Decimal

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline

LOG_NAME = "trades.dead_letters.jsonl"
WHEN = datetime(2026, 1, 1, 12, 0, 0, 123000, tzinfo=timezone.utc)


def make_event(trade_id):
    return TradeEvent(
        instrument_id="BINANCE:BTCUSDT",
        venue="BINANCE",
        price=Decimal("95000.12345678"),
        quantity=Decimal("0.00010000"),
        trade_id=trade_id,
        exchange_timestamp=WHEN,
        received_timestamp=WHEN,
        buyer_is_maker=True,
    )


def run(tmp_path, trade_ids):
    """Publish the IDs while every save of an ID starting "bad" fails."""

    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "trades.db", storage_source="live"
        )
        pipeline._processor._retry_base_delay = 0
        save = pipeline.trade_store.save

        def failing_save(event, source):
            if event.trade_id.startswith("bad"):
                raise OSError("simulated disk failure")
            return save(event, source)

        pipeline.trade_store.save = failing_save
        await pipeline.start()
        try:
            for trade_id in trade_ids:
                await pipeline.publish(make_event(trade_id))
            await asyncio.wait_for(pipeline.wait_until_idle(), 2)
            return pipeline.stored_trade_count, pipeline.metrics.processor
        finally:
            await pipeline.close()

    return asyncio.run(scenario())


def read_log(tmp_path):
    lines = (tmp_path / LOG_NAME).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def test_failed_event_can_be_read_back_after_close(tmp_path):
    run(tmp_path, ["bad-1"])

    assert read_log(tmp_path) == [
        {
            "instrument_id": "BINANCE:BTCUSDT",
            "venue": "BINANCE",
            "trade_id": "bad-1",
            "price": "95000.12345678",
            "quantity": "0.00010000",
            "exchange_timestamp": "2026-01-01T12:00:00.123000+00:00",
            "received_timestamp": "2026-01-01T12:00:00.123000+00:00",
            "buyer_is_maker": True,
            "source": "live",
            "attempts": 3,
            "error_type": "OSError",
            "error_message": "simulated disk failure",
        }
    ]


def test_log_is_appended_across_runs(tmp_path):
    run(tmp_path, ["bad-1"])
    run(tmp_path, ["bad-2"])

    assert [record["trade_id"] for record in read_log(tmp_path)] == [
        "bad-1",
        "bad-2",
    ]


def test_unwritable_log_does_not_stop_processing(tmp_path):
    (tmp_path / LOG_NAME).mkdir()  # opening a directory for writing fails
    stored, metrics = run(tmp_path, ["bad-1", "2"])

    assert stored == 1
    assert metrics.dead_lettered == 1
