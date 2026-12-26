# AlphaLab
### Quantitative Research and Market Data Platform

AlphaLab is an educational Python project for collecting market data, checking its quality, and testing trading ideas honestly.

- **AlphaLab 1.0** studies daily BTC-USD data: features, signals, backtests, risk analytics and a Streamlit dashboard.
- **AlphaLab 2.0** adds trade-level infrastructure for Binance Spot BTCUSDT and an intraday research study. The two are not yet integrated.

> **Disclaimer:** This is not a live trading system or investment advice. Historical results do not guarantee future performance.

---

## Headline result (2.0)

**Does one-minute order flow imbalance predict BTCUSDT returns? Not in any tradable way in this sample.**

On 67 million trades (9 to 22 December 2026), the rule chosen on development data earned 0.05 basis points gross per trade on the held-out test, against an assumed round-trip cost of 22. The rule and code were committed before the test was run.

Full method and limitations: [`docs/imbalance_results.md`](docs/imbalance_results.md).

## Market data infrastructure (2.0)

- Asynchronous Binance WebSocket ingestion with reconnection monitoring.
- SQLite storage with exact decimal values, duplicate prevention and a `live` / `recovery` / `unknown` source label.
- Trade ID gap detection, rebuilt from storage on restart.
- Bounded historical recovery with separate startup and reconnect budgets, and rate-limit handling.
- Up to three attempts per event with exponential backoff, then a dead-letter record written to a JSON Lines file beside the database.
- Live statistics that count each trade once.
- Read-only data quality report.

```text
Binance WebSocket -> queue -> SQLite -> statistics
                       |         ^
                  gap tracker    |
                       +--> historical recovery (REST)

Binance public files -> one-minute bars -> imbalance study
```

Verification record: [`docs/day8_status.md`](docs/day8_status.md).

### Known limitations

- Not production ready and not lossless. Dead-lettered events are recorded on disk but not replayed.
- A dead-lettered trade shows as a gap once a later trade is saved, but is not fetched again until the next startup backfill.
- An event interrupted by worker cancellation is requeued in memory only, so it is lost if the process exits.
- Duplicate detection keeps every trade ID in memory, so memory grows with run time.
- Budgeted recovery suits short outages. It cannot clear a multi-million-ID backlog.
- Recovery passes over IDs that Binance does not return. They stay listed as missing and are requested again in later runs.
- Recovery pauses reading from the live stream.
- Rate-limit handling is unit tested only.

## Research platform (1.0)

- Historical OHLCV download through yfinance, with validation checks.
- Returns, moving averages, momentum and rolling volatility.
- Moving average crossover (10/30) and momentum (20) signals, long or cash, lagged one observation.
- Backtests with 10 basis points fees and 5 basis points slippage.
- CAGR, volatility, Sharpe ratio, maximum drawdown and Calmar ratio.
- Streamlit dashboard.

### Out-of-sample results

730 daily observations: 510 for development, 220 for testing (15 May to 21 December 2026).

| Metric | Moving Average | Momentum |
|---|---:|---:|
| CAGR | -11.57% | +20.70% |
| Annualized volatility | 19.75% | 22.67% |
| Sharpe ratio | -0.512 | +0.951 |
| Maximum drawdown | 11.73% | 6.64% |
| Calmar ratio | -0.986 | +3.120 |
| Market exposure | 37.27% | 35.00% |

Buy and hold had an annualized CAGR of -61.13% over the same period.

This is one asset over a short period. It is **not** evidence of a persistent or statistically significant edge. See [`docs/RESEARCH_METHODOLOGY.md`](docs/RESEARCH_METHODOLOGY.md).

## Repository structure

```text
core/          instruments, events, storage, data quality (2.0)
market_data/   Binance provider and historical recovery (2.0)
data_layer/    common bar dataset and loaders (3.0)
prediction/    model features and targets (3.0)
strategy/      prediction backtest (3.0)
research/      one-minute bars and imbalance study (2.0)
python/        analytics, features, signals, backtesting (1.0)
dashboard/     Streamlit app (1.0)
scripts/       command-line entry points
tests/         automated tests
docs/          methodology, results and verification records
```

## Installation

Python 3.12.

```bash
git clone https://github.com/rohitmjm224-code/AlphaLab.git
cd AlphaLab
python3.12 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

## Usage

### Live ingestion

```bash
python scripts/stream_binance_to_storage.py
```

Historical recovery needs a Binance API key in the `BINANCE_API_KEY` environment variable. No trading permission is required. Never commit the key.

### Data quality report

```bash
python scripts/report_data_quality.py
```

### Imbalance study

Download daily BTCUSDT trade files and their `.CHECKSUM` files from `data.binance.vision` into `data/public`, then:

```bash
python scripts/build_bars.py
python scripts/run_imbalance_study.py --final
```

The bar builder uses every file in that folder. The study splits at 19 December 2026, so reproducing the published figures needs exactly the files for 9 to 22 December.

### A year of hourly bars

```bash
python scripts/download_klines.py
```

Saves verified hourly BTCUSDT bars for December 2025 to November 2026 to `data/research/BTCUSDT_1h.csv`.

### AlphaLab 1.0

```bash
python -m scripts.download_market_data
python -m scripts.day3_generate_signals
python -m scripts.day4_backtest
python -m scripts.day5_performance
python -m scripts.day7_out_of_sample
streamlit run dashboard/app.py
```

## Testing

```bash
python -m pytest -q
```

Latest verified result: 416 passed.

## Future work

- Shorter horizons and order book data, tested on new dates.
- Walk-forward validation and significance testing that accounts for dependence.
- Bulk backfill of the local database.
- Multiple symbols.
- Connecting the 1.0 research tools to 2.0 data.
