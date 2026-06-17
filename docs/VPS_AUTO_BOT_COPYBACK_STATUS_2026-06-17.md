# VPS Auto Bot Copyback Status 2026-06-17

Status: verification checkpoint. No server files were changed. Local code was
not changed; only one focused risk-control test was added.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed the VPS protective diff for:

```text
project_auto_trading_bot.py
```

Local architecture note: `project_auto_trading_bot.py` is a compatibility
wrapper. The local implementation lives in:

```text
trading/project_auto_trading_bot.py
```

## Verdict

The protective auto-bot server diff is already present locally.

Verified local coverage:

- `trading/project_auto_trading_bot.py` already has live-pool blockers.
- `trading/project_auto_trading_bot.py` already has settlement-source live
  blockers.
- `trading/project_auto_trading_bot.py` already gates pre-auto-bot watch-only
  rows before they reach the live executor.
- `trading/project_auto_trading_bot.py` already deduplicates Telegram messages
  for repeated blocked live candidates.
- `trading/project_auto_trading_bot.py` already skips fill-alert status checks
  when live credentials are missing.
- `trading/project_auto_trading_bot.py` already treats total live budget `0` as
  disabled/no campaign cap instead of falling back to an old default.

Focused test added in this checkpoint:

- `tests/test_auto_trading_bot_risk_controls.py::test_auto_bot_config_defaults_total_live_budget_to_disabled`

Focused verification:

```bash
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_auto_trading_bot.py \
  tests/test_auto_trading_bot_live_routing.py \
  tests/test_auto_trading_bot_notifications.py \
  tests/test_auto_trading_bot_risk_controls.py
```

Result:

```text
54 passed
```

## Cleanup Impact

Do not copy `project_auto_trading_bot.py` back from the VPS. It would target the
wrong local file shape because local root `project_auto_trading_bot.py` is only
a compatibility wrapper.

For the cleanup queue, the auto-bot protective copyback item can be treated as
closed. The next server runtime diff to review is `polymeteo_unified.py`, but
that file mixes runtime freshness fixes with station/source topology changes,
so it must be split before any adoption.
