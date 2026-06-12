# Root Module Migration Plan

## Problem

The repository still has many root-level Python modules. That makes the project
harder to scan, but moving everything at once is dangerous because the bot and
analysis scripts use direct imports.

## Professional Strategy

Do not mass-move modules.

Instead:

1. Audit import dependencies and domain ownership.
2. Move one low-risk domain at a time.
3. Keep root compatibility shims while imports are migrated.
4. Run targeted tests and bot health after every batch.
5. Remove shims only after they are no longer imported.
6. Before considering shim removal, run
   `python3 scripts/root_module_wrapper_lifecycle_plan.py --no-write` and
   confirm the row is a guarded `retirement_candidate`; docs-only wrappers stay
   as compatibility surfaces until their references are deliberately updated.

## Proposed Future Package Layout

- `polymeteo/runtime/`: runtime, day state, health, bot loop.
- `polymeteo/cards/`: Telegram/card formatting and scene narrative.
- `polymeteo/sources/`: METAR, WU, TAF, PWS, upstream and source QC.
- `polymeteo/markets/`: Polymarket client, odds, market evidence.
- `polymeteo/cities/london/`: London/EGLC settlement and dual-temperature logic.
- `polymeteo/cities/paris/`: Paris Tmin/Tmax logic.
- `polymeteo/cities/turkey/`: Ankara/Istanbul logic.
- `polymeteo/evidence/`: readiness, settlement, reliability gates.
- `polymeteo/research/`: backtests, calibration, one-off studies.
- `polymeteo/operator/`: operator dashboards and product control.

## First Safe Step

Run:

```bash
python3 scripts/root_module_domain_audit.py
```

Outputs:

- `reports/analysis/root_module_domain_audit.md`
- `reports/analysis/root_module_domain_audit.csv`

Use the "First Migration Batch Candidates" section to choose the first small
domain migration.

## Current Guard

As of 2026-05-12, the root freeze is enforced by:

- `config/root_python_runtime_contracts.txt`
- `config/root_python_compatibility_wrappers.txt`
- `python3 scripts/project_structure_guard.py`
- `bash scripts/project_quality_gate.sh`

Any new root-level Python file should either move into a domain package or be
added to one of those manifests with a short review reason. Do not solve the
guard by raising a numeric limit.

## Guardrails

- Do not move `polymeteo_unified.py` first.
- Do not move live truth, threshold, alert, or settlement modules without a
  compatibility plan.
- Do not change runtime behavior during structure cleanup.
- Do not delete root shims until all imports are migrated.
