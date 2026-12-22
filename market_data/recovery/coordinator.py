"""Coordinate live market-data ingestion with bounded historical recovery."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from core.events.models import TradeEvent
from core.events.pipeline import MarketDataPipeline
from market_data.recovery.binance_historical import (
    BinanceTradeRecovery,
    RecoveryResult,
)

logger = logging.getLogger(__name__)

EventCallback = Callable[[TradeEvent], Awaitable[None] | None]


class MarketDataRecoveryCoordinator:
    """Coordinate live ingestion and a total recovery budget per run."""

    def __init__(
        self,
        pipeline: MarketDataPipeline,
        provider: Any,
        recovery: BinanceTradeRecovery,
        instrument_id: str,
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

        self.pipeline = pipeline
        self.provider = provider
        self.recovery = recovery
        self.instrument_id = instrument_id.strip().upper()
        self.last_recovery_result: RecoveryResult | None = None
        self.last_recovery_error: str | None = None
        self.recovery_attempts = 0
        self.recovery_ids_attempted = 0
        self._remaining_recovery_budget = recovery.max_ids_per_run

    @property
    def recovery_budget_remaining(self) -> int:
        return self._remaining_recovery_budget

    async def recover_pending_gaps(self) -> RecoveryResult | None:
        """Recover pending gaps without exceeding this coordinator run's budget."""

        snapshot = self.pipeline.sequence_snapshot(self.instrument_id)
        if snapshot.missing_count == 0 or self._remaining_recovery_budget <= 0:
            return None

        self.recovery_attempts += 1
        self.last_recovery_result = None
        self.last_recovery_error = None

        # Reserve the remaining budget before awaiting the recovery operation.
        # If the API fails midway, conservatively keep the reservation consumed:
        # the coordinator cannot know how many IDs the failed operation queried.
        reserved_budget = self._remaining_recovery_budget
        self._remaining_recovery_budget = 0

        try:
            result = await self.recovery.recover_missing(
                self.instrument_id,
                max_ids=reserved_budget,
            )
        except Exception as exc:
            self.last_recovery_error = f"{type(exc).__name__}: {exc}"
            logger.exception(
                "Historical recovery failed for %s; live ingestion will continue.",
                self.instrument_id,
            )
            return None

        self.last_recovery_result = result
        self.recovery_ids_attempted += result.attempted_ids
        self._remaining_recovery_budget = max(
            0, reserved_budget - result.attempted_ids
        )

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
            self._remaining_recovery_budget,
        )
        return result

    async def run(self, on_event: EventCallback | None = None) -> None:
        """Run the provider stream until it ends or the task is cancelled."""

        if not self.pipeline.is_running:
            raise RuntimeError("The market-data pipeline must be started first.")

        await self.recover_pending_gaps()
        last_reconnect_count = self.provider.connection_metrics.reconnects

        async for event in self.provider.stream_trades(self.recovery.symbol):
            await self.pipeline.publish(event)

            if on_event is not None:
                callback_result = on_event(event)
                if inspect.isawaitable(callback_result):
                    await callback_result

            current_reconnect_count = self.provider.connection_metrics.reconnects
            if current_reconnect_count > last_reconnect_count:
                last_reconnect_count = current_reconnect_count
                await self.pipeline.wait_until_idle()
                if event.instrument_id.strip().upper() == self.instrument_id:
                    await self.recover_pending_gaps()

        await self.pipeline.wait_until_idle()
