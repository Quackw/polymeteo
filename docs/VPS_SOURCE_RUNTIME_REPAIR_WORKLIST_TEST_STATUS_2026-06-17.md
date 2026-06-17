# VPS Source Runtime Repair Worklist Test Status 2026-06-17

Status: read-only classification checkpoint. No server files were deleted,
moved, renamed, staged, committed, copied, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed server-only test:

```text
root@174.138.0.113:/opt/polymeteo_executor/tests/test_source_runtime_repair_worklist.py
```

Server hash:

```text
4b98ef55d9aafca67eb7c70560542dae1ad22dba61bcab66ec2ebd72a5e0f652
```

## Verdict

Do not copy this test back as a new local file.

The server-only test is an older compact version of coverage that is already
present locally in a broader split:

```text
tests/test_source_runtime_repair_worklist_runtime.py
tests/test_source_runtime_repair_worklist_weather_brain.py
tests/test_source_runtime_repair_worklist_clearance.py
tests/test_source_runtime_repair_progress.py
tests/test_source_runtime_repair_clearance_review.py
```

The first server scenarios are present locally with the newer function
signature and additional source-conflict/weather-brain context:

- integrity-critical city becomes P0 repair;
- stale runtime grade can override a clean passport;
- P0 runtime grade without stale age becomes weak runtime source repair;
- advisory conflict validation is non-hard and lower priority;
- clean warning city can remain monitor-ok.

Local coverage then extends beyond the server-only file with advisory downgrade,
normalized source conflict resolution, weather-brain root cause propagation,
runtime repair progress, and clearance review.

## Verification

Focused local verification:

```text
/Users/mac/miniforge3/bin/python3 -m pytest \
  tests/test_source_runtime_repair_worklist_runtime.py \
  tests/test_source_runtime_repair_worklist_weather_brain.py \
  tests/test_source_runtime_repair_worklist_clearance.py \
  tests/test_source_runtime_repair_progress.py \
  tests/test_source_runtime_repair_clearance_review.py

67 passed
```

## Cleanup Decision

This item is closed as a local copy-back item.

Cleanup rule:

1. do not add `tests/test_source_runtime_repair_worklist.py` to the local test
   tree;
2. keep the split local test files as the canonical coverage;
3. the VPS server-only test can become a cleanup candidate after explicit
   approval and a fresh reference scan.

## Next Server-Only Items

Continue review with:

```text
tests/test_weather_brain_quality_repair_action_board.py
tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
tests/test_weather_brain_telegram_blocker_board.py
```
