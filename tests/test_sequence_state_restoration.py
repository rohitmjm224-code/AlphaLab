from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from core.storage.sqlite_trade_store import SQLiteTradeStore


def make_event(
    trade_id: str,
    instrument_id: str = "BTC/USDT",
    timestamp: datetime | None = None,
) -> TradeEvent:
    exchange_timestamp = timestamp or datetime.now(timezone.utc)
    return TradeEvent(
        instrument_id=instrument_id,
        venue="BINANCE",
        price=Decimal("50000"),
        quantity=Decimal("0.1"),
        trade_id=trade_id,
        exchange_timestamp=exchange_timestamp,
        received_timestamp=exchange_timestamp + timedelta(milliseconds=50),
        buyer_is_maker=True,
    )


def test_store_lists_distinct_instruments_in_sorted_order(tmp_path):
    with SQLiteTradeStore(tmp_path / "instruments.db") as store:
        store.save_many([
            make_event("1", instrument_id="ETH/USDT"),
            make_event("2", instrument_id="BTC/USDT"),
            make_event("3", instrument_id="BTC/USDT"),
        ])

        assert store.get_instrument_ids() == ["BTC/USDT", "ETH/USDT"]


def test_store_retrieves_trades_in_numeric_id_order(tmp_path):
    early = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    with SQLiteTradeStore(tmp_path / "numeric-order.db") as store:
        store.save_many([
            make_event("10", timestamp=early),
            make_event("2", timestamp=early + timedelta(seconds=10)),
            make_event("1", timestamp=early + timedelta(seconds=20)),
        ])

        result = store.get_trades_by_trade_id("BTC/USDT", limit=10)

        assert [event.trade_id for event in result] == ["1", "2", "10"]

        # The existing API must retain exchange-timestamp ordering.
        chronological = store.get_trades("BTC/USDT")
        assert [event.trade_id for event in chronological] == ["10", "2", "1"]


def test_store_trade_id_retrieval_supports_pagination(tmp_path):
    with SQLiteTradeStore(tmp_path / "pagination.db") as store:
        store.save_many([make_event(str(index)) for index in range(1, 6)])

        first_page = store.get_trades_by_trade_id(
            "BTC/USDT", limit=2, offset=0
        )
        second_page = store.get_trades_by_trade_id(
            "BTC/USDT", limit=2, offset=2
        )

        assert [event.trade_id for event in first_page] == ["1", "2"]
        assert [event.trade_id for event in second_page] == ["3", "4"]


@pytest.mark.parametrize(
    ("limit", "offset"),
    [(0, 0), (-1, 0), (True, 0), (1, -1), (1, True), (1.5, 0)],
)
def test_store_trade_id_retrieval_rejects_invalid_pagination(
    tmp_path, limit, offset
):
    with SQLiteTradeStore(tmp_path / "invalid-pagination.db") as store:
        with pytest.raises(ValueError):
            store.get_trades_by_trade_id(
                "BTC/USDT", limit=limit, offset=offset
            )


def test_pipeline_reconstructs_missing_ids_after_process_restart(tmp_path):
    async def scenario():
        database_path = tmp_path / "sequence-restart.db"
        first_pipeline = MarketDataPipeline(database_path=database_path)

        await first_pipeline.start()
        await first_pipeline.publish(make_event("101"))
        await first_pipeline.publish(make_event("104"))
        await first_pipeline.publish(make_event("105"))
        await first_pipeline.wait_until_idle()
        await first_pipeline.close()

        second_pipeline = MarketDataPipeline(database_path=database_path)
        restored = second_pipeline.sequence_snapshot("BTC/USDT")

        # State is reconstructed by start(), not merely by constructing
        # the pipeline.
        assert restored.highest_trade_id is None

        await second_pipeline.start()
        restored = second_pipeline.sequence_snapshot("BTC/USDT")

        assert restored.highest_trade_id == 105
        assert restored.missing_ranges == ((102, 103),)
        assert restored.missing_count == 2
        assert restored.total_observations == 3

        await second_pipeline.close()

    import asyncio
    asyncio.run(scenario())


def test_pipeline_restores_each_instrument_independently(tmp_path):
    async def scenario():
        database_path = tmp_path / "multiple-instruments.db"
        with SQLiteTradeStore(database_path) as store:
            store.save_many([
                make_event("10", instrument_id="BTC/USDT"),
                make_event("12", instrument_id="BTC/USDT"),
                make_event("50", instrument_id="ETH/USDT"),
                make_event("53", instrument_id="ETH/USDT"),
            ])

        pipeline = MarketDataPipeline(database_path=database_path)
        await pipeline.start()

        btc = pipeline.sequence_snapshot("BTC/USDT")
        eth = pipeline.sequence_snapshot("ETH/USDT")

        assert btc.highest_trade_id == 12
        assert btc.missing_ranges == ((11, 11),)
        assert eth.highest_trade_id == 53
        assert eth.missing_ranges == ((51, 52),)

        await pipeline.close()

    import asyncio
    asyncio.run(scenario())


def test_same_pipeline_instance_does_not_replay_state_on_restart(tmp_path):
    async def scenario():
        pipeline = MarketDataPipeline(
            database_path=tmp_path / "same-instance.db"
        )

        await pipeline.start()
        await pipeline.publish(make_event("101"))
        await pipeline.publish(make_event("103"))
        await pipeline.wait_until_idle()

        before_restart = pipeline.sequence_snapshot("BTC/USDT")
        assert before_restart.total_observations == 2
        assert before_restart.missing_ranges == ((102, 102),)

        await pipeline.stop()
        await pipeline.start()

        after_restart = pipeline.sequence_snapshot("BTC/USDT")
        assert after_restart.total_observations == 2
        assert after_restart.missing_ranges == ((102, 102),)

        await pipeline.close()

    import asyncio
    asyncio.run(scenario())


def test_pipeline_reconstruction_skips_non_numeric_persisted_ids(tmp_path):
    async def scenario():
        database_path = tmp_path / "invalid-stored-id.db"
        with SQLiteTradeStore(database_path) as store:
            store.save_many([
                make_event("101"),
                make_event("legacy-trade-id"),
                make_event("103"),
            ])

        pipeline = MarketDataPipeline(database_path=database_path)
        await pipeline.start()

        snapshot = pipeline.sequence_snapshot("BTC/USDT")
        assert snapshot.highest_trade_id == 103
        assert snapshot.missing_ranges == ((102, 102),)
        assert pipeline.sequence_tracking_skipped_count == 1

        await pipeline.close()

    import asyncio
    asyncio.run(scenario())


def test_pipeline_without_storage_marks_sequence_state_restored():
    async def scenario():
        pipeline = MarketDataPipeline()
        await pipeline.start()
        await pipeline.publish(make_event("101"))
        await pipeline.wait_until_idle()

        snapshot = pipeline.sequence_snapshot("BTC/USDT")
        assert snapshot.highest_trade_id == 101
        assert snapshot.total_observations == 1

        await pipeline.close()

    import asyncio
    asyncio.run(scenario())
