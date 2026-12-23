
import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.storage.sqlite_trade_store import SQLiteTradeStore


def make_event(
    trade_id: str,
    price: str = "50000",
    timestamp: datetime | None = None,
) -> TradeEvent:
    exchange_timestamp = timestamp or datetime.now(timezone.utc)

    return TradeEvent(
        instrument_id="BTC/USDT",
        venue="BINANCE",
        price=Decimal(price),
        quantity=Decimal("0.1"),
        trade_id=trade_id,
        exchange_timestamp=exchange_timestamp,
        received_timestamp=exchange_timestamp + timedelta(milliseconds=50),
        buyer_is_maker=True,
    )


def test_pipeline_persists_published_events(tmp_path):
    async def scenario():
        database_path = tmp_path / "pipeline.db"

        pipeline = MarketDataPipeline(
            database_path=database_path
        )

        await pipeline.start()
        await pipeline.publish(make_event("trade-1"))
        await pipeline.wait_until_idle()

        assert pipeline.stored_trade_count == 1
        assert pipeline.snapshot("BTC/USDT").trade_count == 1

        await pipeline.close()

        with SQLiteTradeStore(database_path) as store:
            assert store.count() == 1

    asyncio.run(scenario())


def test_pipeline_persists_multiple_events(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "multiple.db",
            worker_count=2,
        )

        await pipeline.start()

        for index in range(10):
            await pipeline.publish(
                make_event(str(index), price=str(50000 + index))
            )

        await pipeline.wait_until_idle()

        assert pipeline.stored_trade_count == 10
        assert pipeline.snapshot("BTC/USDT").trade_count == 10

        await pipeline.close()

    asyncio.run(scenario())


def test_pipeline_storage_survives_restart(tmp_path):
    async def scenario():
        database_path = tmp_path / "restart.db"

        first_pipeline = MarketDataPipeline(
            database_path=database_path
        )

        await first_pipeline.start()
        await first_pipeline.publish(make_event("trade-1"))
        await first_pipeline.wait_until_idle()
        await first_pipeline.close()

        second_pipeline = MarketDataPipeline(
            database_path=database_path
        )

        assert second_pipeline.stored_trade_count == 1
        assert len(
            second_pipeline.get_stored_trades("BTC/USDT")
        ) == 1

        await second_pipeline.close()

    asyncio.run(scenario())


def test_pipeline_without_storage_still_works():
    async def scenario():
        pipeline = MarketDataPipeline()

        await pipeline.start()
        await pipeline.publish(make_event("trade-1"))
        await pipeline.wait_until_idle()

        assert pipeline.storage_enabled is False
        assert pipeline.stored_trade_count == 0
        assert pipeline.snapshot("BTC/USDT").trade_count == 1

        await pipeline.stop()

    asyncio.run(scenario())


def test_pipeline_can_restart_with_storage(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "restart-same-instance.db"
        )

        await pipeline.start()
        await pipeline.publish(make_event("trade-1"))
        await pipeline.wait_until_idle()
        await pipeline.stop()

        await pipeline.start()
        await pipeline.publish(make_event("trade-2"))
        await pipeline.wait_until_idle()

        assert pipeline.stored_trade_count == 2
        assert pipeline.snapshot("BTC/USDT").trade_count == 2

        await pipeline.close()

    asyncio.run(scenario())


def test_pipeline_rejects_publish_after_close(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "closed.db"
        )

        await pipeline.start()
        await pipeline.close()

        with pytest.raises(RuntimeError):
            await pipeline.publish(make_event("trade-1"))

    asyncio.run(scenario())


def test_pipeline_rejects_start_after_close(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "closed-start.db"
        )

        await pipeline.close()

        with pytest.raises(RuntimeError):
            await pipeline.start()

    asyncio.run(scenario())


def test_pipeline_reports_storage_disabled(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline()

        with pytest.raises(RuntimeError):
            pipeline.get_stored_trades("BTC/USDT")

        await pipeline.close()

    asyncio.run(scenario())

def test_pipeline_does_not_count_duplicate_persisted_events(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "duplicates.db"
        )

        event = make_event("duplicate-trade-1")

        await pipeline.start()

        await pipeline.publish(event)
        await pipeline.wait_until_idle()

        await pipeline.publish(event)
        await pipeline.wait_until_idle()

        assert pipeline.stored_trade_count == 1
        assert pipeline.snapshot("BTC/USDT").trade_count == 1
        assert pipeline.metrics.processor.processed == 2
        assert pipeline.metrics.processor.failed == 0

        await pipeline.close()

    asyncio.run(scenario())
