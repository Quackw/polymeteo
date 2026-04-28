# Trader Manifest

Generated: 2026-04-28

## Current Trader Block

| Path | Size | Classification | Notes |
|---|---:|---|---|
| `trader/` | ~113 MB | LOCAL_HEAVY / TRADING_FUTURE candidate | separate subtree with its own `.git` and `.venv` |
| `trader/.venv/` | ~112 MB | local virtualenv | dominant size; not product source |
| `trader/bot/` | ~412 KB | possible execution code | needs separate review |
| `trader/tests/` | ~144 KB | possible legacy test suite | needs separate review |

## Current Verdict

Do not merge into Polymeteo trading flow yet. Treat as a separate candidate execution subtree until ownership, API compatibility, and safety controls are reviewed.

## Future Review Questions

- Does `trader/bot/exchange` support Polymarket CLOB order placement?
- Does it have dry-run/paper mode?
- Can it enforce position limits and kill-switch?
- Is it compatible with our new `trading/decision_interface.py` shadow state?
