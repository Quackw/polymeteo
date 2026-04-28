# Trade Surfaces

## Canonical user-facing surface

- `polymeteo_unified.py`
  The main weather bot owns `/pm` and related market-facing commands. This is the only supported user-facing market surface inside the canonical live contour.

## Canonical export surface

- `project_trade_feed.py`
  Exports machine-readable trade/preview metadata for downstream consumers. It is an export artifact, not the primary user interface.

## Secondary or parked surfaces

- `polymarket_monitor.py`
  Fallback monitor utility used as a secondary market path, not the canonical primary surface.
- `polytrade_bot.py`
  Separate trade-only Telegram bot. Currently parked.
- `trader/bot/main.py`
  Separate trading supervisor/runtime. Currently parked.

## Decision

- Main bot remains the only supported user-facing market surface.
- `project_trade_feed.py` remains the only supported export surface.
- All other trading/chat surfaces are not part of the canonical live workflow.
