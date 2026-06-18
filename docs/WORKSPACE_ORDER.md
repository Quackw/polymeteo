# Workspace Order

Last updated: 2026-05-05

This file is the practical map for keeping Polymeteo organized without breaking
the live bot.

## Live Runtime

Keep these stable unless a dedicated migration task includes import checks,
targeted tests, health checks, and a live smoke run:

- `polymeteo_unified.py`
- `telegram_weather_card.py`
- `card_renderers.py`
- `bot_route_maps.py`
- `project_runtime.py`
- `project_config.py`
- `project_paths.py`
- `runtime_preview_gate.py`
- root `project_*.py` modules that are already listed as no-touch in
  `docs/PROJECT_STRUCTURE_MAP.md`

## Shadow And Research Code

Use these areas for non-live experiments:

- `analysis/`: static audits and report-only diagnostics.
- `scripts/`: repeatable operators, backfills, calibration jobs, and checks.
- `evidence/`: source quality, model performance, and calibration support.
- `tests/`: characterization and regression coverage.

New model experiments should start in shadow mode and write evidence before
they influence BUY/WAIT/NO decisions.

## Local Runtime Data

These paths are runtime-owned or generated and should stay out of git:

- `data/`
- `runtime/`
- `logs/`
- `reports/`
- `backups/`
- `external/`
- `trader/`
- local virtual environments

`external/poly-market-backtesting` is a compatibility symlink to
`/Users/mac/Documents/PolymeteoExternal/poly-market-backtesting`, so the heavy
Node/TS workspace is no longer physically stored inside the live Polymeteo
folder.

`trader` is also a compatibility symlink to
`/Users/mac/Documents/PolymeteoExternal/trader`, keeping the separate trading
surface out of the live weather workspace while preserving old operator paths.

Do not move live state files while the bot is running unless the runtime path is
changed and smoke-tested.

## Research Papers

Research PDFs live under `docs/research/papers/` and are ignored by git. Keep a
tracked summary in `docs/research/README.md` so the ideas are searchable without
committing large or licensed paper files.

## Cleanup Rules

- Do not mass-move root Python modules.
- Do not mix research artifacts into the repository root.
- Promote only durable documentation into `docs/`.
- Keep generated data and reports disposable.
- Prefer small cleanups that preserve import paths over broad reorganizations.

## Operator Checks

- `python3 scripts/project_structure_guard.py`: verifies root structure and
  tracked-junk policy.
- `python3 scripts/audit_runtime_artifacts.py`: dry-run report for generated
  data, reports, logs, and heavy external folders. Writes
  `reports/analysis/runtime_artifact_audit.{md,csv,json}`.
- `python3 scripts/archive_runtime_artifacts.py`: dry-run archive plan for
  conservative disposable runtime artifacts; writes a batch
  `dry_run_manifest.jsonl` and `summary.json` under
  `archive/runtime_artifacts/`.
- `python3 scripts/runtime_artifact_cleanup_plan.py`: dry-run plan for the
  remaining artifact layer after safe runtime/log archiving; writes
  `reports/analysis/runtime_artifact_cleanup_plan.{md,csv,json}` and requires a
  separate operator decision before compression, pruning, or lock removal.
- `./check_health.sh`: verifies live runtime health after any cleanup-facing
  change.
- `docs/EXTERNAL_WORKSPACE_POLICY.md`: rules for keeping large external
  projects out of the live bot workspace.
