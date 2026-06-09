# Canonical Smoke List

Status: operator reference for short cleanup and runner safety checks.

This list intentionally avoids the full test world. Use it before and after
small cleanup/remediation work.

## Short Money/Weather Brain Smoke

Command:

```bash
bash scripts/money_weather_brain_smoke.sh
```

Purpose:

- Shared board IO helpers.
- VPS health board.
- City entry timing board.
- Strict paper signal board.
- Paper trade simulator.
- Supported closeout diagnostic board.
- Go/no-go control board.
- Soft support control board.

Use this after board cleanup, helper dedup, or weather-brain observability edits.

## Runner Safety Smoke

Command:

```bash
bash scripts/runner_safety_smoke.sh
```

Purpose:

- Runner defaults stay live-disabled.
- Legacy/near-deal/auto-bot paths stay gated by explicit env flags.
- Telegram gate audit stays strict.
- Pre-flip Telegram watcher stays deduplicated and gated.
- Strict paper Telegram watcher stays on paper/watch-only behavior.

Use this after runner script edits, Telegram gate docs edits, or cleanup near
`thermal_core_live_micro_runner.sh`.

## Not A Replacement For Full Tests

These smokes prove the current operational surface did not drift. They do not
replace targeted unit tests for a changed module and do not validate the entire
forecast/truth stack.
