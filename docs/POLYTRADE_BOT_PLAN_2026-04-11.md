# Polytrade Bot Plan

## What We Are Building

Separate Telegram bot for trading decisions, but not a separate weather brain.

- `polymeteo_unified.py` remains the weather engine
- `polytrade_bot.py` becomes the trading interface
- `runtime/polytrade_signals.json` is the handoff layer between them

## Why This Split

- keeps `unified` from getting even fatter
- avoids duplicating weather logic
- gives trading its own Telegram bot and token
- lets us evolve execution later without touching the weather UX too much

## First MVP

- `unified` exports compact trade snapshots
- `polytrade_bot.py` reads them
- commands:
  - `/pm`
  - `/status`
  - `/city tlv`
  - `/help`

## Environment

Add to `.env`:

- `TRADING_TELEGRAM_BOT_TOKEN`
- `TRADING_TELEGRAM_CHAT_ID`

## Next Steps

1. Add Polymarket freshness and stale-data gating to the feed
2. Add `/positions` once execution exists
3. Add push alerts only for `BUY` setups over a stricter edge threshold
