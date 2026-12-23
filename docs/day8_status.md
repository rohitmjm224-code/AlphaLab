# Day 8: Trade sequence tracking and historical recovery

Status at the end of Day 8, commit `2f9bb1c`. Scope: Binance Spot, BTCUSDT, SQLite.

## What was built

- Trade ID gap, duplicate and late-arrival tracking, rebuilt from storage on restart.
- Historical backfill through `/api/v3/historicalTrades`, oldest gap first.
- A per-process backfill budget (2,000 IDs) and a separate reconnect budget (2,000 IDs).
- Bounded retries. HTTP 418 is never retried, `Retry-After` is never shortened, and a rate limit halts recovery for the process.

## Verification

| Behaviour | Evidence |
|---|---|
| Full test suite | 292 passed |
| Backfill, IDs 7059353773 to 7059363772 | 10,000 IDs confirmed present by SQLite queries |
| Recovery spanning two API pages | Live run with a 2,000-ID budget |
| Recovery after a real network drop | One live Wi-Fi test, about 182 s downtime |
| Rate-limit and ban handling | Unit tests only |

In the Wi-Fi test the reconnect gap was 28,140 IDs. 2,000 were recovered, starting at the first missing ID, and 26,140 were deferred.

## Not verified at the end of Day 8

- Recovered prices and quantities had not been compared with another source.
- The last ID of the reconnect batch was not queried separately.
- Availability of the remaining missing IDs was unknown.

A later check matched 66,276 stored trades from 21 December 2026 against Binance's public trade file, with no mismatches. Both sources are Binance.

## Known limitations

- About 8.5 million IDs were still missing. Budgeted REST recovery will not clear this.
- An unavailable ID at the start of a gap stalls that gap.
- Recovery pauses reading from the live stream.
- The rate-limit wait is not remembered across restarts.
- Failed event handlers are not retried, so the pipeline is not lossless. Retries and an in-memory dead-letter list were added later, in commit `1e251ab`.
- Not production ready.
