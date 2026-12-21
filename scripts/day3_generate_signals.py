"""Generate and save AlphaLab technical trading signals."""

from pathlib import Path

import pandas as pd

from python.signals.technical_signals import generate_signals


ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = ROOT_DIR / "data" / "samples" / "btc_historical.csv"
OUTPUT_FILE = ROOT_DIR / "data" / "samples" / "btc_signals.csv"


def main():
    print("\nALPHALAB - TECHNICAL SIGNAL GENERATION")
    print("=" * 65)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Historical data not found: {INPUT_FILE}\n"
            "Run: python -m scripts.download_market_data"
        )

    print(f"\nReading data: {INPUT_FILE}")

    market_data = pd.read_csv(INPUT_FILE, parse_dates=["date"])

    print(f"Historical observations: {len(market_data)}")

    signals = generate_signals(
        market_data,
        fast_window=10,
        slow_window=30,
        momentum_window=20,
    )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    signals.to_csv(OUTPUT_FILE, index=False)

    print("\nSignal generation successful!")
    print("\nLatest observations:")

    display_columns = [
        "date",
        "close",
        "fast_ma",
        "slow_ma",
        "momentum",
        "ma_signal",
        "momentum_signal",
        "ma_position",
        "momentum_position",
    ]

    print(signals[display_columns].tail(10).to_string(index=False))

    print("\nPosition summary:")

    print(
        f"Moving-average strategy: "
        f"{int(signals['ma_position'].sum())} long days"
    )

    print(
        f"Momentum strategy: "
        f"{int(signals['momentum_position'].sum())} long days"
    )

    print(f"\nOutput saved to: {OUTPUT_FILE.relative_to(ROOT_DIR)}")
    print("\nTechnical signal generation completed!")


if __name__ == "__main__":
    main()