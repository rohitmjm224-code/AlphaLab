
import pandas as pd

from python.analytics.returns import calculate_returns


def main():
    data = pd.read_csv(
        "data/samples/btc_sample.csv",
        parse_dates=["date"]
    )

    results = calculate_returns(data["close"])

    # Preserve dates alongside calculated returns.
    output = pd.concat(
        [data[["date", "close"]], results],
        axis=1
    )

    print("\nALPHALAB - DAY 1")
    print("=" * 60)

    print("\nMarket Data and Returns:")
    print(output.to_string(index=False))

    output.to_csv(
        "data/samples/day1_returns_output.csv",
        index=False
    )

    print("\nResults saved successfully!")


if __name__ == "__main__":
    main()
