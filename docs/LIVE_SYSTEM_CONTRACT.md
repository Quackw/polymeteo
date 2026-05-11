# Live System Contract

Last updated: 2026-05-05

This contract defines what must remain stable for the live Polymeteo bot.

## Live Entrypoints

- `polymeteo_unified.py`: main Telegram/weather runtime.
- `scripts/run_polymeteo_unified.sh`: launch wrapper used by the manual/runtime
  process.
- `check_health.sh`: operator health check.

## Runtime Path Boundaries

All new runtime code should derive paths from `project_paths.py`:

- `project_paths.BASE_DIR`: repository root.
- `project_paths.DATA_DIR`: generated/runtime data.
- `project_paths.LOGS_DIR`: logs.
- `project_paths.RUNTIME_DIR`: heartbeat and runtime state.

Do not hardcode local absolute paths in runtime code.

## Live Health Expectations

The system is considered healthy when `./check_health.sh` reports:

- one live bot process;
- fresh heartbeat;
- minute runtime status `healthy`;
- Telegram listener fresh;
- METAR source fresh or explicitly degraded;
- trading snapshot fresh;
- preview gate fresh;
- `Detailed health: OK`.

## Change Discipline

- Live Python modules are not moved in bulk.
- New models start in shadow mode and write evidence before affecting
  BUY/WAIT/NO.
- Data cleanup starts as a dry-run report.
- Any destructive cleanup requires an explicit operator command and a recent
  health check.
- After live-facing edits, run targeted tests, structure guard, and
  `./check_health.sh`.

## Current Professional Boundaries

- Live bot/runtime: root runtime modules and `scripts/run_polymeteo_unified.sh`.
- Shadow analytics: `evidence/`, `scripts/`, `analysis/`, and selected
  `project_*` modules.
- Generated state: `data/`, `runtime/`, `logs/`, `reports/`.
- Research material: `docs/research/`.
- Heavy external projects: `external/`.
