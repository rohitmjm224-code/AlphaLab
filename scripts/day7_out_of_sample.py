
from pathlib import Path

import pandas as pd

from python.backtesting.engine import run_backtest
from python.analytics.performance import calculate_performance_metrics


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "samples"

SIGNALS_FILE = DATA_DIR / "btc_signals.csv"
OUTPUT_FILE = DATA_DIR / "btc_out_of_sample_report.csv"

TRAIN_FRACTION = 0.70
FEE_BPS = 10.0
SLIPPAGE_BPS = 5.0
PERIODS_PER_YEAR = 365


def main():
    print("=" * 65)
    print("ALPHALAB - OUT-OF-SAMPLE STRATEGY EVALUATION")
    print("=" * 65)

    if not SIGNALS_FILE.exists():
        raise FileNotFoundError(
            f"Signal data not found: {SIGNALS_FILE}"
        )

    data = pd.read_csv(SIGNALS_FILE)

    required_columns = [
        "date",
        "close",
        "ma_position",
        "momentum_position",
    ]

    missing = [
        column for column in required_columns
        if column not in data.columns
    ]

    if missing:
        raise ValueError(
            f"Signal dataset is missing columns: {missing}"
        )

    data["date"] = pd.to_datetime(data["date"], errors="raise")
    data = data.sort_values("date").reset_index(drop=True)

    if data["date"].duplicated().any():
        raise ValueError("Signal dataset contains duplicate dates.")

    if len(data) < 20:
        raise ValueError(
            "At least 20 observations are required for this evaluation."
        )

    split_index = int(len(data) * TRAIN_FRACTION)

    if split_index < 2 or len(data) - split_index < 2:
        raise ValueError("Insufficient observations in train/test split.")

    test_start_date = data.iloc[split_index]["date"]

    # Keep the final pre-test observation so that the first test-day
    # return can be calculated against the preceding close.
    test_input = data.iloc[split_index - 1:].copy()

    print(f"Total observations: {len(data)}")
    print(f"Development observations: {split_index}")
    print(f"Test observations: {len(data) - split_index}")
    print(f"Test period starts: {test_start_date.date()}")
    print(f"Fee: {FEE_BPS} basis points")
    print(f"Slippage: {SLIPPAGE_BPS} basis points")
    print()

    strategies = {
        "Moving Average": "ma_position",
        "Momentum": "momentum_position",
    }

    report_rows = []

    for strategy_name, position_column in strategies.items():
        full_test_backtest = run_backtest(
            test_input,
            position_column=position_column,
            fee_bps=FEE_BPS,
            slippage_bps=SLIPPAGE_BPS,
        )

        # Exclude the warm-up observation from test-period metrics.
        test_backtest = full_test_backtest[
            full_test_backtest["date"] >= test_start_date
        ].copy()

        if len(test_backtest) < 2:
            raise ValueError(
                f"Not enough test observations for {strategy_name}."
            )

        metrics = calculate_performance_metrics(
            test_backtest,
            position_column=position_column,
            periods_per_year=PERIODS_PER_YEAR,
        )

        report_row = {
            "strategy": strategy_name,
            "test_start": test_backtest["date"].min(),
            "test_end": test_backtest["date"].max(),
            "test_observations": len(test_backtest),
        }

        report_row.update(metrics)
        report_rows.append(report_row)

        print(f"{strategy_name}")
        print("-" * 45)

        for metric_name, metric_value in metrics.items():
            if isinstance(metric_value, (int, float)):
                print(f"{metric_name:35s}: {metric_value: .6f}")
            else:
                print(f"{metric_name:35s}: {metric_value}")

        print()

    report = pd.DataFrame(report_rows)
    report.to_csv(OUTPUT_FILE, index=False)

    print("=" * 65)
    print("OUT-OF-SAMPLE EVALUATION COMPLETED")
    print(f"Report saved to: {OUTPUT_FILE.relative_to(PROJECT_ROOT)}")
    print("=" * 65)


if __name__ == "__main__":
    main()
