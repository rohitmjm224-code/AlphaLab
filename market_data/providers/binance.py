
"""Binance public WebSocket trade-data adapter."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from websockets.asyncio.client import connect

from core.events.models import TradeEvent
from market_data.providers.base import (
    ConnectionMetrics,
    ConnectionMonitor,
    MarketDataProvider,
)


logger = logging.getLogger(__name__)


class BinanceTradeStream(MarketDataProvider):
    """Stream Binance spot trades and monitor connection health."""

    BASE_URL = "wss://stream.binance.com:9443/ws"

    def __init__(
        self,
        symbol_map: dict[str, str] | None = None,
        reconnect_initial_delay: float = 1.0,
        reconnect_max_delay: float = 30.0,
    ) -> None:
        if reconnect_initial_delay <= 0:
            raise ValueError("reconnect_initial_delay must be positive.")

        if reconnect_max_delay < reconnect_initial_delay:
            raise ValueError(
                "reconnect_max_delay must be >= reconnect_initial_delay."
            )

        self.symbol_map = {
            key.upper(): value.upper()
            for key, value in (symbol_map or {}).items()
        }

        self.reconnect_initial_delay = reconnect_initial_delay
        self.reconnect_max_delay = reconnect_max_delay
        self._connection_monitor = ConnectionMonitor()

    @property
    def connection_metrics(self) -> ConnectionMetrics:
        """Return the current WebSocket connection metrics."""
        return self._connection_monitor.metrics

    def build_stream_url(self, symbol: str) -> str:
        """Build the Binance raw trade-stream URL."""
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol must be a non-empty string.")

        normalized = symbol.strip().lower()

        if not normalized.isalnum():
            raise ValueError(
                "Binance stream symbols must contain only letters and digits."
            )

        return f"{self.BASE_URL}/{normalized}@trade"

    def normalize_symbol(self, exchange_symbol: str) -> str:
        """Map an exchange symbol to AlphaLab's instrument symbol."""
        normalized = exchange_symbol.strip().upper()
        return self.symbol_map.get(normalized, normalized)

    def parse_trade_message(
        self,
        message: str | bytes | dict[str, Any],
        received_timestamp: datetime | None = None,
    ) -> TradeEvent:
        """Convert a Binance trade message into a normalized event."""

        if isinstance(message, bytes):
            message = message.decode("utf-8")

        if isinstance(message, str):
            try:
                payload = json.loads(message)
            except json.JSONDecodeError:
                raise ValueError("Invalid JSON trade message.") from None
        else:
            payload = message

        if not isinstance(payload, dict):
            raise ValueError("Trade message must be a JSON object.")

        if payload.get("e") != "trade":
            raise ValueError("Message is not a Binance trade event.")

        received = received_timestamp or datetime.now(timezone.utc)

        if not isinstance(received, datetime):
            raise ValueError("received_timestamp must be a datetime.")

        if received.tzinfo is None or received.utcoffset() is None:
            raise ValueError(
                "received_timestamp must be timezone-aware."
            )

        try:
            exchange_symbol = str(payload["s"]).upper()
            symbol = self.normalize_symbol(exchange_symbol)

            exchange_timestamp = datetime.fromtimestamp(
                int(payload["T"]) / 1000,
                tz=timezone.utc,
            )

            buyer_is_maker = payload["m"]

            if not isinstance(buyer_is_maker, bool):
                raise ValueError("Invalid Binance maker flag.")

            return TradeEvent(
                instrument_id=f"BINANCE:{symbol}",
                venue="BINANCE",
                price=Decimal(str(payload["p"])),
                quantity=Decimal(str(payload["q"])),
                trade_id=str(payload["t"]),
                exchange_timestamp=exchange_timestamp,
                received_timestamp=received,
                buyer_is_maker=buyer_is_maker,
            )

        except (KeyError, TypeError, ValueError, ArithmeticError):
            raise ValueError(
                "Binance trade message is missing valid required fields."
            ) from None

    async def stream_trades(
        self,
        symbol: str,
    ) -> AsyncIterator[TradeEvent]:
        """Stream trades and reconnect after connection failures.

        Cancel the consuming asyncio task to stop the stream.
        """
        url = self.build_stream_url(symbol)
        delay = self.reconnect_initial_delay

        while True:
            connected = False
            self._connection_monitor.record_attempt()

            try:
                logger.info("Connecting to Binance stream: %s", url)

                async with connect(
                    url,
                    ping_interval=20,
                    ping_timeout=20,
                    close_timeout=10,
                ) as websocket:

                    self._connection_monitor.record_connected()
                    connected = True

                    logger.info(
                        "Connected to Binance stream: %s",
                        symbol,
                    )

                    delay = self.reconnect_initial_delay

                    async for raw_message in websocket:
                        try:
                            event = self.parse_trade_message(raw_message)
                        except (ValueError, UnicodeDecodeError):
                            logger.exception(
                                "Could not parse Binance trade message."
                            )
                            continue

                        yield event

                    reason = "WebSocket stream closed normally"
                    self._connection_monitor.record_disconnected(reason)
                    connected = False

                    logger.warning(
                        "Binance stream closed. Reconnecting: %s",
                        symbol,
                    )

            except asyncio.CancelledError:
                logger.info("Binance stream cancelled: %s", symbol)
                raise

            except Exception as exc:
                reason = f"{type(exc).__name__}: {exc}"

                if connected:
                    self._connection_monitor.record_disconnected(reason)
                    connected = False
                else:
                    self._connection_monitor.record_connection_failure(
                        reason
                    )

                logger.exception(
                    "Binance stream error for %s. Retrying in %.1f seconds.",
                    symbol,
                    delay,
                )

            finally:
                # Closing or cancelling the generator deliberately should
                # not be counted as an unexpected connection failure.
                if connected:
                    self._connection_monitor.record_stopped()

            await asyncio.sleep(delay)
            delay = min(delay * 2, self.reconnect_max_delay)
