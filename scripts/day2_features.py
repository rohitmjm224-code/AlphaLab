
import pandas as pd

from python.features.technical import engineer_features


def main():
    input_path = "data/samples/btc_validated.csv"
    output_path = "data/samples/btc_features.csv"

    print("\nALPHALAB - DAY 2 FEATURE ENGINEERING")
    print("=" * 65)

    print("\nLoading validated market data...")

    data = pd.read_csv(input_path, parse_dates=["date"])

    print(f"Loaded {len(data)} observations.")

    print("\nGenerating technical features...")

    features = engineer_features(data)

    print("\nGenerated features:")
    for column in features.columns:
        if column not in ["date", "close"]:
            print(f"- {column}")

    print("\nFeature Data:")
    print(features.to_string(index=False))

    features.to_csv(output_path, index=False)

    print(f"\nFeature dataset saved to: {output_path}")

    print("\nFeature engineering completed successfully!")


if __name__ == "__main__":
    main()
