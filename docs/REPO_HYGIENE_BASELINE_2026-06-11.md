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

### 3. Script Catalog Is Conservative By Design

The script catalog is already useful, but `scripts/` still contains a very
large mixed surface. The next cleanup batches should focus on:

- active board entrypoints vs pure helper modules
- repair/backfill tools with wrappers
- research/probe tooling that must remain out of runner/systemd paths

### 4. Reports Governance Exists, Retention Execution Is Still Minimal

`reports/analysis/` now has governance scaffolding, but the archive/apply
workflow is still mostly a retention framework and not yet a fully exercised
steady-state housekeeping loop.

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
