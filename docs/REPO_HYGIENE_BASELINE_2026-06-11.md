# Repo Hygiene Baseline (2026-06-11)

This document freezes the current measured repo-hygiene baseline after the
focused test de-bloat batch. It is a planning artifact for the next cleanup
phases, not a declaration that the full migration is complete.

## Verified Current State

Evidence taken from the current worktree:

- `scripts/tests_inventory.py`
  - `large_test_review_rows=0`
  - `huge_test_review_rows=0`
- `scripts/repo_hygiene_status_board.py`
  - `overall_status=clean`
  - `total_review_rows=0`
- tracked `__pycache__/` / `*.pyc` artifacts in git: `0`

Additional dry-run evidence from the post-baseline cleanup pass:

- `scripts/reports_analysis_inventory.py`
  - `files=2089`
  - `total_size_bytes=657454083`
  - `large_file_review_rows=0`
  - `archive_candidates=0`
  - `governance_missing=[]`
  - `by_retention_class={'30d': 1524, '90d': 467, 'keep': 98}`
- `scripts/reports_analysis_archive_plan.py`
  - `planned_rows=467`
  - `move_ready_rows=0`
  - `review_required_rows=467`
  - `consumer_referenced_rows=126`
  - `unreferenced_rows=341`
  - `next_unreferenced_archive_candidate_days=34.22`
- `scripts/reports_analysis_consumer_reference_review.py`
  - `referenced_rows=126`
  - `active_code_reference_rows=0`
  - `script_or_analysis_reference_rows=57`
  - `soft_reference_rows=60`
  - `candidate_after_reference_review_rows=56`
- `scripts/reports_analysis_script_consumer_review.py`
  - `consumer_edges=59`
  - `unique_reports=57`
  - `unique_consumers=25`
  - `runner_or_systemd_edges=0`
  - `candidate_migration_edges=36`
  - `analysis_module_edges=11`
  - consumer-level summary output:
    `reports/analysis/reports_analysis_script_consumer_summary.csv`
- `scripts/script_catalog_inventory.py`
  - `tracked_scripts=708`
  - `large_script_review_rows=0`
  - `huge_script_review_rows=0`
  - `uncataloged=0`
  - `stale_direct_catalog_entries=0`
- `scripts/script_bloat_review_plan.py`
  - `review_rows=0`
  - `huge_review_rows=0`
- `scripts/root_module_usage_audit.py`
  - `root_project_modules=57`
  - `missing_module_status_rows=0`
  - `modules_with_python_import_refs=43`
- `scripts/root_module_relocation_plan.py`
  - `planned_modules=14`
  - `move_ready_rows=0`
  - `wrapper_required_rows=14`
  - `broken_wrapper_target_rows=0`
  - `recommended_action=wrapper_in_place_verify_and_keep`

## Structural Counts

- root files on disk: `127`
- root `project_*.py` modules: `57`
- tracked scripts (`scripts/*.py`, `scripts/*.sh`, `scripts/backfill/*`): `709`
- tracked docs under `docs/`: `65`
- tracked governance / curated files under `reports/analysis/`: `6`

These counts are not defects by themselves. They define the blast radius for
future controlled cleanup.

## What Is Already In Place

Governance guardrails already exist and are tracked:

- [docs/repo-layout.md](/Users/mac/Projects/polymeteo/docs/repo-layout.md)
- [docs/module-status.md](/Users/mac/Projects/polymeteo/docs/module-status.md)
- [docs/script-catalog.md](/Users/mac/Projects/polymeteo/docs/script-catalog.md)
- [reports/analysis/README.md](/Users/mac/Projects/polymeteo/reports/analysis/README.md)
- [reports/analysis/manifest.csv](/Users/mac/Projects/polymeteo/reports/analysis/manifest.csv)

Controlled compatibility handling is also in place for at least one scoped
operational backfill path:

- [scripts/weather_brain_priority_truth_backfill.py](/Users/mac/Projects/polymeteo/scripts/weather_brain_priority_truth_backfill.py)
- [scripts/backfill/weather_brain_priority_truth_backfill.py](/Users/mac/Projects/polymeteo/scripts/backfill/weather_brain_priority_truth_backfill.py)

## Confirmed Remaining Structural Debt

### 1. Root Surface Is Still Too Wide

The repository root still mixes:

- active entrypoints
- active helpers
- manual operator scripts
- historic notes / markdown
- local ignored runtime/state files on disk

That is manageable, but it is still a cognitive and operational burden.

### 2. Root `project_*.py` Migration Is Not Done

`docs/module-status.md` classifies the root `project_*.py` layer, but the files
still physically live at the root. This is expected for Phase 1, but it remains
one of the largest structural cleanup fronts.

Current relocation evidence is conservative: the existing relocation plan finds
14 already-relocated compatibility wrappers with valid targets and no move-ready
root modules. The remaining root module work is dependency migration planning,
not a safe bulk move.

Follow-up clarification from the next Phase 3 batch: those root Python surfaces
are now governed by two explicit manifests instead of one mixed allowlist:

- `config/root_python_runtime_contracts.txt`
- `config/root_python_compatibility_wrappers.txt`

That does not remove wrappers yet; it makes the remaining root policy legible.

### 3. Script Catalog Is Conservative By Design

The script catalog is already useful, but `scripts/` still contains a very
large mixed surface. The next cleanup batches should focus on:

- active board entrypoints vs pure helper modules
- repair/backfill tools with wrappers
- research/probe tooling that must remain out of runner/systemd paths

Current script-bloat evidence shows no large or huge script review rows. That
means the next script work should be catalog accuracy and ownership, not another
split batch.

### 4. Reports Governance Exists, Retention Execution Is Still Minimal

`reports/analysis/` now has governance scaffolding, but the archive/apply
workflow is still mostly a retention framework and not yet a fully exercised
steady-state housekeeping loop.

Current reports archive evidence shows no move-ready rows. Active code
references have been promoted into `reports/analysis/manifest.csv` as `keep`.
The next reports cleanup front is script/analysis consumer migration plus
soft-reference review; importantly, the script/analysis layer currently has
`runner_or_systemd_edges=0`, so it can be handled without touching runner paths.

## Confirmed Non-Issues

- tracked Python cache artifacts are not present in git;
- generated/runtime paths are already widely ignored by `.gitignore`;
- the current test review queue is clean after the split batch;
- current cleanup work did not require changing production/paper/TG entrypaths.

## Next Controlled Cleanup Front

The highest-value next cleanup batch is:

1. inventory and classify non-`project_*.py` root files into:
   - active runtime entrypoints
   - operator docs/contracts
   - local ignored runtime/state noise
   - legacy/manual helpers
2. refine the script catalog around actual runner-facing vs research-only paths;
3. exercise reports retention tooling in dry-run mode and identify the first
   genuinely move-ready archive candidates;
4. only after that, plan the first narrow root-module relocation batch with
   wrappers and smoke coverage.

As of this baseline update, the immediate safe next action is **not** another
move/split. It is to convert the dry-run findings into policy:

1. migrate the 36 direct/pattern script consumer edges to manifest/current
   pointers in controlled batches;
2. let the 341 unreferenced report rows age into the 90-day archive window, or
   manually mark a smaller set with explicit operator approval;
3. review the 11 remaining analysis-module edges with owners before archive;
4. use the consumer-level queue to work one consumer at a time, starting with
   LTAC enrichment tooling, London operational watch outputs, and remaining
   direct-catalog simulation/replay scripts;
5. review the 56 soft-reference rows as the first practical archive queue;
6. keep the 14 root wrappers in place and verify them periodically;
7. keep script bloat at zero by requiring new large scripts to enter
   `docs/script-catalog.md` with owner and safe-run notes.
