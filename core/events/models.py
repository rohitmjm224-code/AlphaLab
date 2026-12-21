
"""Provider-independent financial market event models."""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def _to_positive_decimal(value: object, field_name: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f"{field_name} must be a valid number.") from None

    if not result.is_finite() or result <= 0:
        raise ValueError(f"{field_name} must be positive and finite.")

    return result


@dataclass(frozen=True, slots=True)
class TradeEvent:
    """A normalized executed trade from a market-data provider."""

    instrument_id: str
    venue: str
    price: Decimal
    quantity: Decimal
    trade_id: str
    exchange_timestamp: datetime
    received_timestamp: datetime
    buyer_is_maker: bool

    def __post_init__(self) -> None:
        if not isinstance(self.instrument_id, str) or not self.instrument_id.strip():
            raise ValueError("instrument_id must be a non-empty string.")

        if not isinstance(self.venue, str) or not self.venue.strip():
            raise ValueError("venue must be a non-empty string.")

        if not isinstance(self.trade_id, str) or not self.trade_id.strip():
            raise ValueError("trade_id must be a non-empty string.")

        if not isinstance(self.buyer_is_maker, bool):
            raise ValueError("buyer_is_maker must be a boolean.")

        for field_name in ("exchange_timestamp", "received_timestamp"):
            timestamp = getattr(self, field_name)

            if not isinstance(timestamp, datetime):
                raise ValueError(f"{field_name} must be a datetime.")

            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError(f"{field_name} must be timezone-aware.")

        object.__setattr__(
            self, "instrument_id", self.instrument_id.strip().upper()
        )
        object.__setattr__(self, "venue", self.venue.strip().upper())
        object.__setattr__(self, "trade_id", self.trade_id.strip())
        object.__setattr__(
            self, "price", _to_positive_decimal(self.price, "price")
        )
        object.__setattr__(
            self, "quantity", _to_positive_decimal(self.quantity, "quantity")
        )

    @property
    def notional(self) -> Decimal:
        """Return the trade's price multiplied by its quantity."""
        return self.price * self.quantity

    @property
    def exchange_time_utc(self) -> datetime:
        """Return the exchange timestamp converted to UTC."""
        return self.exchange_timestamp.astimezone(timezone.utc)

    @property
    def received_time_utc(self) -> datetime:
        """Return the local receipt timestamp converted to UTC."""
        return self.received_timestamp.astimezone(timezone.utc)

    @property
    def latency_ms(self) -> float:
        """Estimate receipt latency relative to exchange event time.

        This is a clock-dependent estimate, not a precise network latency
        measurement. It can be negative if the local clock is ahead.
        """
        difference = (
            self.received_timestamp.astimezone(timezone.utc)
            - self.exchange_timestamp.astimezone(timezone.utc)
        )
        return difference.total_seconds() * 1000
