
from python.analytics.market_data import download_market_data


def main():
    ticker = "BTC-USD"
    period = "2y"

    output_path = "data/samples/btc_historical.csv"

    print("\nALPHALAB - HISTORICAL MARKET DATA")
    print("=" * 65)

    print(f"\nTicker: {ticker}")
    print(f"Period: {period}")

    print("\nDownloading historical data from Yahoo Finance...")

    try:
        data = download_market_data(ticker, period)

        print("\nDownload and validation successful!")

        print(f"\nTotal observations: {len(data)}")
        print(f"First date: {data['date'].min()}")
        print(f"Last date: {data['date'].max()}")

        print("\nLatest market observations:")

        print(data.tail(10).to_string(index=False))

        data.to_csv(output_path, index=False)

        print(f"\nData saved to: {output_path}")

        print("\nHistorical data pipeline completed successfully!")

    except Exception as error:
        print("\nERROR: Historical data pipeline failed.")
        print(f"Reason: {error}")
        raise


if __name__ == "__main__":
    main()
