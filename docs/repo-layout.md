# Repository Layout

This is the canonical placement guide for new work.

## Root

The root is a small discovery and runtime surface:

- `README.md`, `CONTRIBUTING.md`, `SECURITY.md`;
- environment and dependency declarations;
- `polymeteo_unified.py`, `project_config.py`, `project_paths.py`;
- stable operator shell commands.

Do not add new Python modules, generated outputs, research notes, or one-off
scripts to the root.

## Domain code

| Path | Ownership |
| --- | --- |
| `core/` | Runtime primitives, Telegram/card presentation, shared contracts |
| `forecast/` | Weather features, models and probability calculations |
| `sources/` | Provider-specific source adapters |
| `evidence/` | Truth, settlement, verification and reliability evidence |
| `market/` | Market clients, quotes and repricing semantics |
| `trading/` | Paper/live-capable execution surfaces and trade helpers |
| `gates/` | Safety, resolution and promotion policies |
| `monitoring/` | Runtime and operator monitoring |
| `analysis/`, `experiments/` | Non-production research and evaluation |
| `legacy/` | Preserved legacy implementations; no new features |

Import from the canonical path, for example
`from evidence.project_source_reliability import ...`. Root aliases are not a
supported internal API.

## Commands and operations

| Path | Purpose |
| --- | --- |
| `scripts/` | Catalogued build, audit, research and operator commands |
| `scripts/bin/` | Canonical shell implementations |
| `scripts/backfill/`, `scripts/repair/` | Explicit repair workflows |
| `deploy/`, `ops/` | Service definitions and deployment templates |
| `work/` | Versioned builders/replayers without public API guarantees |

New executable scripts must be registered in `docs/script-catalog.md`.

## Tests, documentation and data

| Path | Purpose |
| --- | --- |
| `tests/` | Behavior, contract, safety and structure tests |
| `docs/` | Architecture, runbooks, decisions and curated evidence |
| `config/` | Versioned policies and schemas without secrets |
| `reports/analysis/` | Generated reports governed by retention rules |
| `data/`, `logs/`, `runtime/` | Ignored local/server state |

Run `bash scripts/developer_quality_gate.sh` before opening a pull request.
