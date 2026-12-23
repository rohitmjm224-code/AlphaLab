"""Coordinate live market-data ingestion with bounded historical recovery."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.recovery.binance_historical import (
    BinanceRateLimitError,
    BinanceTradeRecovery,
    RecoveryResult,
)

logger = logging.getLogger(__name__)

EventCallback = Callable[[TradeEvent], Awaitable[None] | None]


class MarketDataRecoveryCoordinator:
    """Coordinate live ingestion with separate backfill and reconnect budgets.

    The backfill budget (``recovery.max_ids_per_run``) is spent oldest gap
    first. A positive ``reconnect_budget`` is reserved for the gaps created by
    reconnects. If it is zero, reconnects share the backfill budget.
    """

    def __init__(
        self,
        pipeline: MarketDataPipeline,
        provider: Any,
        recovery: BinanceTradeRecovery,
        instrument_id: str,
        reconnect_budget: int = 0,
    ) -> None:
        if not isinstance(instrument_id, str) or not instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string.")
        if not pipeline.storage_enabled or pipeline.trade_store is None:
            raise ValueError("Recovery coordination requires pipeline storage.")
        if recovery.store is not pipeline.trade_store:
            raise ValueError("Recovery must use the pipeline's exact trade store.")
        if recovery.tracker is not pipeline.sequence_tracker:
            raise ValueError("Recovery must use the pipeline's exact sequence tracker.")
        if not callable(getattr(provider, "stream_trades", None)):
            raise TypeError("provider must implement stream_trades().")
        if not hasattr(provider, "connection_metrics"):
            raise TypeError("provider must expose connection_metrics.")

        if (
            isinstance(reconnect_budget, bool)
            or not isinstance(reconnect_budget, int)
            or reconnect_budget < 0
        ):
            raise ValueError("reconnect_budget must be a non-negative integer.")

        if reconnect_budget > recovery.max_ids_per_run:
            raise ValueError(
                "reconnect_budget cannot exceed recovery.max_ids_per_run."
            )

        self.pipeline = pipeline
        self.provider = provider
        self.recovery = recovery
        self.instrument_id = instrument_id.strip().upper()
        self.last_recovery_result: RecoveryResult | None = None
        self.last_recovery_error: str | None = None
        self.recovery_attempts = 0
        self.recovery_ids_attempted = 0
        self._remaining_recovery_budget = recovery.max_ids_per_run
        self.reconnect_budget = reconnect_budget
        self._remaining_reconnect_budget = reconnect_budget
        self.recovery_halted = False

    @property
    def recovery_budget_remaining(self) -> int:
        return self._remaining_recovery_budget

    @property
    def reconnect_budget_remaining(self) -> int:
        return self._remaining_reconnect_budget

    async def recover_pending_gaps(self) -> RecoveryResult | None:
        """Backfill pending gaps, oldest first, within the backfill budget."""

        snapshot = self.pipeline.sequence_snapshot(self.instrument_id)
        if snapshot.missing_count == 0:
            return None
        return await self._recover("_remaining_recovery_budget")

    async def recover_reconnect_gap(
        self, first_id: int, last_id: int
    ) -> RecoveryResult | None:
        """Recover one reconnect gap using only the reconnect budget."""

        snapshot = self.pipeline.sequence_snapshot(self.instrument_id)
        if not any(
            start <= last_id and end >= first_id
            for start, end in snapshot.missing_ranges
        ):
            return None
        return await self._recover(
            "_remaining_reconnect_budget", within=(first_id, last_id)
        )

    async def _recover(self, budget_name: str, **target) -> RecoveryResult | None:
        reserved_budget = getattr(self, budget_name)
        if self.recovery_halted or reserved_budget <= 0:
            return None

        self.recovery_attempts += 1
        self.last_recovery_result = None
        self.last_recovery_error = None

        # Reserve the budget before awaiting the recovery operation. If the API
        # fails midway, keep the reservation consumed: the coordinator cannot
        # know how many IDs the failed operation queried.
        setattr(self, budget_name, 0)

        try:
            result = await self.recovery.recover_missing(
                self.instrument_id,
                max_ids=reserved_budget,
                **target,
            )
        except Exception as exc:
            if isinstance(exc, BinanceRateLimitError):
                self.recovery_halted = True
            self.last_recovery_error = f"{type(exc).__name__}: {exc}"
            logger.exception(
                "Historical recovery failed for %s; live ingestion will continue.",
                self.instrument_id,
            )
            return None

        self.last_recovery_result = result
        self.recovery_ids_attempted += result.attempted_ids
        setattr(self, budget_name, max(0, reserved_budget - result.attempted_ids))

        logger.info(
            "Historical recovery for %s: attempted=%d fetched=%d recovered=%d "
            "inserted=%d already_stored=%d deferred=%d unresolved=%d budget_left=%d",
            self.instrument_id,
            result.attempted_ids,
            result.fetched_ids,
            result.recovered_ids,
            result.inserted_events,
            result.already_stored_events,
            result.deferred_ids,
            result.unresolved_ids,
            getattr(self, budget_name),
        )
        return result

    async def run(self, on_event: EventCallback | None = None) -> None:
        """Run the provider stream until it ends or the task is cancelled."""

        if not self.pipeline.is_running:
            raise RuntimeError("The market-data pipeline must be started first.")

        await self.recover_pending_gaps()
        last_reconnect_count = self.provider.connection_metrics.reconnects
        last_live_id: int | None = None

        async for event in self.provider.stream_trades(self.recovery.symbol):
            await self.pipeline.publish(event)

            if on_event is not None:
                callback_result = on_event(event)
                if inspect.isawaitable(callback_result):
                    await callback_result

            matches = event.instrument_id.strip().upper() == self.instrument_id
            live_id = (
                int(event.trade_id)
                if matches and event.trade_id.isdecimal()
                else None
            )

            current_reconnect_count = self.provider.connection_metrics.reconnects
            if current_reconnect_count > last_reconnect_count:
                last_reconnect_count = current_reconnect_count
                await self.pipeline.wait_until_idle()
                if not self.reconnect_budget:
                    if matches:
                        await self.recover_pending_gaps()
                elif live_id is not None and last_live_id is not None:
                    await self.recover_reconnect_gap(last_live_id + 1, live_id - 1)

            if live_id is not None:
                last_live_id = max(live_id, last_live_id or live_id)

        await self.pipeline.wait_until_idle()
