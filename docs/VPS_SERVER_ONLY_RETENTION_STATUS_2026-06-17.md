# VPS Server-Only Retention Status 2026-06-17

Status: read-only classification checkpoint. No server files were deleted,
moved, renamed, staged, committed, copied, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed the server-only / locally-untracked queue from:

```text
docs/VPS_DIRTY_TREE_RECONCILIATION_2026-06-17.md
```

VPS path:

```text
root@174.138.0.113:/opt/polymeteo_executor
```

## Archive Classification

Server `archive/` is active retention/evidence storage, not cleanup debris.

Fresh server evidence:

```text
archive size: 2.0G
archive/runtime_artifacts files: 18
archive/server_backups files: 31
```

Observed families:

- `archive/runtime_artifacts/*.gz`: rotated runtime evidence from large
  journals and reports.
- `archive/server_backups/.../.env.bak*`: server environment backups, likely
  sensitive.
- `archive/server_backups/.../project_auto_trading_bot.py.bak*`: historical
  safety/order-path backups.
- `archive/server_backups/.../manifest.json`: backup manifests.

Cleanup rule: do not delete server archive files until a retention inventory
maps each archive to a source path and proves it is no longer needed for replay,
audit, paper closeout, source truth, or live/risk investigation.

## Active Entrypoint Backup

Server-only backup:

```text
polymeteo_unified.py.bak_20260616_startup_delay
```

Evidence:

```text
current polymeteo_unified.py sha256:
28a0d9e59fc180aa0f8f90f962d2503464dff88f5f9499740b2349bdc8ab89e1

backup polymeteo_unified.py.bak_20260616_startup_delay sha256:
3a7b675f2893da9c250ab0b4d98e30d99025005bcf5ddf840f064b6286830da2

backup size: 708K
```

Classification: keep as active-entrypoint backup evidence. It is not a
byte-identical duplicate of the current runtime file.

Cleanup rule: do not delete until the startup-delay change history is reviewed
and the backup is either copied into a deliberate archive note or explicitly
retired.

## Duplicate Misplaced Copies

These server-only paths are byte-identical to canonical server paths:

```text
weather_brain_strict_paper_signal_board.py
  == scripts/weather_brain_strict_paper_signal_board.py

test_weather_brain_strict_paper_signal_board.py
  == tests/test_weather_brain_strict_paper_signal_board.py

temperature_core_audit_board.py
  == scripts/temperature_core_audit_board.py

scripts/test_weather_brain_go_no_go_control_board.py
  == tests/test_weather_brain_go_no_go_control_board.py

scripts/test_weather_brain_paper_trade_simulator.py
  == tests/test_weather_brain_paper_trade_simulator.py
```

Classification: future cleanup candidates, because they are duplicate
misplaced copies and not unique logic.

Cleanup rule: still do not delete them automatically. Before removal, confirm no
server runner, cron, service, or manual operator command references the
misplaced path.

## Server-Only Work Items

These paths exist on the VPS and still require one-by-one review:

```text
tests/test_weather_brain_telegram_blocker_board.py
```

Classification: not cleanup candidates yet.

Why:

- the two scripts look like diagnostic or repair boards;
- the tests may cover active weather-brain and Telegram blocker behavior.

Cleanup rule: copy back, compare, or explicitly retire these one by one. Do not
delete them from the VPS before the local branch either contains the needed
logic or records why it is obsolete.

Follow-up classification closed the document item:

- `docs/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION.md` is already preserved locally
  as `docs/archive/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION_2026-06-09.md`; see
  `docs/VPS_WEATHER_BRAIN_7_PHASE_DOC_STATUS_2026-06-17.md`.

Follow-up classification closed one script as local copy-back:

- `scripts/thermal_core_required_fix_audit.py` is superseded locally by
  `thermal_core_trade_blocker_action_audit`, `quality_closure_action_plan`, and
  `release_31_readiness_audit`; see
  `docs/VPS_THERMAL_REQUIRED_FIX_AUDIT_STATUS_2026-06-17.md`. Do not delete the
  VPS copy until the server's modified
  `scripts/thermal_core_upper_no_critical_runner.sh` is reconciled.
- `scripts/thermal_core_city_data_completeness_audit.py` is superseded locally
  by `city_passport_matrix` and downstream city repair/readiness boards; see
  `docs/VPS_THERMAL_CITY_DATA_COMPLETENESS_STATUS_2026-06-17.md`. Do not copy
  back. It can become a VPS cleanup candidate after explicit approval and a
  fresh reference scan.
- `tests/test_source_runtime_repair_worklist.py` is superseded locally by the
  split source-runtime repair test suite; see
  `docs/VPS_SOURCE_RUNTIME_REPAIR_WORKLIST_TEST_STATUS_2026-06-17.md`.
- `tests/test_weather_brain_quality_repair_action_board.py` is superseded
  locally by the split quality-repair action-board test suite; see
  `docs/VPS_WEATHER_BRAIN_QUALITY_REPAIR_TEST_STATUS_2026-06-17.md`.
- `tests/test_weather_brain_strict_paper_signal_board_diagnostics.py` is
  superseded locally by the split strict-paper diagnostic test suite; see
  `docs/VPS_STRICT_PAPER_DIAGNOSTICS_TEST_STATUS_2026-06-17.md`.

## Server-Only Hashes Captured

```text
b608fda7e3178f6c4104013f3c3e49c5c6f6274141b24ddb274584d3256a1056  tests/test_weather_brain_telegram_blocker_board.py
```

## Next Safe Step

Review the remaining server-only work items in this order:

1. server-only tests that cover weather-brain, strict paper, and Telegram
   blocker behavior

Only after that should misplaced duplicate paths be removed from the VPS, and
only with an explicit cleanup command and a fresh reference scan.
