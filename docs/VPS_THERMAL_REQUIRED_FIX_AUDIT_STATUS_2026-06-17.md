# VPS Thermal Required Fix Audit Status 2026-06-17

Status: read-only classification checkpoint. No server files were deleted,
moved, renamed, staged, committed, copied, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only script:

```text
root@174.138.0.113:/opt/polymeteo_executor/scripts/thermal_core_required_fix_audit.py
```

Server hash:

```text
09a163e866e4c467e6567e34e77a9761869a41827977c03552af921f49c12871
```

## What The Script Does

The script builds a read-only closure list from older thermal-core reports:

- `source_response_integrity_audit.json`
- `thermal_core_quote_enricher.json`
- `thermal_core_live_corridor.json`
- `thermal_core_paper_order_simulator.json`
- `polymarket_weather_topology_watchdog.json`

It writes:

- `reports/analysis/thermal_core_required_fix_audit.json`
- `reports/analysis/thermal_core_required_fix_audit.md`
- `reports/analysis/thermal_core_required_fix_audit.csv`

It does not place orders, enable live flags, or weaken gates.

## Current Server Evidence

The latest server output is stale relative to the current paper-brain cleanup
work:

```text
reports/analysis/thermal_core_required_fix_audit.md
generated_at_utc=2026-06-01T07:51:53+00:00
required_fix_rows=16
p0_rows=0
p1_rows=16
by_axis={'repricing': 16}
source_critical=0
quote_missing_token_id=0
quote_errors=0
would_place_live_if_enabled=0
```

The report only captured late/chased repricing rows at that checkpoint.

## Local Replacement Surface

The local branch already has the newer controlled contour:

- `scripts/thermal_core_trade_blocker_action_audit.py`
- `scripts/quality_closure_action_plan.py`
- `scripts/release_31_readiness_audit.py`

The active local live-micro runner calls the newer surfaces:

```text
scripts/thermal_core_live_micro_runner.sh
  run_py scripts/thermal_core_trade_blocker_action_audit.py
  run_py scripts/release_31_readiness_audit.py
```

Focused local verification:

```text
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_thermal_core_trade_blocker_action_audit.py \
  tests/test_release_31_readiness_audit.py \
  tests/test_quality_closure_action_plan.py

10 passed
```

## Runner Dependency Caveat

The server still has one reference to this script:

```text
scripts/thermal_core_upper_no_critical_runner.sh
  run_step scripts/thermal_core_required_fix_audit.py || true
```

The local `scripts/thermal_core_upper_no_critical_runner.sh` no longer calls
this server-only script.

Classification: do not copy this script into the local branch, because the
local branch already has the newer blocker/readiness chain. Also do not delete
the server copy yet, because the server's modified upper-NO critical runner
still references it.

## Cleanup Decision

This item is closed as a local copy-back item and remains open only as part of
server runner reconciliation.

Cleanup rule:

1. do not add `scripts/thermal_core_required_fix_audit.py` to local active
   scripts;
2. do not delete it from the VPS until `scripts/thermal_core_upper_no_critical_runner.sh`
   is reconciled;
3. if the server runner is later aligned to the local runner, this script can
   become a VPS cleanup candidate after a fresh reference scan.

## Next Server-Only Items

Continue review with:

```text
scripts/thermal_core_city_data_completeness_audit.py
tests/test_source_runtime_repair_worklist.py
tests/test_weather_brain_quality_repair_action_board.py
tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
tests/test_weather_brain_telegram_blocker_board.py
```
