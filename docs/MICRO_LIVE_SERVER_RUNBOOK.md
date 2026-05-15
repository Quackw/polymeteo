# Polymeteo Micro-Live Server Runbook

Purpose: run Polymeteo on the server with real-money micro orders only after
readiness passes. This is not a profit guarantee; it is an operating checklist
for a tiny supervised bankroll.

## Non-Negotiable Limits

- Use a dedicated Polymarket wallet with only the micro bankroll.
- Start with `POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO`.
- Keep `POLYMETEO_LIVE_BASE_STAKE_USD=1`.
- Keep `POLYMETEO_LIVE_STRONG_STAKE_USD=2`.
- Keep `POLYMETEO_LIVE_MAX_STAKE_USD=2`.
- Keep `POLYMETEO_LIVE_DAILY_BUDGET_USD=10`.
- Keep `POLYMETEO_LIVE_TOTAL_BUDGET_USD=20`.
- Keep `POLYMETEO_LIVE_MAX_ORDERS_PER_DAY=8`.
- Keep `POLYMETEO_LIVE_ALLOW_LOW_TRUST=false`.
- Keep `POLYMETEO_LIVE_REQUIRE_RUNTIME_HEALTHY=true`.
- Keep `POLYMETEO_LIVE_TRADING_ENABLED=false` until the readiness report is clean.

## Emergency Stop

Create the kill-switch file:

```bash
cd /opt/polymeteo
touch data/auto_bot_kill_switch
```

The auto-bot will block live orders while this file exists. Remove it only after
checking health, ledger, and readiness:

```bash
rm -f data/auto_bot_kill_switch
```

## Server Readiness Check

```bash
cd /opt/polymeteo
source .venv/bin/activate
python scripts/polymeteo_2_0_live_readiness.py
cat reports/analysis/polymeteo_live_readiness.md
```

Live cannot start while the report says `not_ready`. Typical blockers:

- missing Polymarket private key;
- missing Polymarket API credentials;
- missing funder/deposit wallet address;
- missing `py-clob-client-v2`;
- live flags are still off.

## Required `.env` Live Block

Keep secrets only in `/opt/polymeteo/.env`, never in GitHub:

```bash
POLYMETEO_AUTO_BOT_ENABLED=true
POLYMETEO_AUTO_BOT_MODE=live
POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO
POLYMETEO_AUTO_BOT_MAX_STAKE_USD=2
POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN=3

POLYMETEO_LIVE_TRADING_ENABLED=true
POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK
POLYMETEO_LIVE_MAX_STAKE_USD=2
POLYMETEO_LIVE_BASE_STAKE_USD=1
POLYMETEO_LIVE_STRONG_STAKE_USD=2
POLYMETEO_LIVE_STRONG_EDGE_PCT=25
POLYMETEO_LIVE_STRONG_PRIORITY_SCORE=35
POLYMETEO_LIVE_DAILY_BUDGET_USD=10
POLYMETEO_LIVE_TOTAL_BUDGET_USD=20
POLYMETEO_LIVE_MAX_ORDERS_PER_DAY=8
POLYMETEO_LIVE_MAX_SIGNAL_AGE_MINUTES=30
POLYMETEO_LIVE_MIN_ABS_EDGE_PCT=15
POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY=true
POLYMETEO_LIVE_ALLOW_LOW_TRUST=false
POLYMETEO_LIVE_REQUIRE_RUNTIME_HEALTHY=true
POLYMETEO_LIVE_MAX_RUNTIME_CYCLE_AGE_SECONDS=180
POLYMETEO_AUTO_BOT_KILL_SWITCH_PATH=data/auto_bot_kill_switch

POLYMETEO_POLYMARKET_PRIVATE_KEY=
POLYMETEO_POLYMARKET_API_KEY=
POLYMETEO_POLYMARKET_API_SECRET=
POLYMETEO_POLYMARKET_API_PASSPHRASE=
POLYMETEO_POLYMARKET_FUNDER_ADDRESS=
```

## Derive API Secret/Passphrase

If Polymarket only shows an API key/address, derive the full CLOB credentials
from the private key on the server. Do not paste the private key into chat.

First put these values into `/opt/polymeteo/.env`:

```bash
POLYMETEO_POLYMARKET_PRIVATE_KEY=...
POLYMETEO_POLYMARKET_FUNDER_ADDRESS=...
POLYMETEO_POLYMARKET_SIGNATURE_TYPE=1
```

For an email-created Polymarket account, `signature_type=1` is usually the
right legacy SDK flow. Then run:

```bash
cd /opt/polymeteo
./.venv/bin/python scripts/polymarket_derive_api_credentials.py --write-env
```

The helper writes these fields back into `.env` and creates an `.env` backup:

```bash
POLYMETEO_POLYMARKET_API_KEY=
POLYMETEO_POLYMARKET_API_SECRET=
POLYMETEO_POLYMARKET_API_PASSPHRASE=
```

It does not print the private key or full API secret/passphrase to the terminal.

## First Live Test

Do not start with a loop. Run one foreground pass:

```bash
cd /opt/polymeteo
source .venv/bin/activate
python scripts/polymeteo_2_0_auto_trading_bot.py --mode live --max-orders 1 --max-stake 1
cat reports/analysis/polymeteo_2_0_auto_bot.json
tail -n 5 data/auto_bot_orders.jsonl
```

Expected safe outcomes:

- `selected=0`: no eligible fresh signal;
- `blocked=1`: a guard blocked the order;
- `live_orders=1`: one live order was submitted.

Any other error means stop and inspect before running again.

## Live Loop Service

The production auto-bot service must use the explicit live loop:

```bash
/opt/polymeteo/.venv/bin/python /opt/polymeteo/scripts/polymeteo_2_0_intraday_auto_live_loop.py --interval-seconds 900
```

Do not point the live service at `polymeteo_2_0_intraday_auto_paper_loop.py`.
The paper loop is forced-paper and is only for shadow collection.

## What Gets Logged

- `data/auto_bot_orders.jsonl`: every selected/blocked/submitted order.
- `data/micro_live_entries.jsonl`: paper/manual entries for replay.
- `reports/analysis/polymeteo_2_0_auto_bot.json`: latest auto-bot run.
- `reports/analysis/polymeteo_live_readiness.md`: live readiness.
- `logs/intraday_auto_live_loop.jsonl`: explicit live loop health log.

## Operating Rule

Micro-live is training data with a real cost. If the bot blocks trades, that is a
valid result. Do not loosen trust, edge, or budget limits until closed trades
show a real advantage.
