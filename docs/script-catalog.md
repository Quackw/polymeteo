# Script Catalog

This catalog defines safe script classes. It is intentionally conservative:
active runner paths stay where they are until wrappers and tests prove a move is
safe.

| Script path | Status | Owner | Safe to run? | Invoked by cron/systemd? | Notes |
| --- | --- | --- | --- | --- | --- |
| `scripts/thermal_core_live_micro_runner.sh` | active_entrypoint | ops | yes, operator/server only | yes | Main VPS runner; do not relocate in Phase 1. |
| `scripts/money_weather_brain_smoke.sh` | active_entrypoint | ops/test | yes | no | Canonical weather-brain smoke. |
| `scripts/runner_safety_smoke.sh` | active_entrypoint | ops/test | yes | no | Telegram/runner safety smoke. |
| `scripts/repo_hygiene_audit.py` | active_audit | ops/hygiene | yes | no | Read-only global repo hygiene audit. |
| `scripts/weather_brain_decision_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_strategy_alignment_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_pre_flip_alert_board.py` | active_board | weather-brain | yes | yes | Active board path used by runner. |
| `scripts/weather_brain_paper_trade_simulator.py` | active_board | weather-brain | yes | yes | Active paper simulator. |
| `scripts/weather_brain_missed_opportunity_closeout_board.py` | active_board | weather-brain | yes | yes | Diagnostic-only missed-opportunity closeout. |
| `scripts/weather_brain_supported_closeout_diagnostic_board.py` | active_board | weather-brain | yes | yes | Strict/soft supported closeout board. |
| `scripts/weather_brain_soft_support_control_board.py` | active_board | weather-brain | yes | yes | Soft evidence governance; not TG/live promotion. |
| `scripts/weather_brain_go_no_go_control_board.py` | active_board | weather-brain | yes | yes | Read-only go/no-go board. |
| `scripts/weather_brain_strict_paper_signal_board.py` | active_board | weather-brain | yes | yes | Strict signal diagnostic board. |
| `scripts/weather_brain_strict_paper_telegram_watcher.py` | active_entrypoint | weather-brain/ops | yes, with policy | yes | Strict paper Telegram watcher; do not relocate in Phase 1. |
| `scripts/weather_brain_telegram_gate_audit.py` | active_board | weather-brain/ops | yes | yes | Telegram gate audit. |
| `scripts/vps_health_board.py` | active_board | ops | yes | yes | VPS health board. |
| `scripts/weather_brain_priority_truth_backfill.py` | wrapper | ops/repair | dry-run yes; execute manual only | no | Compatibility wrapper for canonical backfill path. |
| `scripts/backfill/weather_brain_priority_truth_backfill.py` | repair_backfill | ops/repair | dry-run yes; execute manual only | no | Scoped IEM truth backfill for missed-opportunity diagnostics. |
| `scripts/backfill/README.md` | governance | ops | n/a | no | Backfill safety rules. |

## Directory Status Rules

| Directory | Default status | Safe to run? | Notes |
| --- | --- | --- | --- |
| `scripts/backfill/` | repair_backfill | dry-run by default | Backfills must not alter TG/live/risk/orders. |
| `scripts/repair/` | one_off_repair | only with operator intent | Future home for repair tools. |
| `scripts/research/` | research | case-by-case | Not production unless promoted. |
| `scripts/deploy/` | deploy_helper | case-by-case | Must document host/service target. |
| `scripts/boards/` | future_active_board_home | n/a | Do not move active boards here until runner/docs/tests support it. |

## Runner-Managed Paths

`scripts/thermal_core_live_micro_runner.sh` is the production runner manifest.
Scripts invoked from it via `run_py scripts/...` inherit status
`active_runner_stage` for Phase 1 cleanup. Do not relocate those paths until
the runner line, docs, tests, and VPS service are migrated together.

## Migration Rules

- If a script path appears in `scripts/thermal_core_live_micro_runner.sh`, keep
  the old path until the runner is migrated and smoke-tested.
- If a script path appears in docs/tests, either update the reference or keep a
  compatibility wrapper.
- New one-off scripts must not be added directly under `scripts/`; use
  `scripts/backfill/`, `scripts/repair/`, or `scripts/research/`.
