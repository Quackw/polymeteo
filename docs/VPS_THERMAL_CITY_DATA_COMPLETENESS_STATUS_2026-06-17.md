# VPS Thermal City Data Completeness Status 2026-06-17

Status: read-only classification checkpoint. No server files were deleted,
moved, renamed, staged, committed, copied, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only script:

```text
root@174.138.0.113:/opt/polymeteo_executor/scripts/thermal_core_city_data_completeness_audit.py
```

Server hash:

```text
03f4b0259cd9aa2ad00941a0b637ce8d420033fb6f1df966bcbab7aab1513d2e
```

## What The Script Does

The script builds a read-only city completeness map from:

- `source_response_integrity_audit.json`
- `polymarket_weather_topology_watchdog.json`

It writes:

- `reports/analysis/thermal_core_city_data_completeness_audit.json`
- `reports/analysis/thermal_core_city_data_completeness_audit.csv`
- `reports/analysis/thermal_core_city_data_completeness_audit.md`

It does not place orders, enable live flags, or weaken gates.

## Current Server Evidence

The latest server output is stale relative to the current paper-brain cleanup
work:

```text
reports/analysis/thermal_core_city_data_completeness_audit.md
generated_at_utc=2026-06-01T07:51:37+00:00
cities=50
full_watch_data_rows=46
needs_work=4
state_counts={'working_watch': 45, 'topology_unavailable': 4, 'working_limited_source_watch': 1}
rating_counts={'B': 45, 'C': 5}
```

The four topology-unavailable rows in that stale report were:

```text
EDDB
LIRF
OMDB
VTBS
```

Those cities are no longer in the active local `polymeteo_unified.py` station
map, so copying this server-only audit back would preserve stale topology
context rather than improve current readiness.

## Local Replacement Surface

The local branch already has a broader city readiness chain:

- `scripts/city_passport_matrix.py`
- `scripts/city_money_readiness_board.py`
- `scripts/city_repair_to_money_pipeline.py`
- `scripts/source_runtime_repair_worklist.py`

The active local runner calls `scripts/city_passport_matrix.py`, and downstream
boards use `city_passport_matrix.json` as the city-level readiness source.

Focused local verification:

```text
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_city_passport_matrix.py \
  tests/test_city_money_readiness_board.py \
  tests/test_city_repair_to_money_pipeline.py \
  tests/test_source_runtime_repair_worklist_runtime.py \
  tests/test_source_runtime_repair_worklist_weather_brain.py

56 passed
```

## Reference Scan

Focused VPS reference scan under `scripts`, `tests`, and active `docs/*.md`
found no caller except the server-only script itself.

Classification: do not copy this script into the local branch. The local branch
has newer, tested city readiness surfaces, and the server report is stale.

## Cleanup Decision

This item is closed as a local copy-back item.

Cleanup rule:

1. do not add `scripts/thermal_core_city_data_completeness_audit.py` to local
   active scripts;
2. do not treat its 2026-06-01 report rows as current truth;
3. it can become a VPS cleanup candidate after explicit approval and a fresh
   reference scan confirms no runner, service, cron, or operator command reads
   the path.

## Next Server-Only Items

Continue review with:

```text
tests/test_source_runtime_repair_worklist.py
tests/test_weather_brain_quality_repair_action_board.py
tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
tests/test_weather_brain_telegram_blocker_board.py
```
