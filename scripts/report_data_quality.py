"""Print a data-quality report for the stored trades."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.quality.trade_report import DELAYED_ARRIVAL_SECONDS, analyze_trades

LARGEST_GAPS_SHOWN = 5


def main() -> None:
    database_path = (
        Path(sys.argv[1]) if len(sys.argv) > 1
        else PROJECT_ROOT / "data" / "market_data.db"
    )
    reports = analyze_trades(database_path)
    print(f"DATA QUALITY REPORT: {database_path}")
    if not reports:
        print("No trades stored.")

    for report in reports:
        print(f"\n{report.instrument_id} ({report.venue})")
        print(f"Stored rows:                {report.rows:,}")
        print(f"First / last ID:            {report.first_id} / {report.last_id}")
        print(f"Missing IDs:                {report.missing_ids:,}")
        print(f"Gap ranges:                 {len(report.gaps):,}")
        if report.completeness is not None:
            print(f"Completeness in ID span:    {report.completeness:.4%}")
        print(f"Non-numeric IDs:            {report.non_numeric_ids:,}")
        print(f"Repeated numeric IDs:       {report.repeated_numeric_ids:,}")
        print(f"Invalid prices:             {report.invalid_prices:,}")
        print(f"Invalid quantities:         {report.invalid_quantities:,}")
        print(f"Invalid timestamps:         {report.invalid_timestamps:,}")
        print(f"Exchange time regressions:  {report.timestamp_regressions:,}")
        print(f"Received before exchange:   {report.received_before_exchange:,}")
        print(
            f"Received >{DELAYED_ARRIVAL_SECONDS}s late:        "
            f"{report.delayed_arrivals:,}"
        )
        for source, count in sorted(report.sources.items()):
            print(f"Rows from {source + ':':<18}{count:,}")
        largest = sorted(report.gaps, key=lambda gap: gap[0] - gap[1])
        for start, end in largest[:LARGEST_GAPS_SHOWN]:
            print(f"  gap {start} to {end}: {end - start + 1:,} IDs")


if __name__ == "__main__":
    main()
