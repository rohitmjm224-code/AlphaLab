
import pandas as pd

from python.analytics.data_validation import validate_price_data


def main():
    input_path = "data/samples/btc_sample.csv"
    output_path = "data/samples/btc_validated.csv"

    print("\nALPHALAB - DAY 2")
    print("=" * 60)

    print("\nLoading market data...")

    data = pd.read_csv(input_path)

    print(f"Loaded {len(data)} rows.")

    print("\nValidating market data...")

    validated_data = validate_price_data(data)

    print("Data validation successful!")

    print("\nValidated Market Data:")
    print(validated_data.to_string(index=False))

    validated_data.to_csv(output_path, index=False)

    print(f"\nValidated dataset saved to: {output_path}")
    print("\nAll validation checks passed!")


if __name__ == "__main__":
    main()
