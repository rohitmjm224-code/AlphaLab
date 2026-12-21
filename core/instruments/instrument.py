
"""Validated, provider-independent financial instrument definitions."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re


class AssetClass(str, Enum):
    CRYPTO = "crypto"
    EQUITY = "equity"
    ETF = "etf"
    FX = "fx"
    INDEX = "index"
    FUTURE = "future"


def _positive_decimal(value: object, field_name: str) -> Decimal:
    """Convert a numeric value to a positive finite Decimal."""
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{field_name} must be a valid number.") from None

    if not result.is_finite() or result <= 0:
        raise ValueError(f"{field_name} must be positive and finite.")

    return result


def _validate_currency(value: str, field_name: str) -> str:
    """Validate and normalize a currency or currency-like code."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")

    normalized = value.strip().upper()

    if not re.fullmatch(r"[A-Z0-9]{3,10}", normalized):
        raise ValueError(
            f"{field_name} must contain 3 to 10 uppercase "
            "letters or digits."
        )

    return normalized


@dataclass(frozen=True, slots=True)
class Instrument:
    """Represents a tradable or reference financial instrument.

    Examples:
        BTC/USDT on BINANCE
        RELIANCE on NSE
        AAPL on NASDAQ
        EUR/USD on FX
    """

    symbol: str
    name: str
    asset_class: AssetClass
    venue: str
    quote_currency: str
    tick_size: Decimal
    lot_size: Decimal
    base_currency: str | None = None
    timezone: str = "UTC"
    is_active: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must be a non-empty string.")

        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string.")

        if not isinstance(self.asset_class, AssetClass):
            raise ValueError("asset_class must be an AssetClass value.")

        if not isinstance(self.venue, str) or not self.venue.strip():
            raise ValueError("venue must be a non-empty string.")

        if not isinstance(self.is_active, bool):
            raise ValueError("is_active must be a boolean.")

        symbol = self.symbol.strip().upper()
        venue = self.venue.strip().upper()

        if any(character.isspace() for character in symbol):
            raise ValueError("symbol cannot contain whitespace.")

        if any(character.isspace() for character in venue):
            raise ValueError("venue cannot contain whitespace.")

        quote_currency = _validate_currency(
            self.quote_currency, "quote_currency"
        )

        base_currency = self.base_currency
        if base_currency is not None:
            base_currency = _validate_currency(
                base_currency, "base_currency"
            )

        if self.asset_class in (AssetClass.CRYPTO, AssetClass.FX):
            if base_currency is None:
                raise ValueError(
                    "base_currency is required for crypto and FX instruments."
                )

            if base_currency == quote_currency:
                raise ValueError(
                    "base_currency and quote_currency must be different."
                )

        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, TypeError):
            raise ValueError(
                f"Unknown timezone: {self.timezone!r}"
            ) from None

        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "venue", venue)
        object.__setattr__(self, "quote_currency", quote_currency)
        object.__setattr__(self, "base_currency", base_currency)
        object.__setattr__(
            self, "tick_size", _positive_decimal(self.tick_size, "tick_size")
        )
        object.__setattr__(
            self, "lot_size", _positive_decimal(self.lot_size, "lot_size")
        )

    @property
    def instrument_id(self) -> str:
        """Return a stable identifier within the AlphaLab registry."""
        return f"{self.venue}:{self.symbol}"

    @property
    def is_currency_pair(self) -> bool:
        """Return whether this instrument represents a currency pair."""
        return self.asset_class in (AssetClass.CRYPTO, AssetClass.FX)
