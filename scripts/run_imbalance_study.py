"""Run the study. The test period is only evaluated with --final."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from research import imbalance_study as study


def show(label: str, bars: list[dict], threshold: float, direction: int) -> None:
    result = study.evaluate(bars, threshold, direction)
    buy_and_hold = (bars[-1]["close"] / bars[0]["open"] - 1) * 100
    print(f"\n{label}")
    print(f"Trades:                {result['trades']:,}")
    print(f"Hit rate:              {result['hit_rate']:.2%}")
    print(f"Gross per trade:       {result['gross_bps']:.3f} bps")
    print(f"Net per trade:         {result['net_bps']:.3f} bps")
    print(f"t-statistic (gross):   {result['t_stat']:.2f}")
    print(f"Buy and hold:          {buy_and_hold:.2f}%")


def main() -> None:
    bars = study.load_bars(PROJECT_ROOT / "data" / "research" / "BTCUSDT_1m.csv")
    development, test = study.split(bars)
    print(f"Development bars: {len(development):,}  Test bars: {len(test):,}")
    print(f"Assumed round-trip cost: {study.ROUND_TRIP_COST_BPS} bps")
    print(
        "Development correlation with next-minute return: "
        f"{study.correlation(study.pairs(development)):.4f}"
    )
    threshold, direction = study.choose(development)
    rule = "follow" if direction == 1 else "fade"
    print(f"Chosen on development: {rule} imbalance, |imbalance| >= {threshold}")
    show("DEVELOPMENT (used for tuning)", development, threshold, direction)

    if "--final" in sys.argv:
        show("TEST (held out)", test, threshold, direction)


if __name__ == "__main__":
    main()
