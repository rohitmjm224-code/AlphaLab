
import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from core.events.models import TradeEvent
from core.events.sequence_tracker import TradeSequenceTracker
from core.storage.sqlite_trade_store import SQLiteTradeStore
from market_data.recovery.binance_historical import (
    BinanceHistoricalTradeClient,
    BinanceHistoricalTradeError,
    BinanceTradeRecovery,
)


INSTRUMENT_ID = "BINANCE:BTCUSDT"


def make_event(trade_id: int) -> TradeEvent:
    timestamp = datetime.now(timezone.utc)

    return TradeEvent(
        instrument_id=INSTRUMENT_ID,
        venue="BINANCE",
        price=Decimal("50000"),
        quantity=Decimal("0.01"),
        trade_id=str(trade_id),
        exchange_timestamp=timestamp,
        received_timestamp=timestamp,
        buyer_is_maker=True,
    )


def make_raw_trade(trade_id: int) -> dict:
    return {
        "id": trade_id,
        "price": "50000.12000000",
        "qty": "0.01000000",
        "time": 1797854400000,
        "isBuyerMaker": True,
        "isBestMatch": True,
    }


class FakeHistoricalClient:
    def __init__(self, trades_by_id=None):
        self.trades_by_id = trades_by_id or {}
        self.calls = []

    async def fetch_trades(self, symbol, from_id, limit):
        self.calls.append((symbol, from_id, limit))

        return [
            self.trades_by_id[trade_id]
            for trade_id in sorted(self.trades_by_id)
            if from_id <= trade_id < from_id + limit
        ]


class FailingHistoricalClient:
    async def fetch_trades(self, symbol, from_id, limit):
        raise BinanceHistoricalTradeError("Simulated API failure.")


class ConcurrentTrackingClient:
    """Fake client that records overlapping fetch calls."""

    def __init__(self, trades_by_id):
        self.trades_by_id = trades_by_id
        self.active_calls = 0
        self.maximum_active_calls = 0
        self.calls = []

    async def fetch_trades(self, symbol, from_id, limit):
        self.calls.append((symbol, from_id, limit))
        self.active_calls += 1
        self.maximum_active_calls = max(
            self.maximum_active_calls,
            self.active_calls,
        )

        try:
            await asyncio.sleep(0.02)

            return [
                self.trades_by_id[trade_id]
                for trade_id in sorted(self.trades_by_id)
                if from_id <= trade_id < from_id + limit
            ]
        finally:
            self.active_calls -= 1


def create_gap(tracker, first_id=101, last_id=104):
    tracker.observe(make_event(first_id))
    tracker.observe(make_event(last_id))


def test_recovery_fills_missing_trade_ids(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    client = FakeHistoricalClient({
        102: make_raw_trade(102),
        103: make_raw_trade(103),
    })

    with SQLiteTradeStore(tmp_path / "recovery.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.requested_ids == 2
        assert result.recovered_ids == 2
        assert result.fetched_ids == 2
        assert result.inserted_events == 2
        assert result.already_stored_events == 0
        assert result.unresolved_ids == 0
        assert result.remaining_missing_ranges == ()
        assert tracker.snapshot(INSTRUMENT_ID).missing_count == 0
        assert store.count(INSTRUMENT_ID) == 2

        stored = store.get_trades(INSTRUMENT_ID)
        assert {trade.trade_id for trade in stored} == {"102", "103"}


def test_recovery_leaves_unavailable_ids_unresolved(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    client = FakeHistoricalClient({
        102: make_raw_trade(102),
    })

    with SQLiteTradeStore(tmp_path / "partial.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.recovered_ids == 1
        assert result.fetched_ids == 1
        assert result.inserted_events == 1
        assert result.already_stored_events == 0
        assert result.unresolved_ids == 1
        assert result.remaining_missing_ranges == ((103, 103),)
        assert store.count(INSTRUMENT_ID) == 1


def test_recovery_handles_empty_api_response(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    client = FakeHistoricalClient()

    with SQLiteTradeStore(tmp_path / "empty.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.recovered_ids == 0
        assert result.fetched_ids == 0
        assert result.inserted_events == 0
        assert result.already_stored_events == 0
        assert result.unresolved_ids == 2
        assert result.remaining_missing_ranges == ((102, 103),)
        assert store.count(INSTRUMENT_ID) == 0


def test_recovery_propagates_api_failure(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    with SQLiteTradeStore(tmp_path / "failure.db") as store:
        recovery = BinanceTradeRecovery(
            client=FailingHistoricalClient(),
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        with pytest.raises(
            BinanceHistoricalTradeError,
            match="Simulated API failure",
        ):
            asyncio.run(
                recovery.recover_missing(INSTRUMENT_ID)
            )

        assert tracker.snapshot(INSTRUMENT_ID).missing_count == 2
        assert store.count(INSTRUMENT_ID) == 0


def test_recovery_rejects_mismatched_instrument(tmp_path):
    tracker = TradeSequenceTracker()
    client = FakeHistoricalClient()

    with SQLiteTradeStore(tmp_path / "symbol.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        with pytest.raises(ValueError, match="configured Binance symbol"):
            asyncio.run(
                recovery.recover_missing("BINANCE:ETHUSDT")
            )

        assert client.calls == []


def test_recovery_rejects_invalid_historical_record(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    invalid_trade = make_raw_trade(102)
    invalid_trade["price"] = "not-a-price"

    client = FakeHistoricalClient({102: invalid_trade})

    with SQLiteTradeStore(tmp_path / "invalid.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        with pytest.raises(
            BinanceHistoricalTradeError,
            match="Invalid historical trade record",
        ):
            asyncio.run(
                recovery.recover_missing(INSTRUMENT_ID)
            )

        assert tracker.snapshot(INSTRUMENT_ID).missing_count == 2
        assert store.count(INSTRUMENT_ID) == 0


def test_recovery_splits_large_ranges_into_batches(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker, first_id=201, last_id=205)

    client = FakeHistoricalClient({
        202: make_raw_trade(202),
        203: make_raw_trade(203),
        204: make_raw_trade(204),
    })

    with SQLiteTradeStore(tmp_path / "batches.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
            batch_size=2,
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.requested_ids == 3
        assert result.recovered_ids == 3
        assert result.fetched_ids == 3
        assert result.inserted_events == 3
        assert result.already_stored_events == 0
        assert result.unresolved_ids == 0
        assert client.calls == [
            ("BTCUSDT", 202, 2),
            ("BTCUSDT", 204, 1),
        ]
        assert store.count(INSTRUMENT_ID) == 3


def test_recovery_with_no_missing_ranges_makes_no_api_call(tmp_path):
    tracker = TradeSequenceTracker()
    tracker.observe(make_event(301))
    tracker.observe(make_event(302))

    client = FakeHistoricalClient()

    with SQLiteTradeStore(tmp_path / "no-gap.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.requested_ids == 0
        assert result.recovered_ids == 0
        assert result.fetched_ids == 0
        assert result.unresolved_ids == 0
        assert client.calls == []


def test_historical_client_validates_request_parameters():
    client = BinanceHistoricalTradeClient(api_key="test-key")

    with pytest.raises(ValueError):
        asyncio.run(client.fetch_trades("", 100, 10))

    with pytest.raises(ValueError):
        asyncio.run(client.fetch_trades("BTCUSDT", 0, 10))

    with pytest.raises(ValueError):
        asyncio.run(client.fetch_trades("BTCUSDT", 100, 1001))


def test_historical_client_requires_api_key():
    client = BinanceHistoricalTradeClient(api_key="")

    with pytest.raises(
        BinanceHistoricalTradeError,
        match="BINANCE_API_KEY is required",
    ):
        asyncio.run(
            client.fetch_trades("BTCUSDT", 100, 10)
        )


def test_recovery_counts_only_new_database_insertions(tmp_path):
    tracker = TradeSequenceTracker()
    create_gap(tracker)

    # Trade 102 already exists in SQLite, but the tracker still
    # considers it missing.
    with SQLiteTradeStore(tmp_path / "duplicate.db") as store:
        store.save(make_event(102))

        client = FakeHistoricalClient({
            102: make_raw_trade(102),
            103: make_raw_trade(103),
        })

        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.requested_ids == 2
        assert result.recovered_ids == 2
        assert result.fetched_ids == 2
        assert result.inserted_events == 1
        assert result.already_stored_events == 1
        assert result.unresolved_ids == 0
        assert store.count(INSTRUMENT_ID) == 2


def test_recovery_does_not_skip_a_missing_leading_id(tmp_path):
    """A later ID in a response must not make recovery skip an earlier gap."""

    tracker = TradeSequenceTracker()
    create_gap(tracker)

    # The response contains 103 but not the requested first ID, 102.
    client = FakeHistoricalClient({
        103: make_raw_trade(103),
    })

    with SQLiteTradeStore(tmp_path / "leading_gap.db") as store:
        recovery = BinanceTradeRecovery(
            client=client,
            store=store,
            tracker=tracker,
            symbol="BTCUSDT",
        )

        result = asyncio.run(
            recovery.recover_missing(INSTRUMENT_ID)
        )

        assert result.requested_ids == 2
        assert result.recovered_ids == 0
        # Binance returned one valid record (103), but recovery did not
        # process it because the leading missing ID (102) was absent.
        assert result.fetched_ids == 1
        assert result.recovered_ids == 0
        assert result.inserted_events == 0
        assert result.unresolved_ids == 2
        assert result.remaining_missing_ranges == ((102, 103),)
        assert store.count(INSTRUMENT_ID) == 0
        assert client.calls == [("BTCUSDT", 102, 2)]


def test_concurrent_calls_on_same_recovery_instance_are_serialized(tmp_path):
    """Two concurrent calls must not fetch the same range simultaneously."""

    async def scenario():
        tracker = TradeSequenceTracker()
        create_gap(tracker)

        client = ConcurrentTrackingClient({
            102: make_raw_trade(102),
            103: make_raw_trade(103),
        })

        with SQLiteTradeStore(tmp_path / "concurrent_recovery.db") as store:
            recovery = BinanceTradeRecovery(
                client=client,
                store=store,
                tracker=tracker,
                symbol="BTCUSDT",
            )

            first, second = await asyncio.gather(
                recovery.recover_missing(INSTRUMENT_ID),
                recovery.recover_missing(INSTRUMENT_ID),
            )

            assert client.maximum_active_calls == 1
            assert len(client.calls) == 1

            assert sorted([
                first.requested_ids,
                second.requested_ids,
            ]) == [0, 2]

            assert first.recovered_ids + second.recovered_ids == 2
            assert first.inserted_events + second.inserted_events == 2
            assert store.count(INSTRUMENT_ID) == 2
            assert tracker.snapshot(INSTRUMENT_ID).missing_count == 0

    asyncio.run(scenario())
