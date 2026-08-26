# Project Structure Map

Last verified: 2026-08-26.

## Root contract

The repository root has three Python files:

- `polymeteo_unified.py` — stable runtime entrypoint;
- `project_config.py` — configuration boundary;
- `project_paths.py` — canonical filesystem boundary.

All former root compatibility modules were retired after internal consumers
were migrated to direct domain imports. The structural guard fails if an
unreviewed Python file appears at root.

## Code ownership

```text
weather/source inputs
        |
        v
sources/ + evidence/ + forecast/
        |
        v
core/ + market/
        |
        v
gates/ + trading/
        |
        +----> monitoring/ and operator interfaces
```

- `core/`: shared runtime and presentation primitives;
- `forecast/`: weather and probability logic;
- `sources/`: provider-specific adapters;
- `evidence/`: truth, settlement and quality evidence;
- `market/`: market topology, quotes and repricing;
- `gates/`: safety and promotion policy;
- `trading/`: paper/live-capable execution boundaries;
- `monitoring/`: runtime/operator monitoring;
- `analysis/`, `experiments/`: non-production evaluation;
- `legacy/`: preserved legacy implementations.

## Supporting surfaces

- `scripts/`: catalogued commands and audits;
- `tests/`: regression, contract and safety coverage;
- `config/`: versioned non-secret policies;
- `docs/`: architecture, runbooks and curated evidence;
- `deploy/`, `ops/`: deployment templates;
- `work/`: internal builders/replayers without public API guarantees.

Generated data, logs, caches, runtime state and bulk reports are not source
code and remain ignored by Git.

## Enforced rules

1. Import implementation code from its canonical domain package.
2. Do not add Python files to root without an explicit runtime-contract review.
3. Do not combine structure cleanup with live-policy or trading changes.
4. Register new executable scripts in `docs/script-catalog.md`.
5. Run `bash scripts/developer_quality_gate.sh` before review.

See `docs/repo-layout.md` for file placement and
`docs/ROOT_MODULE_MIGRATION_PLAN.md` for the completed migration record.
