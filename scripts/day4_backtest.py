
"""Run AlphaLab strategies against historical BTC-USD data."""

from pathlib import Path

import pandas as pd

from python.backtesting.engine import run_backtest


ROOT_DIR = Path(__file__).resolve().parent.parent

INPUT_FILE = ROOT_DIR / "data" / "samples" / "btc_signals.csv"
OUTPUT_DIR = ROOT_DIR / "data" / "samples"


def print_strategy_summary(name, result, position_column):
    final_equity = result["strategy_equity"].iloc[-1]
    total_return = (final_equity - 1.0) * 100

    buy_hold_equity = result["buy_hold_equity"].iloc[-1]
    buy_hold_return = (buy_hold_equity - 1.0) * 100

    total_cost = result["transaction_cost"].sum()
    active_days = int(result[position_column].sum())
    trade_events = int(result["turnover"].sum())

    print(f"\n{name}")
    print("-" * 55)
    print(f"Strategy total return:  {total_return:>10.2f}%")
    print(f"Buy-and-hold return:    {buy_hold_return:>10.2f}%")
    print(f"Final strategy equity:  {final_equity:>10.4f}")
    print(f"Active long days:       {active_days:>10}")
    print(f"Total turnover:         {trade_events:>10.2f}")
    print(f"Total trading costs:    {total_cost:>10.4f}")


def main():
    print("\nALPHALAB - HISTORICAL STRATEGY BACKTEST")
    print("=" * 65)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Signal data not found: {INPUT_FILE}\n"
            "Run: python -m scripts.day3_generate_signals"
        )

    data = pd.read_csv(INPUT_FILE, parse_dates=["date"])

    print(f"\nInput observations: {len(data)}")
    print(f"First date: {data['date'].min()}")
    print(f"Last date: {data['date'].max()}")

    fee_bps = 10.0
    slippage_bps = 5.0

    print(f"\nAssumed fee: {fee_bps} basis points per turnover unit")
    print(f"Assumed slippage: {slippage_bps} basis points per turnover unit")

    strategies = {
        "Moving Average Strategy": "ma_position",
        "Momentum Strategy": "momentum_position",
    }

    for strategy_name, position_column in strategies.items():
        result = run_backtest(
            data,
            position_column=position_column,
            fee_bps=fee_bps,
            slippage_bps=slippage_bps,
        )

        output_file = (
            OUTPUT_DIR
            / f"btc_{position_column.replace('_position', '')}_backtest.csv"
        )

        result.to_csv(output_file, index=False)

        print_strategy_summary(
            strategy_name,
            result,
            position_column,
        )

        print(f"Saved: {output_file.relative_to(ROOT_DIR)}")

    print("\nBacktesting completed successfully!")


if __name__ == "__main__":
    main()
