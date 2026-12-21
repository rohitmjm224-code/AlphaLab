
"""Generate AlphaLab performance and risk comparison."""

from pathlib import Path

import pandas as pd

from python.analytics.performance import calculate_performance_metrics


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data" / "samples"

STRATEGIES = {
    "Moving Average": ("btc_ma_backtest.csv", "ma_position"),
    "Momentum": ("btc_momentum_backtest.csv", "momentum_position"),
}


def main():
    print("\nALPHALAB - PERFORMANCE AND RISK ANALYTICS")
    print("=" * 65)

    results = []

    for strategy_name, (filename, position_column) in STRATEGIES.items():
        input_file = DATA_DIR / filename

        if not input_file.exists():
            raise FileNotFoundError(
                f"Backtest file not found: {input_file}\n"
                "Run: python -m scripts.day4_backtest"
            )

        backtest = pd.read_csv(input_file, parse_dates=["date"])

        metrics = calculate_performance_metrics(
            backtest,
            position_column=position_column,
            periods_per_year=365,
            risk_free_rate=0.0,
        )

        metrics["strategy"] = strategy_name
        results.append(metrics)

    report = pd.DataFrame(results)

    percentage_columns = [
        "strategy_cagr",
        "benchmark_cagr",
        "strategy_annualized_volatility",
        "benchmark_annualized_volatility",
        "strategy_max_drawdown",
        "benchmark_max_drawdown",
        "win_rate",
        "market_exposure",
    ]

    print("\nSTRATEGY PERFORMANCE COMPARISON")
    print("-" * 65)

    for _, row in report.iterrows():
        print(f"\n{row['strategy']}")
        print("-" * 40)

        for column in percentage_columns:
            label = column.replace("_", " ").title()
            print(f"{label:<38}: {row[column] * 100:>8.2f}%")

        print(
            f"{'Strategy Sharpe Ratio':<38}: "
            f"{row['strategy_sharpe_ratio']:>8.3f}"
        )

        print(
            f"{'Benchmark Sharpe Ratio':<38}: "
            f"{row['benchmark_sharpe_ratio']:>8.3f}"
        )

        print(
            f"{'Strategy Calmar Ratio':<38}: "
            f"{row['strategy_calmar_ratio']:>8.3f}"
        )

        print(
            f"{'Benchmark Calmar Ratio':<38}: "
            f"{row['benchmark_calmar_ratio']:>8.3f}"
        )

        print(f"{'Active Days':<38}: {row['active_days']:>8.0f}")
        print(f"{'Total Turnover':<38}: {row['total_turnover']:>8.2f}")
        print(
            f"{'Total Transaction Cost':<38}: "
            f"{row['total_transaction_cost']:>8.4f}"
        )

    output_file = DATA_DIR / "btc_performance_report.csv"

    report.to_csv(output_file, index=False)

    print("\n" + "=" * 65)
    print("Performance analytics completed successfully!")
    print(f"Report saved to: {output_file.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    main()
