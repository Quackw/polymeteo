# External Workspace Policy

Last updated: 2026-05-05

Polymeteo should keep live weather/runtime code separate from large external
projects. External workspaces are useful, but they should not make the live bot
folder heavy or fragile.

## Current External Workspaces

- `external/poly-market-backtesting/`: separate Node/TypeScript backtesting
  project. It now lives physically at
  `/Users/mac/Documents/PolymeteoExternal/poly-market-backtesting` and the
  repository path is a symlink for compatibility.
- `trader/`: separate/local trading surface. Existing operations docs already
  treat it as a different product from the weather bot. It now lives physically
  at `/Users/mac/Documents/PolymeteoExternal/trader` and the repository path is
  a symlink for compatibility.

## Rule

External workspaces may stay ignored locally, but live Polymeteo code should not
hard-require them to exist under the repository root.

## Polymarket Backtest DB

Weather-market analysis now resolves the SQLite DB in this order:

1. `--db /path/to/polymarket.sqlite`
2. `POLYMARKET_BACKTEST_DB=/path/to/polymarket.sqlite`
3. local fallback:
   `external/poly-market-backtesting/data/polymarket.sqlite`

This means the heavy backtesting project can later move outside this workspace
without changing analysis code.

## Safe Move Plan

Do not move external workspaces while a script is actively using them.

1. Run `python3 scripts/audit_runtime_artifacts.py`.
2. Confirm no live health issue with `./check_health.sh`.
3. Move the external project to a non-live folder.
4. Set `POLYMARKET_BACKTEST_DB` if the SQLite file is still needed.
5. Run the weather-market analysis with `--db` or the env var.
6. Run structure guard and health check.

This is intentionally a manual/operator decision because moving gigabytes of
local workspace data is reversible but slow and should be deliberate.

## Current Local Layout

- Compatibility path:
  `external/poly-market-backtesting -> /Users/mac/Documents/PolymeteoExternal/poly-market-backtesting`
- SQLite DB:
  `/Users/mac/Documents/PolymeteoExternal/poly-market-backtesting/data/polymarket.sqlite`
- Trader compatibility path:
  `trader -> /Users/mac/Documents/PolymeteoExternal/trader`
