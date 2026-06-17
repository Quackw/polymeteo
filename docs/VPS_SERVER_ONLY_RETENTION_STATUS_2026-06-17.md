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

These server-only paths were previously suspected to be byte-identical to
canonical server paths:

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

Fresh follow-up reference scan changed this classification. The paths are not
currently referenced by tracked repo files, systemd, or cron, but they are also
not byte-identical to their canonical counterparts anymore. See:

```text
docs/VPS_MISPLACED_COPY_REFERENCE_SCAN_2026-06-17.md
```

Current classification: misplaced divergent copies, not immediate cleanup
candidates.

Cleanup rule: do not delete them automatically. Pairwise diff review is needed
before any retirement decision, even though no active reference was found.

Pairwise review closed one item:

- `temperature_core_audit_board.py` is a stale misplaced root copy; the
  canonical `scripts/temperature_core_audit_board.py` is active-runner
  referenced and contains newer source conflict resolution hardening. See
  `docs/VPS_TEMPERATURE_CORE_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- `weather_brain_strict_paper_signal_board.py` is a stale monolithic misplaced
  root copy; the canonical `scripts/weather_brain_strict_paper_signal_board.py`
  is active-runner referenced and contains the current split strict-paper
  diagnostic surface. See
  `docs/VPS_STRICT_PAPER_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- `test_weather_brain_strict_paper_signal_board.py` is a stale monolithic
  misplaced root test copy; it has no test function absent from the canonical
  server test, and local strict-paper coverage is split and broader. See
  `docs/VPS_STRICT_PAPER_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- `scripts/test_weather_brain_go_no_go_control_board.py` is a stale misplaced
  `scripts/` test copy; it has no test function absent from the canonical
  server test, and local go/no-go coverage is split and broader. See
  `docs/VPS_GO_NO_GO_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.
- `scripts/test_weather_brain_paper_trade_simulator.py` is a stale misplaced
  `scripts/` test copy; it has no test function absent from the canonical
  server test, and local paper simulator coverage is split and broader. See
  `docs/VPS_PAPER_TRADE_SIMULATOR_TEST_MISPLACED_COPY_REVIEW_2026-06-17.md`.

## Server-Only Work Items

All server-only test paths from this checkpoint have now been classified.

```text
none
```

Classification: no unreviewed server-only test remains in this checkpoint.

Why:

- each server-only test was compared with local canonical coverage;
- each copy-back decision was recorded in a dedicated status document.

Cleanup rule: do not delete these files from the VPS automatically. They can
become future cleanup candidates only after explicit approval and a fresh
reference scan on the VPS.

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
- `tests/test_weather_brain_telegram_blocker_board.py` is superseded locally by
  the split Telegram blocker-board test suite; see
  `docs/VPS_TELEGRAM_BLOCKER_TEST_STATUS_2026-06-17.md`.

## Server-Only Hashes Captured

```text
none remaining unclassified
```

## Next Safe Step

The server-only test queue is closed. The next safe cleanup step is:

1. pairwise diff-review the misplaced divergent copies identified in
   `docs/VPS_MISPLACED_COPY_REFERENCE_SCAN_2026-06-17.md`;
2. only then, with explicit approval, remove or archive server paths if no
   unique logic needs preservation.

Only after that should misplaced paths be removed from the VPS, and only with
an explicit cleanup command.
