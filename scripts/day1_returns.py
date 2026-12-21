
import pandas as pd

from python.analytics.returns import calculate_returns


# Load sample market data
data = pd.read_csv(
    "data/samples/btc_sample.csv",
    parse_dates=["date"]
)

# Calculate returns
results = calculate_returns(data["close"])

# Display results
print("\nALPHALAB - DAY 1")
print("=" * 50)

print("\nMarket Data:")
print(data)

print("\nCalculated Returns:")
print(results)

# Save results
results.to_csv(
    "data/samples/day1_returns_output.csv",
    index=False
)

print("\nResults saved successfully!")
