
"""Abstract interfaces for market-data providers."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from core.events.models import TradeEvent


class MarketDataProvider(ABC):
    """Common interface for live trade-data providers."""

    @abstractmethod
    def stream_trades(
        self, symbol: str
    ) -> AsyncIterator[TradeEvent]:
        """Stream normalized trades for a provider-specific symbol."""
        raise NotImplementedError
