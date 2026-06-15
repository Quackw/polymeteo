# Checkpoint Batch 01 — Docs/Governance Anchor (2026-06-15)

This is the first real release-point batch for the current checkpoint effort.

Its job is simple: establish a clean, reviewed governance anchor before we
package the larger runtime-quality streams.

## Scope

This batch contains documentation and governance updates only.

Included files:

- `docs/PROJECT_STRUCTURE_MAP.md`
- `docs/repo-layout.md`
- `docs/script-catalog.md`
- `docs/REPO_STRUCTURE_RELEASE_POINT_2026-06-13.md`
- `docs/WORKTREE_CHECKPOINT_PLAN_2026-06-15.md`
- `docs/CHECKPOINT_BATCH_01_DOCS_2026-06-15.md`

## What this batch says

This batch makes the following repository truths explicit:

- the structural root-cleanup story is closed for now;
- root runtime contracts and compatibility wrappers are governed deliberately;
- the next queue is runtime/quality packaging, not blind root relocation;
- the current dirty worktree has been decomposed into named streams;
- new weather-brain helper modules are intentional packaging debt, not junk.

## What this batch does not do

This batch does **not**:

- change production entrypaths;
- move active runtime code;
- change Telegram/live/risk/order behavior;
- claim that the runtime-quality streams are already packaged.

## Why it is checkpoint-worthy

This batch is safe to anchor a release point because:

- it has no runtime side effects;
- `git diff --check` is clean for the batch files;
- `scripts/docs_inventory.py` reports clean documentation governance;
- it gives the next runtime-quality packaging work a stable written contract.

## Validation Evidence

Validation already observed during the current checkpoint pass:

- `git diff --check -- docs/PROJECT_STRUCTURE_MAP.md docs/repo-layout.md docs/script-catalog.md docs/REPO_STRUCTURE_RELEASE_POINT_2026-06-13.md docs/WORKTREE_CHECKPOINT_PLAN_2026-06-15.md`
  - result: clean
- `/Users/mac/miniforge3/bin/python3 scripts/docs_inventory.py`
  - result: `governance_missing=[]`, `large_doc_review_rows=0`,
    `stale_doc_review_rows=0`

## Next Batch

The next honest batch is **not** "everything else".

The next batch should package the main weather-brain runtime-quality stream,
including:

- go/no-go helpers and boards;
- paper simulator helpers and boards;
- strict signal helper/diagnostic boards;
- the focused tests that validate those flows.
