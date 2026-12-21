
# AlphaLab — Research Methodology

## 1. Project objective

AlphaLab is an educational quantitative trading research platform designed to study historical market data, engineer technical features, generate trading signals, backtest strategies, and evaluate risk-adjusted performance.

The project is intended to demonstrate reproducible quantitative research and software engineering practices. It is not a live trading system or investment recommendation.

## 2. Market data

- Asset: Bitcoin (BTC-USD)
- Data source: Yahoo Finance, accessed using yfinance
- Frequency: Daily
- Historical period: 21 December 2024 – 21 December 2026
- Observations: 730
- Price convention: Automatically adjusted historical prices
- Fields: Open, High, Low, Close, Volume

The data is downloaded programmatically and validated before being used in research.

Validation includes checking for missing values, duplicate dates, invalid prices, chronological ordering, and inconsistent OHLC relationships.

External data availability and historical values may change. Re-running the downloader can therefore produce a different dataset.

## 3. Feature engineering

The feature pipeline calculates:

- Daily simple returns
- Simple moving averages
- Exponential moving averages
- Price momentum
- Rolling annualized volatility

The current implementation uses windows of 5, 10, and 20 observations for selected features and a 20-observation volatility window.

Features requiring additional historical observations remain unavailable until sufficient data exists.

## 4. Trading strategies

### Moving-average strategy

The strategy compares a 10-observation fast moving average with a 30-observation slow moving average.

- Long exposure when the fast average is above the slow average.
- Cash exposure otherwise.

### Momentum strategy

The momentum strategy uses a 20-observation price momentum signal.

- Long exposure when the momentum signal is positive.
- Cash exposure otherwise.

Both strategies are long-or-cash strategies. They do not use leverage or short selling.

## 5. Signal timing and look-ahead bias

Signals are shifted by one observation before being used as portfolio positions.

This prevents a signal calculated using the current observation from being applied to that same observation's return.

The backtesting engine consumes the supplied lagged positions without shifting them again.

The backtest uses daily close-to-close returns. This is a simplified execution convention and does not model intraday order execution or market impact in detail.

## 6. Backtesting assumptions

The backtesting engine calculates:

- Gross strategy returns
- Portfolio turnover
- Transaction costs
- Net strategy returns
- Strategy equity curves
- Buy-and-hold benchmark equity

Assumed transaction costs:

| Cost | Assumption |
|---|---:|
| Fee | 10 basis points |
| Slippage | 5 basis points |
| Combined | 15 basis points |

Costs are charged according to the absolute change in portfolio exposure.

These are simplified assumptions. Actual fees, spreads, slippage, liquidity, and market impact can differ materially.

## 7. Performance and risk metrics

The analytics module calculates:

- Compound annual growth rate (CAGR)
- Annualized volatility
- Sharpe ratio
- Maximum drawdown
- Calmar ratio
- Win rate
- Market exposure
- Active days
- Total turnover
- Total transaction costs

The BTC performance report uses 365 periods per year as an annualization convention.

CAGR uses elapsed calendar time. Annualized volatility and Sharpe ratio use the configured 365-period convention.

These conventions simplify the treatment of missing calendar observations and should be considered when interpreting the metrics.

## 8. Out-of-sample evaluation

The 730-observation dataset is split chronologically:

| Partition | Observations | Purpose |
|---|---:|---|
| Development period | 510 | Earlier historical observations |
| Test period | 220 | Later observations |
 
The test period is:

15 May 2026 – 21 December 2026.

The existing strategy positions are evaluated on the final 220 observations. The preceding observation is retained as a warm-up row to calculate the first test-period return.

The test-period report is saved separately as:

`data/samples/btc_out_of_sample_report.csv`

This is a chronological holdout evaluation, not a full walk-forward validation.

The strategies should not be repeatedly tuned against the test period. If strategy parameters were selected after inspecting the full dataset, this must be disclosed as a limitation.

## 9. Historical results

The current out-of-sample results are:

| Metric | Moving Average | Momentum |
|---|---:|---:|
| CAGR | -11.57% | 20.70% |
| Annualized volatility | 19.75% | 22.67% |
| Sharpe ratio | -0.512 | 0.951 |
| Maximum drawdown | 11.73% | 6.64% |
| Calmar ratio | -0.986 | 3.120 |
| Market exposure | 37.27% | 35.00% |

The buy-and-hold benchmark had a test-period CAGR of -61.13%.

These figures describe one historical test period for one asset. They do not establish that either strategy has a persistent or statistically significant trading edge.

CAGR is an annualized measure and is not the actual cumulative return earned during the test period.

## 10. Limitations and future research

Current limitations include:

1. Only one asset has been evaluated.
2. The test period is relatively short.
3. Transaction costs are simplified.
4. Market impact and liquidity constraints are not modeled in detail.
5. No statistical significance testing has been implemented.
6. No comprehensive walk-forward evaluation has been performed.
7. The strategies are simple technical rules and do not represent institutional-grade execution systems.

Potential future improvements:

- Multi-asset research
- Walk-forward validation
- Parameter sensitivity analysis
- Statistical significance testing
- More realistic spread and market-impact models
- Portfolio construction and risk allocation
- C++ performance optimization
- Reproducible experiment tracking

## 11. Disclaimer

AlphaLab is an educational quantitative research project.

Historical performance is not a guarantee of future results. Backtests are sensitive to data quality, assumptions, costs, parameter choices, and market conditions.

Nothing in this project constitutes investment advice or a recommendation to trade.
