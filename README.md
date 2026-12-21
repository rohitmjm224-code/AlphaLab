# AlphaLab
### Quantitative Trading Signal Research Platform

AlphaLab is an educational quantitative research platform built in Python to study historical market data, engineer trading features, generate systematic trading signals, backtest strategies with transaction costs, and evaluate risk-adjusted performance.

The project brings together quantitative finance concepts, data engineering, backtesting, risk analytics, automated testing, and interactive visualization in one reproducible research workflow.

> **Disclaimer:** AlphaLab is an educational research project, not a live trading system or investment recommendation. Historical results do not guarantee future performance.

---

## Project Overview

| Component | Implementation |
|---|---|
| Primary asset | Bitcoin (BTC-USD) |
| Market data frequency | Daily |
| Historical observations | 730 |
| Programming language | Python 3.12 |
| Data processing | Pandas, NumPy |
| Market data | Yahoo Finance via yfinance |
| Visualization | Streamlit |
| Backtesting | Custom Python engine |
| Testing | Pytest |
| Dashboard | Interactive research dashboard |

## Key Features

- **Market data ingestion:** Download historical OHLCV market data.
- **Data validation:** Check missing values, duplicate dates, invalid prices, and OHLC consistency.
- **Feature engineering:** Calculate returns, moving averages, exponential moving averages, momentum, and rolling volatility.
- **Trading signals:** Generate moving-average crossover and momentum signals.
- **Backtesting engine:** Simulate long-or-cash strategies using historical returns.
- **Transaction costs:** Include configurable fees and slippage.
- **Risk analytics:** Calculate CAGR, annualized volatility, Sharpe ratio, maximum drawdown, and Calmar ratio.
- **Out-of-sample evaluation:** Evaluate strategies on a later chronological test period.
- **Interactive dashboard:** Explore strategy performance, equity curves, drawdowns, signals, and backtest data.
- **Automated testing:** Verify core modules with Pytest.

## Architecture

```text
                    AlphaLab
                       |
          +------------+------------+
          |                         |
     Market Data              Research Data
          |                         |
    Data Download             Data Validation
          |                         |
          +------------+------------+
                       |
                Feature Engineering
                       |
                Signal Generation
                       |
                 Backtesting
                       |
              Performance Analytics
                       |
          +------------+------------+
          |                         |
    Research Reports          Streamlit Dashboard
          |                         |
          +------------+------------+
                       |
                Research Results
```

## Repository Structure

```text
AlphaLab/
│
├── dashboard/
│   └── app.py
│
├── data/
│   └── samples/
│       ├── btc_sample.csv
│       ├── btc_historical.csv
│       ├── btc_features.csv
│       ├── btc_signals.csv
│       ├── btc_ma_backtest.csv
│       ├── btc_momentum_backtest.csv
│       ├── btc_performance_report.csv
│       └── btc_out_of_sample_report.csv
│
├── docs/
│   └── RESEARCH_METHODOLOGY.md
│
├── python/
│   ├── analytics/
│   │   ├── returns.py
│   │   ├── data_validation.py
│   │   ├── market_data.py
│   │   └── performance.py
│   │
│   ├── features/
│   │   └── technical.py
│   │
│   ├── signals/
│   │   └── technical_signals.py
│   │
│   └── backtesting/
│       └── engine.py
│
├── scripts/
│   ├── download_market_data.py
│   ├── day1_returns.py
│   ├── day2_validate_data.py
│   ├── day2_features.py
│   ├── day3_generate_signals.py
│   ├── day4_backtest.py
│   ├── day5_performance.py
│   └── day7_out_of_sample.py
│
├── tests/
│   ├── test_returns.py
│   ├── test_data_validation.py
│   ├── test_features.py
│   ├── test_market_data.py
│   ├── test_signals.py
│   ├── test_backtest.py
│   └── test_performance.py
│
├── research/
├── benchmarks/
├── requirements.txt
├── .gitignore
└── README.md
```

## Technology Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Core implementation |
| Pandas | Financial time-series processing |
| NumPy | Numerical calculations |
| SciPy | Scientific computing |
| Statsmodels | Statistical analysis |
| Matplotlib | Visualization |
| yfinance | Historical market data |
| Streamlit | Interactive dashboard |
| Pytest | Automated testing |

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/AlphaLab.git
cd AlphaLab
```

Replace `YOUR_USERNAME` with your GitHub username.

### 2. Create a virtual environment

```bash
python3.12 -m venv .venv
```

### 3. Activate the environment

macOS / Linux:

```bash
source .venv/bin/activate
```

Windows:

```bash
.venv\Scripts\activate
```

### 4. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Running AlphaLab

### Download historical market data

```bash
python -m scripts.download_market_data
```

### Generate trading signals

```bash
python -m scripts.day3_generate_signals
```

### Run backtests

```bash
python -m scripts.day4_backtest
```

### Generate performance analytics

```bash
python -m scripts.day5_performance
```

### Run out-of-sample evaluation

```bash
python -m scripts.day7_out_of_sample
```

### Launch the dashboard

```bash
streamlit run dashboard/app.py
```

Open the local URL displayed in the terminal, normally:

```text
http://localhost:8501
```

## Backtesting Methodology

AlphaLab currently implements two systematic strategies.

### 1. Moving Average Crossover

- Fast moving average: 10 observations.
- Slow moving average: 30 observations.
- Long position when the fast average exceeds the slow average.
- Cash otherwise.

### 2. Momentum Strategy

- Momentum window: 20 observations.
- Long position when momentum is positive.
- Cash otherwise.

### Execution assumptions

| Parameter | Value |
|---|---:|
| Fee | 10 basis points |
| Slippage | 5 basis points |
| Total assumed cost | 15 basis points |
| Benchmark | Buy and Hold |
| Position types | Long / Cash |

Signals are lagged by one observation to avoid applying a signal to the same day's return from which it was calculated.

These are simplified daily backtesting assumptions. Intraday execution, market impact, liquidity constraints, and live order routing are not modeled.

## Historical Research Results

### Out-of-sample evaluation

The current evaluation uses a chronological split of 730 observations:

- Development period: 510 observations.
- Test period: 220 observations.
- Test period: 15 May 2026 – 21 December 2026.

| Metric | Moving Average | Momentum |
|---|---:|---:|
| CAGR | -11.57% | +20.70% |
| Annualized volatility | 19.75% | 22.67% |
| Sharpe ratio | -0.512 | +0.951 |
| Maximum drawdown | 11.73% | 6.64% |
| Calmar ratio | -0.986 | +3.120 |
| Market exposure | 37.27% | 35.00% |

The buy-and-hold benchmark had an annualized CAGR of -61.13% during this test period.

**Interpretation:** Momentum performed better than Moving Average and buy-and-hold in this particular historical test period. This is an experimental result, not evidence of a persistent or statistically significant trading edge.

The test period is relatively short and covers only one asset. Parameter selection, transaction-cost assumptions, and market conditions can materially affect the results.

For full assumptions and limitations, see `docs/RESEARCH_METHODOLOGY.md`.

## Testing

Run the complete automated test suite:

```bash
python -m pytest tests/ -v
```

Latest verified result:

```text
74 passed in 0.56s
```

The tests cover:

- Financial return calculations
- Data validation
- Feature engineering
- Historical market-data handling
- Signal generation and signal timing
- Backtesting and transaction costs
- Performance and risk analytics

## Future Improvements

- Multi-asset strategy research
- Walk-forward validation
- Parameter sensitivity analysis
- Statistical significance testing
- More realistic execution and market-impact models
- Portfolio construction and position sizing
- Experiment tracking and reproducibility
- C++ performance optimization
- Advanced risk-management analytics

## Research Disclaimer

AlphaLab is an educational quantitative finance and software engineering project.

All performance results are based on historical data and simplified backtesting assumptions. Backtests may differ materially from live trading due to execution costs, liquidity, market impact, data quality, and changing market conditions.

Nothing in this repository constitutes financial advice or a recommendation to buy or sell any financial instrument.

---

**AlphaLab — Educational Quantitative Research Project**