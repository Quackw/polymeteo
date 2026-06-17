# Repo Layout

This document defines the safe home for project files. It is a governance map,
not a migration mandate. Phase 1 cleanup must not rename production entrypoints
or active import paths.

Before adding new scripts, reports, experiments, root modules, or cleanup
batches, follow `docs/REPO_GOVERNANCE_CONTRACT.md`.

## Active Code

| Path | Purpose | Cleanup rule |
| --- | --- | --- |
| `/` root `project_*.py` | Legacy-active project modules and operator entrypoints | Classify first; do not move without wrapper and smoke tests |
| `forecast/` | Weather, nowcast, TAF, probability, and model logic | Active package; normal code review only |
| `core/` | Shared normalization, time, and lesson helpers | Active package; normal code review only |
| `market/` | Polymarket clients, scanners, quote evidence | Active package; no broad relocation |
| `evidence/` | Settlement, truth, verification, and readiness helpers | Active package; canonical home for audit/truth support moved off root |
| `sources/` | Source-specific settlement, history, and upstream confirmation helpers | Active package; use for canonical source/truth adapters moved off root |
| `gates/` | Runtime and threshold guardrails | Active safety layer; no relocation in Phase 1 |
| `trading/` | Sizing/interface helpers | Active code, but not a permission to trade |
| `scripts/weather_brain_*.py` | Active weather-brain boards and diagnostics | Keep old paths until runner/docs/tests are migrated |
| `scripts/thermal_core_*.py` | Active thermal-core jobs and paper/live-adjacent boards | Keep old paths until runner/docs/tests are migrated |

Root Python governance is intentionally split:

- `config/root_python_runtime_contracts.txt`: files that still genuinely belong
  at root for runtime/operator reasons.
- `config/root_python_compatibility_wrappers.txt`: files that stay at root only
  as compatibility aliases to canonical implementations under `core/`,
  `legacy/`, `gates/`, `trading/`, or `experiments/`.
- root shell helpers may also remain at `/` as stable operator-facing
  compatibility entrypoints even when their canonical implementation has moved
  under `scripts/bin/`.

## Operational Scripts

| Path | Purpose | Cleanup rule |
| --- | --- | --- |
| `scripts/backfill/` | Scoped repair/backfill tools | Preferred home for new backfills |
| `scripts/bin/` | Canonical operator shell entrypoints and extracted root shell logic | Prefer this over adding new operational shell logic at `/` |
| `scripts/repair/` | One-off repair tools | Use only with explicit operator intent |
| `scripts/research/` | Experiments and diagnostics | Must not be wired into systemd/runner without promotion |
| `scripts/deploy/` | Deploy/service helpers | Must document target host and service |
| `scripts/boards/` | Future board home | Do not move active boards here until wrappers and runner references exist |
| `experiments/` | Top-level non-production implementation modules with compatibility wrappers | Never call from production runners without promotion |

## Generated and Runtime Data

| Path | Purpose | Cleanup rule |
| --- | --- | --- |
| `reports/analysis/` | Generated JSON/CSV/MD boards | Mostly ignored; tracked README/manifest only |
| `reports/analysis/current/` | Future canonical latest outputs | Empty scaffold for now |
| `reports/analysis/archive/` | Future archived generated reports | Empty scaffold for now |
| `data/` | Runtime state, journals, quote caches, source snapshots | Ignored; do not commit generated state |
| `runtime/`, `logs/`, `runtime-passive/`, `logs-passive/` | Local/server runtime artifacts | Ignored; do not commit |
| `backups/`, `archive/` | Historical recovery material | Ignored by default unless explicitly curated |

## Documentation and Tests

| Path | Purpose | Cleanup rule |
| --- | --- | --- |
| `docs/` | Operator policy, runbooks, architecture and migration plans | Keep tracked and reviewed |
| `docs/architecture/` | Canonical home for stable architecture/governance notes moved from root | Prefer this over adding new architecture notes at `/` |
| `docs/archive/root-status/` | Historical root status/integration snapshots moved from root | Keep as tracked historical docs; use root stubs only for compatibility |
| `docs/operations/` | Operational planning and monitoring docs moved from root | Use for durable non-runtime ops notes, not generated monitoring outputs |
| `docs/product/` | Product overviews and operator-facing capability summaries moved from root | Use for stable product description docs rather than runtime instructions |
| `docs/strategy/` | Trading/operator strategy references moved from root | Use for durable strategy manuals and market-playbook docs |
| `docs/workspaces/` | Workspace-specific environment and worktree contracts moved from root | Use for canonical worktree/environment notes rather than ad hoc root files |
| `tests/` | Safety and behavior tests | Keep alongside old entrypoints until migration is complete |
| `scripts/README.md` | Active script notes | Update when stable entrypoints change |
| `docs/ROOT_SURFACE_STATUS.md` | Root non-`project_*.py` surface inventory | Use before any root cleanup batch |

`scripts/docs_inventory.py` is the read-only governance check for `docs/`.
It reports required governance docs, total doc LOC/size, largest docs, archive
docs, and stale/large review rows. These are planning signals only; do not
delete or archive documentation from inventory alone.

`scripts/tests_inventory.py` is the read-only governance check for `tests/`.
It reports required hygiene tests, test LOC/size, test function counts, largest
test files, and large/huge review rows. Use it to plan test-suite splits without
weakening behavior coverage.

`scripts/repo_hygiene_status_board.py` aggregates the read-only hygiene
inventories into one status board. It is allowed to fail the quality gate only
on blockers; review/bloat rows remain planning signals for controlled batches.

## Architecture Tags

- `ARCH_TAG: parked` means the module is intentionally retained as a frozen or
  fallback surface. It can be excluded from active migration, but it is not an
  automatic delete/archive candidate just because import reachability is zero.
- `ARCH_ROLE:` should explain why a parked, legacy, shadow, or support module
  exists. Cleanup tools may use it as audit context, not as permission to run
  or promote the module.
- A module referenced by path from a runner, shell script, or runbook is still
  operationally reachable even when Python import reachability is zero. Treat it
  as an entrypoint until the runner/script reference is retired.

## Phase Rules

- Phase 1: docs, manifests, wrappers, and explicit ignore rules only.
- Phase 2: relocate only confirmed one-off, generated, or non-production tools.
- Phase 3: move active code only after dependency audit, wrappers, and smoke tests.

## Verified Baseline (2026-06-11)

This baseline is evidence from the current worktree after the test-suite
de-bloat cleanup batch:

- `scripts/tests_inventory.py`: `large_test_review_rows=0`,
  `huge_test_review_rows=0`
- `scripts/repo_hygiene_status_board.py`:
  `overall_status=clean`, `total_review_rows=0`
- tracked Python cache artifacts in git: `0`
- root `project_*.py` files still present at the repo root: `57`
- reports archive dry-run:
  `planned_rows=467`, `move_ready_rows=0`,
  `consumer_referenced_rows=126`, `unreferenced_rows=341`
- reports consumer-reference dry-run:
  `active_code_reference_rows=0`,
  `script_or_analysis_reference_rows=57`, `soft_reference_rows=60`
- reports script-consumer dry-run:
  `runner_or_systemd_edges=0`, `candidate_migration_edges=36`,
  `analysis_module_edges=11`
- script bloat dry-run:
  `review_rows=0`, `huge_review_rows=0`
- root module relocation dry-run:
  `planned_modules=14`, `move_ready_rows=0`,
  `wrapper_required_rows=14`, `broken_wrapper_target_rows=0`

Important interpretation:

- test-bloat cleanup is complete for the current review queue, but that does
  **not** mean root-module migration is done;
- script bloat cleanup is complete for the current review queue; future script
  work is catalog/ownership governance unless a new large script appears;
- reports cleanup is waiting on script/analysis consumer migration,
  soft-reference review, and retention age, not on a missing bulk move;
- the script/analysis reports layer currently has no runner/systemd edges, so
  future report-consumer migration can avoid production runner paths;
- the repo root still contains a large number of active and historical
  operational surfaces, so Phase 2/3 cleanup must stay controlled;
- local ignored runtime clutter may still exist on disk at the root
  (`day_state.json`, logs, ad hoc scratch files), but ignored local files are
  not archive/delete candidates until they are classified as generated,
  operator-owned, or obsolete.
- that classification now comes from `scripts/project_structure_guard.py`,
  which separates root ignored files into `generated_runtime_state`,
  `local_operator_log`, `local_scratch_reference`, and
  `local_secret_config`, with root ignored directories reported separately.

## Structural Release Point (2026-06-13)

The next dependency-aware Phase 3 audit pass closed the current root
`project_*.py` migration queue:

- `scripts/root_module_dependency_migration_plan.py`:
  `planned_modules=0`, `blocking_importer_count=0`
- `scripts/root_module_graph_migration_plan.py`:
  `planned_modules=0`, `groups=0`
- `scripts/root_module_wrapper_lifecycle_plan.py`:
  `wrapper_rows=14`, `python_import_blocked_rows=0`,
  `guarded_docs_only_rows=14`

Interpretation:

- the obvious `legacy` / `experiment` root relocations are already complete;
- the remaining root Python surface is governed as either runtime contract or
  compatibility wrapper;
- the next repo-order queue is no longer "move more root modules", but
  quality-maintenance on large scripts, large tests, and reports/runtime
  governance.

See `docs/REPO_STRUCTURE_RELEASE_POINT_2026-06-13.md` for the explicit
checkpoint.
