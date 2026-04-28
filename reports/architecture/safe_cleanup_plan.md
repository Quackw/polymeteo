# Safe Cleanup Plan

Generated: 2026-04-28

## Principle

Cleanup must reduce cognitive noise without breaking the live weather bot, runtime persistence, settlement evidence, or trading-prep layers.

## Horizon A: Immediate Safe Actions

Allowed now:

- Remove Python cache folders: `.pycache/`, `.pycache_tmp/`, `.pycache_local/`, `__pycache__/`.
- Remove loose compiled bytecode: `*.pyc`, `*.pyo`.
- Create architecture report folder: `reports/architecture/`.
- Create navigation shell: `reports/index.md`, `reports/current/README.md`, `reports/archive/README.md`.
- Create local-heavy manifest notes before moving anything.

Not allowed in Horizon A:

- Move root Python modules.
- Move `data/`, `runtime/`, `logs/`, `external/`, `trader/`.
- Delete raw archives or historical reports.

## Horizon B: Controlled Shell Cleanup

Do only after Horizon A reports are reviewed:

- Create semantic `data/` bucket plan:
  - `data/runtime/`
  - `data/raw/`
  - `data/processed/`
  - `data/archive/`
- Add manifests for heavy local assets:
  - `local_artifacts/external_manifest.md`
  - `local_artifacts/trader_manifest.md`
- Add `reports/current/` index for daily operator docs.
- Move old reports only by theme/date after a report index confirms they are not used by active tests or scripts.
- Keep compatibility symlinks or wrapper paths if any script expects old locations.

## Horizon C: Deferred Code Migration

Only after import review + full test pass:

1. Market/evidence package:
   - future home: `evidence/market/`
   - examples: `project_polymarket_client.py`, `project_market_*`, CLOB factories.
2. Settlement/city evidence package:
   - future home: `evidence/cities/`
   - examples: `project_london_*`, `project_paris_tmin_*`, `project_ankara_*`.
3. Monitoring/source reliability package:
   - future home: `monitoring/sources/`
   - examples: `project_source_*`, reliability hardening modules.
4. Analysis package:
   - future home: `analysis/`
   - examples: old one-off audits, research scripts.

Each batch must follow:

- dependency review
- compatibility wrapper or import update
- targeted tests
- full test suite
- smoke check for bot startup/import

## Validation Checklist

After any cleanup:

- `python3 -m unittest discover -s tests -p 'test_*.py'`
- `PYTHONPYCACHEPREFIX=/private/tmp/polymeteo_pycache python3 -m py_compile ...`
- check `git status --short`
- confirm no runtime schema or live command route changed

## Current Recommendation

Proceed with Horizon A only. The live import graph is too dense for automatic code migration right now.
