# External Manifest

Generated: 2026-04-28

## Current External Block

| Path | Size | Classification | Notes |
|---|---:|---|---|
| `external/poly-market-backtesting/` | ~6.2 GB | LOCAL_HEAVY | external/backtesting subtree |
| `external/poly-market-backtesting/data/` | ~6.2 GB | LOCAL_HEAVY/DATA | dominant size driver |
| `external/poly-market-backtesting/node_modules/` | ~53 MB | LOCAL_HEAVY/cache-like dependency | do not commit; can be regenerated if package metadata is intact |

## Current Verdict

Do not delete or move yet. It is the biggest cognitive and disk-size tail, but it may support historical Polymarket backtesting workflows.

## Future Move Preconditions

- Identify scripts that read `external/poly-market-backtesting/data/polymarket.sqlite`.
- Confirm whether data is reproducible.
- Add a path environment variable or wrapper if moved.
- Run backtest-related tests after relocation.
