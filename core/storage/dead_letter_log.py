"""Append-only JSON Lines record of events that could not be processed.

Kept apart from the trade database so that it can still be written when the
database cannot. A record may appear twice if a worker is cancelled while
writing it and the event then fails again.
"""

from __future__ import annotations

import json
import os
from datetime import timezone
from pathlib import Path
from threading import Lock

from core.events.models import TradeEvent


class DeadLetterLog:
    """Write one durable JSON line for each failed event."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = Lock()

    def append(
        self,
        event: TradeEvent,
        *,
        source: str,
        attempts: int,
        error_type: str,
        error_message: str,
    ) -> None:
        """Append a record and force it to disk before returning."""

        line = json.dumps(
            {
                "instrument_id": event.instrument_id,
                "venue": event.venue,
                "trade_id": event.trade_id,
                "price": str(event.price),
                "quantity": str(event.quantity),
                "exchange_timestamp": event.exchange_timestamp.astimezone(
                    timezone.utc
                ).isoformat(),
                "received_timestamp": event.received_timestamp.astimezone(
                    timezone.utc
                ).isoformat(),
                "buyer_is_maker": event.buyer_is_maker,
                "source": source,
                "attempts": attempts,
                "error_type": error_type,
                "error_message": error_message,
            }
        )

        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a+b") as handle:
                # A crash can leave a partial last line. Start on a new one so
                # that it cannot corrupt this record.
                if handle.seek(0, os.SEEK_END):
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        handle.write(b"\n")
                handle.write(line.encode("utf-8") + b"\n")
                handle.flush()
                os.fsync(handle.fileno())
