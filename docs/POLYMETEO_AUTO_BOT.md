# Polymeteo Automatic Bot

Status: shadow/paper by default.

The automatic bot is the execution layer for Polymeteo 2.0. It reads the
Strategy/Risk daily shortlist, selects eligible trades, records a ledger row,
and executes either a paper entry or a guarded live order.

## Safety Contract

- Default mode is `paper`.
- Real Polymarket orders are not sent by default.
- Live mode is blocked unless:
  - `POLYMETEO_AUTO_BOT_MODE=live`
  - `POLYMETEO_LIVE_TRADING_ENABLED=true`
  - `POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK`
  - a real live executor adapter is provided.
- Current default side allowlist is `NO` only.
- Current default stake is `$1`.
- Current default max orders per run is `3`.
- Micro-live also has hard budget guards:
  - default daily live budget is `$3`;
  - default total live budget is `$20`;
  - default max live orders per day is `3`;
  - signals older than `30` minutes are blocked;
  - low-trust rows are blocked unless explicitly allowed;
  - creating `data/auto_bot_kill_switch` blocks live execution immediately.

## Main Files

- `project_auto_trading_bot.py` — official bot core.
- `project_polymarket_live_executor.py` — guarded Polymarket CLOB live adapter.
- `scripts/polymeteo_2_0_auto_trading_bot.py` — CLI runner.
- `scripts/polymeteo_2_0_live_readiness.py` — live wallet/SDK readiness check.
- `scripts/polymeteo_2_0_intraday_auto_paper.py` — explicit daytime paper workflow; it forces `mode=paper`.
- `scripts/polymeteo_2_0_intraday_auto_live.py` — explicit daytime live workflow; it forces `mode=live` but still requires all live flags, readiness checks, and budget guards.
- `scripts/polymeteo_2_0_intraday_auto_live_loop.py` — server loop for live auto-bot runs.
- `data/auto_bot_orders.jsonl` — automatic bot ledger.
- `data/micro_live_entries.jsonl` — paper/micro entries for replay.
- `reports/analysis/polymeteo_2_0_auto_bot.json` — latest bot report.
- `reports/analysis/polymeteo_live_readiness.md` — live readiness report.

## Daily Flow

1. Refresh Strategy/Risk desk and daily shortlist.
2. Select only eligible signals.
3. Deduplicate by city/date/bucket/side/source.
4. In paper mode, append an entry to `micro_live_entries.jsonl`.
5. Append an execution ledger row to `auto_bot_orders.jsonl`.
6. Replay and close the result later by confirmed weather facts.

## Why This Matters

The user does not need to press buttons all day. Paper and live loops are now
separate entrypoints: paper collection stays forced-paper even if `.env` is
live, while live execution runs through the explicit live loop and the live
safety contract.

## Real Money Path

Live trading is a separate stage, not a hidden switch.

1. Create a dedicated tiny Polymarket/deposit wallet.
2. Install `requirements-live-trading.txt`.
3. Put private key/API credentials only in local environment variables.
4. Run `scripts/polymeteo_2_0_live_readiness.py`.
5. Keep `POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO` and `$1` max stake at first.
6. Enable live only with:
   - `POLYMETEO_AUTO_BOT_MODE=live`
   - `POLYMETEO_LIVE_TRADING_ENABLED=true`
   - `POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK`
7. Keep the first live budget tiny:
   - `POLYMETEO_LIVE_MAX_STAKE_USD=1`
   - `POLYMETEO_LIVE_DAILY_BUDGET_USD=3`
   - `POLYMETEO_LIVE_TOTAL_BUDGET_USD=20`
   - `POLYMETEO_LIVE_MAX_ORDERS_PER_DAY=3`

The live adapter buys the selected outcome token with a limit order. For a
`NO` signal it buys the market's `No` token; it does not short/sell anything.

## Emergency Stop

To stop live execution without touching code or systemd, create this file:

```bash
touch data/auto_bot_kill_switch
```

To allow live execution again, remove that file after checking the ledger and
readiness report.
