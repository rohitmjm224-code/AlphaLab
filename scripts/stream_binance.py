
"""Live Binance Spot trade-stream demonstration."""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add the AlphaLab project root to Python's import path.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from market_data.providers.binance import BinanceTradeStream


SYMBOL = "BTCUSDT"
DISPLAY_SYMBOL = "BTC/USDT"
STATS_INTERVAL_SECONDS = 5


async def main():
    provider = BinanceTradeStream(
        symbol_map={SYMBOL: DISPLAY_SYMBOL},
        reconnect_initial_delay=1.0,
        reconnect_max_delay=30.0,
    )

    total_trades = 0
    interval_trades = 0

    start_time = datetime.now(timezone.utc)
    last_stats_time = start_time

    print("=" * 90)
    print("AlphaLab 2.0 — Binance Live Market Data")
    print("=" * 90)
    print(f"Exchange: Binance Spot")
    print(f"Instrument: {DISPLAY_SYMBOL}")
    print("Connecting to live trade stream...")
    print("Press Ctrl+C to stop.\n")

    try:
        async for trade in provider.stream_trades(SYMBOL):
            total_trades += 1
            interval_trades += 1

            print(
                f"{trade.instrument_id:12} | "
                f"Price: {trade.price:>14} | "
                f"Qty: {trade.quantity:>12} | "
                f"Notional: {trade.notional:>16} | "
                f"Estimated delay: {trade.latency_ms:8.2f} ms"
            )

            now = datetime.now(timezone.utc)
            elapsed = (now - last_stats_time).total_seconds()

            if elapsed >= STATS_INTERVAL_SECONDS:
                throughput = interval_trades / elapsed
                runtime = (now - start_time).total_seconds()

                print("\n" + "-" * 90)
                print(
                    f"Statistics | Total trades: {total_trades} | "
                    f"Throughput: {throughput:.2f} trades/sec | "
                    f"Runtime: {runtime:.1f} sec"
                )
                print("-" * 90 + "\n")

                interval_trades = 0
                last_stats_time = now

    except asyncio.CancelledError:
        raise

    finally:
        print(f"\nTotal trades received: {total_trades}")
        print("AlphaLab market-data demonstration finished.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nStream stopped by user.")
