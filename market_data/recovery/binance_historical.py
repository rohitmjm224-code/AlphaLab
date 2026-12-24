"""Recover missing individual trades from Binance Spot REST API."""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.events.models import TradeEvent
from core.events.sequence_tracker import TradeSequenceTracker
from core.storage.sqlite_trade_store import SQLiteTradeStore


class BinanceHistoricalTradeError(RuntimeError):
    """Raised when Binance historical trade retrieval fails."""


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    """Summary of one bounded historical recovery operation."""

    instrument_id: str
    requested_ids: int
    recovered_ids: int
    unresolved_ids: int
    inserted_events: int
    remaining_missing_ranges: tuple[tuple[int, int], ...]
    fetched_ids: int = 0
    already_stored_events: int = 0
    attempted_ids: int = 0
    deferred_ids: int = 0


class BinanceRateLimitError(BinanceHistoricalTradeError):
    """Binance rate-limited (429) or banned (418) this client."""


class BinanceHistoricalTradeClient:
    """Asynchronous client for Binance individual historical trades.

    Retries are bounded. HTTP 429 and transient 5xx responses are retried.
    HTTP 418 (IP ban) and other 4xx responses fail immediately. Retry-After is
    never shortened: if it exceeds max_retry_delay_seconds, the request fails.
    max_retry_delay_seconds also caps exponential backoff.
    """

    BASE_URL = "https://api.binance.com"
    ENDPOINT = "/api/v3/historicalTrades"
    MAX_LIMIT = 1000
    RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        api_key: str | None = None,
        timeout_seconds: float = 10.0,
        base_url: str | None = None,
        max_retries: int = 3,
        retry_base_delay_seconds: float = 1.0,
        max_retry_delay_seconds: float = 30.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
            raise ValueError("max_retries must be a non-negative integer.")
        if retry_base_delay_seconds < 0:
            raise ValueError("retry_base_delay_seconds cannot be negative.")
        if max_retry_delay_seconds < 0:
            raise ValueError("max_retry_delay_seconds cannot be negative.")

        self.api_key = api_key if api_key is not None else os.getenv("BINANCE_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.base_url = (base_url or self.BASE_URL).rstrip("/")
        self.max_retries = max_retries
        self.retry_base_delay_seconds = retry_base_delay_seconds
        self.max_retry_delay_seconds = max_retry_delay_seconds
        self._sleep = sleep

    async def fetch_trades(
        self,
        symbol: str,
        from_id: int,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        """Fetch individual trades starting at from_id."""

        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol must be a non-empty string.")
        if isinstance(from_id, bool) or not isinstance(from_id, int) or from_id <= 0:
            raise ValueError("from_id must be a positive integer.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= self.MAX_LIMIT:
            raise ValueError("limit must be between 1 and 1000.")
        if not self.api_key:
            raise BinanceHistoricalTradeError(
                "BINANCE_API_KEY is required for historical trade lookup."
            )

        return await asyncio.to_thread(
            self._fetch_trades_sync, symbol.strip().upper(), from_id, limit
        )

    def _retry_delay(self, attempt: int, retry_after: str | None) -> float:
        """Return Binance's Retry-After delay, or a capped backoff delay."""

        delay: float | None = None
        if retry_after:
            try:
                seconds = float(retry_after)
                if math.isfinite(seconds):
                    delay = max(0.0, seconds)
            except ValueError:
                try:
                    retry_at = parsedate_to_datetime(retry_after)
                    if retry_at.tzinfo is None:
                        retry_at = retry_at.replace(tzinfo=timezone.utc)
                    delay = max(
                        0.0,
                        (retry_at - datetime.now(timezone.utc)).total_seconds(),
                    )
                except (TypeError, ValueError, OverflowError):
                    delay = None

        if delay is not None:
            return delay

        delay = self.retry_base_delay_seconds * (2 ** attempt)
        # Small jitter prevents synchronized retries without making tests
        # or the upper bound unpredictable.
        delay += random.uniform(0.0, min(0.25, delay * 0.1))

        return min(delay, self.max_retry_delay_seconds)

    def _fetch_trades_sync(
        self,
        symbol: str,
        from_id: int,
        limit: int,
    ) -> list[dict[str, Any]]:
        query = urlencode({"symbol": symbol, "fromId": from_id, "limit": limit})
        request = Request(
            f"{self.base_url}{self.ENDPOINT}?{query}",
            headers={
                "X-MBX-APIKEY": self.api_key or "",
                "Accept": "application/json",
                "User-Agent": "AlphaLab/2.0",
            },
            method="GET",
        )

        for attempt in range(self.max_retries + 1):
            try:
                with urlopen(request, timeout=self.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except HTTPError as exc:
                details = exc.read().decode("utf-8", errors="replace")
                if exc.code in self.RETRYABLE_STATUS_CODES and attempt < self.max_retries:
                    delay = self._retry_delay(attempt, exc.headers.get("Retry-After"))
                    if delay > self.max_retry_delay_seconds:
                        error_type = (
                            BinanceRateLimitError
                            if exc.code == 429
                            else BinanceHistoricalTradeError
                        )
                        raise error_type(
                            f"Binance returned HTTP {exc.code} and asked to wait "
                            f"{delay:.0f} seconds; not retrying: {details}"
                        ) from exc
                    self._sleep(delay)
                    continue
                error_type = (
                    BinanceRateLimitError
                    if exc.code in (418, 429)
                    else BinanceHistoricalTradeError
                )
                raise error_type(
                    f"Binance returned HTTP {exc.code}: {details}"
                ) from exc
            except URLError as exc:
                if attempt < self.max_retries:
                    self._sleep(self._retry_delay(attempt, None))
                    continue
                raise BinanceHistoricalTradeError(
                    f"Could not reach Binance: {exc.reason}"
                ) from exc
            except (TimeoutError, OSError) as exc:
                if attempt < self.max_retries:
                    self._sleep(self._retry_delay(attempt, None))
                    continue
                raise BinanceHistoricalTradeError(
                    f"Historical trade request failed: {exc}"
                ) from exc
            except json.JSONDecodeError as exc:
                raise BinanceHistoricalTradeError(
                    "Binance returned invalid JSON."
                ) from exc
        else:  # Defensive; the loop either breaks or raises.
            raise BinanceHistoricalTradeError("Historical trade request exhausted retries.")

        if not isinstance(payload, list):
            raise BinanceHistoricalTradeError(f"Unexpected Binance response: {payload}")
        if not all(isinstance(item, dict) for item in payload):
            raise BinanceHistoricalTradeError(
                "Binance response contains an invalid trade record."
            )
        return payload


class BinanceTradeRecovery:
    """Recover missing Binance trades into SQLite with a strict per-run budget.

    A recovery call attempts at most ``max_ids_per_run`` missing IDs. Remaining
    ranges stay in the sequence tracker and are eligible for a later call.
    A single instance serializes its recovery operations.
    """

    def __init__(
        self,
        client: Any,
        store: SQLiteTradeStore,
        tracker: TradeSequenceTracker,
        symbol: str,
        batch_size: int = 1000,
        clock: Callable[[], datetime] | None = None,
        max_ids_per_run: int = 1000,
    ) -> None:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol must be a non-empty string.")
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 1000:
            raise ValueError("batch_size must be between 1 and 1000.")
        if (
            isinstance(max_ids_per_run, bool)
            or not isinstance(max_ids_per_run, int)
            or max_ids_per_run <= 0
        ):
            raise ValueError("max_ids_per_run must be a positive integer.")

        self.client = client
        self.store = store
        self.tracker = tracker
        self.symbol = symbol.strip().upper()
        self.batch_size = batch_size
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.max_ids_per_run = max_ids_per_run
        self._recovery_lock = asyncio.Lock()

    @staticmethod
    def _parse_integer(value: Any, field_name: str) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{field_name} must be an integer.")
        if isinstance(value, int):
            parsed = value
        elif isinstance(value, str) and value.isdigit():
            parsed = int(value)
        else:
            raise ValueError(f"{field_name} must be an integer.")
        return parsed

    @staticmethod
    def _to_event(
        raw_trade: dict[str, Any],
        instrument_id: str,
        received_timestamp: datetime,
    ) -> TradeEvent:
        try:
            trade_id = BinanceTradeRecovery._parse_integer(raw_trade["id"], "Trade ID")
            timestamp_ms = BinanceTradeRecovery._parse_integer(
                raw_trade["time"], "Trade timestamp"
            )
            price = Decimal(str(raw_trade["price"]))
            quantity = Decimal(str(raw_trade["qty"]))
            buyer_is_maker = raw_trade["isBuyerMaker"]

            if trade_id <= 0:
                raise ValueError("Trade ID must be positive.")
            if timestamp_ms < 0:
                raise ValueError("Trade timestamp cannot be negative.")
            if not price.is_finite() or price <= 0:
                raise ValueError("Trade price must be finite and positive.")
            if not quantity.is_finite() or quantity <= 0:
                raise ValueError("Trade quantity must be finite and positive.")
            if not isinstance(buyer_is_maker, bool):
                raise ValueError("isBuyerMaker must be a boolean.")
            if (
                not isinstance(received_timestamp, datetime)
                or received_timestamp.tzinfo is None
                or received_timestamp.utcoffset() is None
            ):
                raise ValueError("received_timestamp must be timezone-aware.")

            exchange_timestamp = datetime.fromtimestamp(
                timestamp_ms / 1000, tz=timezone.utc
            )
            return TradeEvent(
                instrument_id=instrument_id,
                venue="BINANCE",
                price=price,
                quantity=quantity,
                trade_id=str(trade_id),
                exchange_timestamp=exchange_timestamp,
                received_timestamp=received_timestamp,
                buyer_is_maker=buyer_is_maker,
            )
        except (
            KeyError, TypeError, ValueError, ArithmeticError,
            InvalidOperation, OverflowError, OSError,
        ) as exc:
            raise BinanceHistoricalTradeError(
                f"Invalid historical trade record: {exc}"
            ) from exc

    async def recover_missing(
        self,
        instrument_id: str,
        max_ids: int | None = None,
        within: tuple[int, int] | None = None,
    ) -> RecoveryResult:
        """Recover at most the configured budget (or a smaller override)."""

        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be non-empty.")
        if max_ids is not None and (
            isinstance(max_ids, bool) or not isinstance(max_ids, int) or max_ids <= 0
        ):
            raise ValueError("max_ids must be a positive integer when provided.")

        normalized_instrument = instrument_id.strip().upper()
        if normalized_instrument != f"BINANCE:{self.symbol}":
            raise ValueError(
                "instrument_id must match the configured Binance symbol: "
                f"BINANCE:{self.symbol}"
            )

        budget = min(self.max_ids_per_run, max_ids) if max_ids is not None else self.max_ids_per_run
        async with self._recovery_lock:
            return await self._recover_missing_locked(
                normalized_instrument, budget, within
            )

    async def _recover_missing_locked(
        self,
        instrument_id: str,
        budget: int,
        within: tuple[int, int] | None = None,
    ) -> RecoveryResult:
        initial_snapshot = self.tracker.snapshot(instrument_id)
        ranges = initial_snapshot.missing_ranges
        if within is not None:
            # Restrict this call to the missing IDs inside the target window.
            ranges = tuple(
                (max(start, within[0]), min(end, within[1]))
                for start, end in ranges
                if start <= within[1] and end >= within[0]
            )
        requested_ids = sum(end - start + 1 for start, end in ranges)

        fetched_ids = 0
        recovered_ids = 0
        inserted_events = 0
        already_stored_events = 0
        attempted_ids = 0

        for range_start, range_end in ranges:
            cursor = range_start
            while cursor <= range_end and attempted_ids < budget:
                remaining_budget = budget - attempted_ids
                requested_limit = min(
                    self.batch_size,
                    range_end - cursor + 1,
                    remaining_budget,
                )
                attempted_ids += requested_limit

                raw_trades = await self.client.fetch_trades(
                    symbol=self.symbol,
                    from_id=cursor,
                    limit=requested_limit,
                )
                if not raw_trades:
                    break

                events_by_id: dict[int, TradeEvent] = {}
                highest_returned = cursor - 1
                for raw_trade in raw_trades:
                    event = self._to_event(
                        raw_trade=raw_trade,
                        instrument_id=instrument_id,
                        received_timestamp=self.clock(),
                    )
                    numeric_id = int(event.trade_id)
                    highest_returned = max(highest_returned, numeric_id)
                    if cursor <= numeric_id < cursor + requested_limit:
                        events_by_id[numeric_id] = event

                # Nothing at or after the cursor: no evidence to move on.
                if highest_returned < cursor:
                    break

                fetched_ids += len(events_by_id)
                for numeric_id in sorted(events_by_id):
                    event = events_by_id[numeric_id]
                    was_inserted = self.store.save(event, source="recovery")
                    if was_inserted:
                        inserted_events += 1
                    else:
                        already_stored_events += 1
                    self.tracker.observe(event)
                    recovered_ids += 1

                # A later ID came back, so any ID skipped before it was not
                # returned. It stays missing; recovery carries on past it.
                cursor = min(highest_returned + 1, cursor + requested_limit)

            if attempted_ids >= budget:
                break

        final_snapshot = self.tracker.snapshot(instrument_id)
        deferred_ids = max(0, requested_ids - attempted_ids)

        return RecoveryResult(
            instrument_id=instrument_id,
            requested_ids=requested_ids,
            recovered_ids=recovered_ids,
            unresolved_ids=final_snapshot.missing_count,
            inserted_events=inserted_events,
            remaining_missing_ranges=final_snapshot.missing_ranges,
            fetched_ids=fetched_ids,
            already_stored_events=already_stored_events,
            attempted_ids=attempted_ids,
            deferred_ids=deferred_ids,
        )
