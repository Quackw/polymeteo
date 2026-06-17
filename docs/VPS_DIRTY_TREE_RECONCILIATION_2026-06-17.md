# VPS Dirty Tree Reconciliation 2026-06-17

Status: read-only reconciliation. No server files were deleted, moved,
renamed, staged, committed, or overwritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Server Baseline

- VPS path: `root@174.138.0.113:/opt/polymeteo_executor`
- VPS branch: `codex/server-autopower-checkpoint-2026-05-28`
- VPS head: `e6b0d96c8d5eacc9b8c5e06c8df3b15e341d4c15`
- Local branch: `codex/paper-brain-quality-frontier`
- Server dirty status rows: `360`
- Runtime health during this reconciliation: `DEGRADED`
- Runtime process: running
- Telegram listener: fresh and healthy
- METAR source: fresh and healthy
- Strict window observer: running and waiting for entry window

Important: the VPS checkout is an active runtime surface. Its dirty tree must
not be cleaned with destructive git commands. Treat it as server runtime
evidence until every changed path is classified and either copied back,
documented, or deliberately retired.

## Dirty Tree Summary

Grouped by server `git status --short` and local relation:

- `236` server-untracked paths are already tracked locally and match byte-for-byte.
- `39` server-untracked paths are already tracked locally but differ.
- `66` tracked paths are modified on the server branch.
- `17` server-untracked paths are not tracked locally.
- `2` tracked backup paths are deleted on the server branch.

Interpretation: most server "untracked" files are not unique server work. They
are artifacts of the server checkout being on an older branch than the local
paper-brain branch. The real review queue is the `39 + 66 + 17` non-matching
or server-only paths.

## Server-Only Or Locally Untracked Paths

These require explicit classification before cleanup:

```text
archive/
docs/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION.md
polymeteo_unified.py.bak_20260616_startup_delay
scripts/test_weather_brain_go_no_go_control_board.py
scripts/test_weather_brain_paper_trade_simulator.py
scripts/thermal_core_city_data_completeness_audit.py
scripts/thermal_core_required_fix_audit.py
temperature_core_audit_board.py
test_weather_brain_strict_paper_signal_board.py
tests/test_source_runtime_repair_worklist.py
tests/test_weather_brain_go_no_go_control_board.py
tests/test_weather_brain_paper_trade_simulator.py
tests/test_weather_brain_quality_repair_action_board.py
tests/test_weather_brain_strict_paper_signal_board.py
tests/test_weather_brain_strict_paper_signal_board_diagnostics.py
tests/test_weather_brain_telegram_blocker_board.py
weather_brain_strict_paper_signal_board.py
```

Initial classification:

- `archive/`: runtime/evidence archive. Do not delete until retention rules are
  applied. Follow-up retention classification:
  `docs/VPS_SERVER_ONLY_RETENTION_STATUS_2026-06-17.md`.
- `polymeteo_unified.py.bak_20260616_startup_delay`: backup of active entrypoint.
  Keep until startup-delay history is reviewed. Follow-up verification found it
  differs from the current runtime file.
- root-level duplicate board/test files: likely misplaced copies, but do not
  delete until compared with the canonical `scripts/` and `tests/` files.
  Follow-up verification found five duplicate misplaced copies are
  byte-identical to canonical server paths.
- Fresh follow-up verification superseded the byte-identical conclusion: the
  same five misplaced paths are currently unreferenced by tracked repo files,
  systemd, and cron, but they differ from their canonical counterparts; see
  `docs/VPS_MISPLACED_COPY_REFERENCE_SCAN_2026-06-17.md`.
- server-only tests and repair scripts: possible active diagnostic work. Copy
  back or retire only after diff review.
- `docs/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION.md`: follow-up verification
  found the content is already preserved locally as
  `docs/archive/WEATHER_BRAIN_7_PHASE_REPAIR_EXECUTION_2026-06-09.md` with a
  historical-snapshot warning; see
  `docs/VPS_WEATHER_BRAIN_7_PHASE_DOC_STATUS_2026-06-17.md`.
- `scripts/thermal_core_required_fix_audit.py`: follow-up verification found
  this server-only script is superseded locally by the current
  blocker/readiness chain, but the server's modified
  `scripts/thermal_core_upper_no_critical_runner.sh` still references it; see
  `docs/VPS_THERMAL_REQUIRED_FIX_AUDIT_STATUS_2026-06-17.md`.
- `scripts/thermal_core_city_data_completeness_audit.py`: follow-up
  verification found this server-only script is superseded locally by
  `city_passport_matrix` and downstream city repair/readiness boards; see
  `docs/VPS_THERMAL_CITY_DATA_COMPLETENESS_STATUS_2026-06-17.md`.
- `tests/test_source_runtime_repair_worklist.py`: follow-up verification found
  this server-only test is superseded locally by the split source-runtime repair
  test suite; see
  `docs/VPS_SOURCE_RUNTIME_REPAIR_WORKLIST_TEST_STATUS_2026-06-17.md`.
- `tests/test_weather_brain_quality_repair_action_board.py`: follow-up
  verification found this server-only test is superseded locally by the split
  quality-repair action-board test suite; see
  `docs/VPS_WEATHER_BRAIN_QUALITY_REPAIR_TEST_STATUS_2026-06-17.md`.
- `tests/test_weather_brain_strict_paper_signal_board_diagnostics.py`:
  follow-up verification found this server-only test is superseded locally by
  the split strict-paper diagnostic test suite; see
  `docs/VPS_STRICT_PAPER_DIAGNOSTICS_TEST_STATUS_2026-06-17.md`.
- `tests/test_weather_brain_telegram_blocker_board.py`: follow-up verification
  found this server-only test is superseded locally by the split Telegram
  blocker-board test suite; see
  `docs/VPS_TELEGRAM_BLOCKER_TEST_STATUS_2026-06-17.md`.

## Server-Untracked Paths That Differ From Local Tracked Files

These paths exist locally on the paper-brain branch but the server version is
not byte-identical:

```text
scripts/README.md
scripts/send_weather_brain_test_signal.py
scripts/telegram_alert_inventory_board.py
scripts/weather_brain_calibration_source_scoring_board.py
scripts/weather_brain_city_entry_timing_board.py
scripts/weather_brain_decision_board.py
scripts/weather_brain_gap_repair_board.py
scripts/weather_brain_go_no_go_watch_summary.py
scripts/weather_brain_lesson_engine.py
scripts/weather_brain_pre_flip_alert_board.py
scripts/weather_brain_pre_flip_bucket_linkage.py
scripts/weather_brain_pre_flip_telegram_watcher.py
scripts/weather_brain_priority_truth_backfill.py
scripts/weather_brain_source_reliability_summary.py
scripts/weather_core_pre_helicopter_detector.py
tests/test_bucket_probability_core_board.py
tests/test_city_money_readiness_board.py
tests/test_city_repair_to_money_pipeline.py
tests/test_money_promotion_action_board.py
tests/test_source_runtime_repair_clearance_review.py
tests/test_source_runtime_repair_progress.py
tests/test_source_runtime_repair_worklist_clearance.py
tests/test_source_runtime_tail_drilldown.py
tests/test_source_tail_evidence_journal.py
tests/test_strategy_decision_board.py
tests/test_temperature_core_audit_board.py
tests/test_weather_brain_decision_board.py
tests/test_weather_brain_full_coverage_audit.py
tests/test_weather_brain_gap_repair_board.py
tests/test_weather_brain_pre_flip_alert_board.py
tests/test_weather_brain_shadow_hardening_boards.py
tests/test_weather_brain_soft_support_control_board.py
tests/test_weather_brain_supported_closeout_diagnostic_board.py
tests/test_weather_brain_telegram_gate_audit.py
tests/test_weather_core_forward_closeout_v2.py
tests/test_weather_core_manual_micro_package.py
tests/test_weather_core_pre_signal_evidence_journal.py
tests/test_weather_variable_impact_board.py
tests/weather_brain_go_no_go_control_board_cases.py
```

These are not safe cleanup targets. They need pairwise diff review to decide
whether the server or local copy is newer, whether the difference is runtime
specific, and whether it should be copied back.

## Modified Server-Tracked Paths

There are `66` modified tracked paths on the server. The highest-risk group is
the active runtime and gate surface:

```text
bot_minute_runtime.py
bot_route_maps.py
core/time_oracle.py
db/stations_db.py
evidence/project_source_qc.py
market/polymarket_scanner.py
polymeteo_unified.py
project_auto_trading_bot.py
project_monitoring.py
project_runtime.py
project_thermal_core.py
runtime_preview_gate.py
scripts/thermal_core_live_micro_runner.sh
scripts/thermal_core_upper_no_critical_runner.sh
```

Do not overwrite or reset these paths on the server. They can affect runtime,
preview gates, live/risk/order-adjacent behavior, or source quality behavior.

The remaining modified paths are diagnostic, model, scanner, script, and test
surfaces. They are still not safe to discard until their diffs are reviewed.

## Deleted Backup Paths

```text
scripts/polymarket_weather_topology_watchdog.py.bak_20260528_connection_booster
scripts/thermal_core_live_micro_runner.sh.bak_20260527_manual_only
```

These look like backup files, not active entrypoints. Keep this as evidence,
but do not force-restore or force-delete until the server cleanup decision is
explicit.

## Next Safe Reconciliation Step

Review diffs in this order:

1. Active runtime/gate files, especially `polymeteo_unified.py`,
   `project_auto_trading_bot.py`, `project_thermal_core.py`,
   `runtime_preview_gate.py`, and `scripts/thermal_core_live_micro_runner.sh`.
2. The `39` server-untracked-but-different files.
3. The `17` server-only or locally untracked paths.
4. Backup deletions and archive retention.

Only after that review should any server cleanup happen. If a server version is
needed, copy it back into a deliberate local branch or archive note first. If a
server version is obsolete, document the reason before deleting it.
