"""Build one-minute bars from all daily trade files in data/public."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from research.bars import COLUMNS, build_bars, verify_checksum


def main() -> None:
    files = sorted((PROJECT_ROOT / "data" / "public").glob("BTCUSDT-trades-*.zip"))
    if not files:
        raise SystemExit("No trade files found in data/public.")
    for path in files:
        verify_checksum(path)
        print(f"checksum OK: {path.name}")

    bars, stats = build_bars(files)
    output = PROJECT_ROOT / "data" / "research" / "BTCUSDT_1m.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(COLUMNS)
        writer.writerows(bars)

    print(f"Files: {len(files)}")
    for key, value in stats.items():
        print(f"{key}: {value:,}")
    print(f"Saved: {output}")


if __name__ == "__main__":
    main()
