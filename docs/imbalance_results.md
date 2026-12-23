# Does one-minute order flow imbalance predict BTCUSDT returns?

**Answer: not in any tradable way in this sample.**

## Data

- Binance Spot public trade files, BTCUSDT, 9 to 22 December 2026.
- 67,317,888 trades with no trade ID gaps, aggregated into 20,160 one-minute bars.
- File checksums verified. 66,276 trades from 21 December matched the locally stored trades on price, quantity, time and maker flag.

## Method

- Signal: (buyer-initiated volume − seller-initiated volume) / total volume, for one minute.
- Trade: enter at the next minute's open, exit at its close.
- Threshold and direction chosen from ten rules on 9 to 18 December only.
- Held-out test: 19 to 22 December, run once, after the code and rules were committed (`e1079f0`).
- Assumed round-trip cost: 22 basis points (10 fee and 1 slippage per side).

## Results

The chosen rule trades against the imbalance, at any non-zero value.

| | Development | Test |
|---|---|---|
| Trades | 14,399 | 5,759 |
| Hit rate | 51.00% | 52.34% |
| Gross per trade (bps) | 0.140 | 0.050 |
| Net per trade (bps) | −21.860 | −21.950 |
| t-statistic (gross) | 1.77 | 0.44 |
| Buy and hold, for context | −3.35% | +5.01% |

## Interpretation

- The gross effect is tiny, and on the test data it cannot be distinguished from zero.
- Costs exceed the average gross return by more than 150 times in development and 400 times in the test.
- A hit rate above 50% did not mean profit: it says nothing about the size of wins and losses, or costs.

## Limitations

- One symbol and 14 days. The test is only four days, including a weekend.
- The t-statistic ignores dependence between minutes and the selection from ten rules.
- Entry at the exact open is optimistic.
- Short positions are hypothetical; spot trading does not allow them without borrowing.
- Fees are assumed, not taken from an account.
- Only one horizon was tested. This does not rule out effects at shorter horizons or with order book data.

## Reproduce

Download the daily trade files and their `.CHECKSUM` files into `data/public`, then:

```bash
python scripts/build_bars.py
python scripts/run_imbalance_study.py --final
```
