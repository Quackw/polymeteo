# Nightly Cleanup Organization

Status: cleanup snapshot and operating plan.

This document is classification only. It does not delete files, move tracked
reports, rename runners, change core runtime logic, change Telegram behavior, or
modify forecast/trading gates.

## Dirty Worktree Map

### Weather Brain / Money Lane

These files are part of the current weather-brain, paper-lane, source-quality,
calibration, and Telegram-gate work. Keep them grouped together when reviewing
or staging.

- Modified tracked weather/source scripts:
  - `scripts/bucket_ladder_health_board.py`
  - `scripts/probability_calibration_board.py`
  - `scripts/source_conflict_resolution_board.py`
  - `scripts/source_response_integrity_audit.py`
  - `scripts/source_runtime_repair_worklist.py`
  - `scripts/strategy_decision_board.py`
  - `scripts/strategy_focus_execution_board.py`
  - `scripts/temperature_core_audit_board.py`
  - `scripts/thermal_core_city_profile_audit.py`
  - `scripts/thermal_core_paper_order_simulator.py`
  - `scripts/weather_brain_decision_board.py`
  - `scripts/weather_brain_gap_repair_board.py`
  - `scripts/weather_brain_truth_audit.py`
  - `scripts/weather_core_paper_first_simulator.py`
  - `scripts/weather_core_watch_evidence_queue.py`
- Modified tracked tests matching those scripts:
  - `tests/test_bucket_ladder_health_board.py`
  - `tests/test_probability_calibration_board.py`
  - `tests/test_source_conflict_resolution_board.py`
  - `tests/test_source_response_integrity_audit.py`
  - `tests/test_source_runtime_repair_worklist.py`
  - `tests/test_strategy_decision_board.py`
  - `tests/test_strategy_focus_execution_board.py`
  - `tests/test_temperature_core_audit_board.py`
  - `tests/test_thermal_core_paper_order_simulator.py`
  - `tests/test_weather_brain_decision_board.py`
  - `tests/test_weather_brain_gap_repair_board.py`
  - `tests/test_weather_brain_truth_audit.py`
  - `tests/test_weather_core_paper_first_simulator.py`
  - `tests/test_weather_core_watch_evidence_queue.py`
- New active weather-brain boards/tests should be staged by functional batch,
  not by wildcard. The first committed operational batch is covered by
  `docs/CANONICAL_SMOKE_LIST.md`; remaining hardening/calibration/replay boards
  should be reviewed and committed separately.

### VPS Observability

These are low-risk observability files and should stay separate from model or
Telegram behavior changes.

- `ops/polymeteo/observability/`
- `scripts/vps_health_board.py`
- `tests/test_vps_health_board.py`

### Cleanup / Organization

These are documentation, helper, and smoke-surface files from the cleanup track.

- `docs/ACTIVE_RUNTIME_MAP.md`
- `docs/HISTORICAL_REPORTS_POLICY.md`
- `docs/THERMAL_CORE_LIVE_MICRO_PHASES.md`
- `docs/WEATHER_BRAIN_FILTER_POLICY.md`
- `docs/CANONICAL_SMOKE_LIST.md`
- `docs/NIGHTLY_CLEANUP_ORGANIZATION.md`
- `scripts/README.md`
- `scripts/board_io.py`
- `scripts/money_weather_brain_smoke.sh`
- `scripts/runner_safety_smoke.sh`
- `tests/test_board_io.py`

### Historical / Reports

Tracked `reports/*` files are historical artifacts unless a dedicated docs-only
cleanup moves them. Do not delete them from operational cleanup.

Keep as docs history for now:

- `reports/index.md`
- `reports/monitoring_runbook.md`
- `reports/phase2_integration_spec.md`
- `reports/rollout_gates_summary.md`
- `reports/trading_bot_readiness.md`
- `reports/consensus_engine_*.md`
- `reports/decision_rules_flowchart.md`

Prepare for later `docs/archive/` migration:

- `reports/audit/*`
- `reports/architecture/*`
- `reports/ensemble/expansion/*`
- older tracked `reports/analysis/*` snapshots

### Legacy / Manual

Do not delete these during nightly cleanup. Classify and leave in place.

- Manual operator/test-signal tools:
  - `scripts/send_weather_brain_test_signal.py`
  - `scripts/telegram_alert_inventory_board.py`
  - `scripts/telegram_signal_timing_vs_heating_board.py`
  - `scripts/telegram_signal_vs_resolve_board.py`
- Legacy/manual runtime areas:
  - `ops/ltac/`
  - root-level historical monitor scripts referenced by `scripts/README.md`
- Research/backfill families:
  - `scripts/build_*.py`
  - `scripts/probe_*.py`
  - `scripts/refresh_*.py`
  - `scripts/*_backtest*.py`
  - `scripts/*_replay*.py`

### Unknown / Mixed

These are dirty, but not safe to group into cleanup without inspecting the
original task that changed them.

- `.env.example`
- `core/time_oracle.py`
- `forecast/*`
- `polymeteo_unified.py`
- `project_runtime.py`
- `scripts/asian_history_scraper.py`
- `scripts/market_scanner.py`
- `scripts/polymarket_account_position_importer.py`
- `scripts/polymeteo_2_0_weatherbot_integration.py`
- `scripts/polymeteo_2_0_yes_ladder_candidates.py`
- `scripts/quant_intel/liquidity_profiler.py`
- `scripts/quant_memory_core.py`
- matching modified tests for the above

Rule: do not stage these together with cleanup docs/smokes unless the owning
change is reviewed.

## Reports Policy

- New generated `reports/analysis/*.json`, `.csv`, and `.md` should stay ignored.
- Existing tracked reports are historical evidence.
- Move tracked reports only in a docs-only cleanup, grouped by class.
- Do not delete tracked reports until each file has an owner/status.

## Canonical Smoke List

Short smoke:

```bash
bash scripts/money_weather_brain_smoke.sh
```

Runner safety smoke:

```bash
bash scripts/runner_safety_smoke.sh
```

Do not replace targeted tests with these smokes. They are a fast surface check,
not full validation.

## Helper Dedup Plan

Already committed:

- `scripts/board_io.py`
- `scripts/vps_health_board.py`
- `scripts/weather_brain_city_entry_timing_board.py`

Next batches should be 2-3 boards at a time, with tests after each batch:

1. Freshness and signal boards:
   - `scripts/weather_core_watch_evidence_freshness_board.py`
   - `scripts/weather_brain_strict_paper_signal_board.py`
   - `scripts/weather_brain_supported_closeout_diagnostic_board.py`
2. Soft/control boards:
   - `scripts/weather_brain_soft_support_control_board.py`
   - `scripts/weather_brain_parallel_hardening_board.py`
   - `scripts/weather_brain_go_no_go_control_board.py`
3. Calibration/source boards:
   - `scripts/weather_brain_calibration_source_scoring_board.py`
   - `scripts/weather_brain_source_reliability_drilldown_board.py`
   - `scripts/weather_brain_probability_repair_board.py`

Do not dedup in this order automatically. Inspect each board first and only
replace helpers when semantics match exactly.

Verification after every batch:

```bash
bash scripts/money_weather_brain_smoke.sh
bash scripts/runner_safety_smoke.sh
```

## Legacy / Manual Classification

Active:

- `scripts/thermal_core_live_micro_runner.sh`
- active weather-brain boards listed in `docs/ACTIVE_RUNTIME_MAP.md`
- `scripts/vps_health_board.py`
- smoke scripts in `docs/CANONICAL_SMOKE_LIST.md`

Manual:

- test-signal senders
- Telegram diagnostic boards
- one-off source repair/drilldown scripts

Legacy:

- old LTAC systemd assets
- historical local monitor scripts
- older live/manual helper wrappers not referenced by the active runner

Research:

- backtests
- city readiness builders
- WU/probe scripts
- historical refresh scripts

## Final Recommendation

Use this nightly order:

1. Run `git status --short` and classify changes by this map.
2. Run the two canonical smokes.
3. Stage only one category at a time.
4. Keep reports as historical artifacts until a docs-only archive migration.
5. Continue helper dedup only in batches of 2-3 boards, never as a broad sweep.
