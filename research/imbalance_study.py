"""Does one-minute order flow imbalance predict the next minute's return?

Rules fixed before looking at results:
* The signal is the imbalance of bar t, known only when bar t has closed.
* A trade enters at the open of bar t+1 and exits at its close.
* Threshold and direction are chosen on development data only.
* Positions are hypothetical long or short, one unit, no compounding.
"""

from __future__ import annotations

import csv
import math
from datetime import datetime, timezone
from pathlib import Path

THRESHOLDS = (0.0, 0.2, 0.4, 0.6, 0.8)
MINIMUM_TRADES = 100
TEST_START = int(datetime(2026, 12, 19, tzinfo=timezone.utc).timestamp())

# Assumed costs per side in basis points. Check your own fee tier.
FEE_BPS = 10.0
SLIPPAGE_BPS = 1.0
ROUND_TRIP_COST_BPS = 2 * (FEE_BPS + SLIPPAGE_BPS)


def load_bars(path: Path) -> list[dict]:
    with open(path, newline="") as handle:
        return [
            {
                "time": int(row["minute_utc_epoch_s"]),
                "open": float(row["open"]),
                "close": float(row["close"]),
                "imbalance": float(row["imbalance"]),
            }
            for row in csv.DictReader(handle)
        ]


def split(bars: list[dict]) -> tuple[list[dict], list[dict]]:
    return (
        [bar for bar in bars if bar["time"] < TEST_START],
        [bar for bar in bars if bar["time"] >= TEST_START],
    )


def pairs(bars: list[dict]) -> list[tuple[float, float]]:
    """(imbalance of bar t, return in bps of bar t+1) for adjacent minutes."""
    return [
        (now["imbalance"], (after["close"] / after["open"] - 1) * 10_000)
        for now, after in zip(bars, bars[1:])
        if after["time"] - now["time"] == 60
    ]


def correlation(data: list[tuple[float, float]]) -> float:
    n = len(data)
    mean_x = sum(x for x, _ in data) / n
    mean_y = sum(y for _, y in data) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in data)
    var_x = sum((x - mean_x) ** 2 for x, _ in data)
    var_y = sum((y - mean_y) ** 2 for _, y in data)
    return cov / math.sqrt(var_x * var_y) if var_x and var_y else 0.0


def evaluate(bars: list[dict], threshold: float, direction: int) -> dict:
    """direction +1 follows the imbalance, -1 trades against it."""
    returns = [
        direction * math.copysign(1.0, x) * y
        for x, y in pairs(bars)
        if x != 0 and abs(x) >= threshold
    ]
    n = len(returns)
    if n == 0:
        return {"trades": 0, "gross_bps": 0.0, "net_bps": 0.0,
                "t_stat": 0.0, "hit_rate": 0.0}
    mean = sum(returns) / n
    variance = sum((r - mean) ** 2 for r in returns) / (n - 1) if n > 1 else 0.0
    return {
        "trades": n,
        "gross_bps": mean,
        "net_bps": mean - ROUND_TRIP_COST_BPS,
        "t_stat": mean / math.sqrt(variance / n) if variance else 0.0,
        "hit_rate": sum(r > 0 for r in returns) / n,
    }


def choose(development: list[dict]) -> tuple[float, int]:
    """Pick the threshold and direction with the best gross mean return."""
    candidates = [
        (result["gross_bps"], threshold, direction)
        for threshold in THRESHOLDS
        for direction in (1, -1)
        if (result := evaluate(development, threshold, direction))["trades"]
        >= MINIMUM_TRADES
    ]
    if not candidates:
        raise ValueError("Not enough development trades.")
    _, threshold, direction = max(candidates)
    return threshold, direction
