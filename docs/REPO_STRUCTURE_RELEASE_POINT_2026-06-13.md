# Repo Structure Release Point (2026-06-13)

This note freezes the current **structural cleanup** checkpoint after the
Phase 1/2 hygiene work and the dependency-aware Phase 3 audit pass for root
`project_*.py` modules.

It is intentionally narrow: this is a statement about **repository structure
and compatibility surfaces**, not about weather-brain runtime quality or
trading/paper behavior.

## What is now structurally true

- root Python policy is explicit:
  - `config/root_python_runtime_contracts.txt`
  - `config/root_python_compatibility_wrappers.txt`
- the only true root Python runtime contracts are:
  - `polymeteo_unified.py`
  - `project_config.py`
  - `project_paths.py`
- root `project_*.py` inventory is fully classified in
  `docs/module-status.md`
- relocation-only `legacy` / `experiment` root wrappers are already in place
  and verified
- there are currently **no remaining root-module dependency migration rows**
- there are currently **no remaining root-module graph migration rows**

## Measured checkpoint

Measured from the current worktree and dry-run governance scripts:

- root `project_*.py` modules: `57`
- root Python runtime contract entries: `3`
- root Python compatibility wrapper entries: `77`
- `scripts/root_module_usage_audit.py`
  - `missing_module_status_rows=0`
  - `modules_with_python_import_refs=43`
- `scripts/root_module_relocation_plan.py`
  - `planned_modules=14`
  - `move_ready_rows=0`
  - `broken_wrapper_target_rows=0`
  - all rows are `wrapper_in_place_verify_and_keep`
- `scripts/root_module_dependency_migration_plan.py`
  - `planned_modules=0`
  - `blocking_importer_count=0`
- `scripts/root_module_graph_migration_plan.py`
  - `planned_modules=0`
  - `groups=0`
- `scripts/root_module_wrapper_lifecycle_plan.py`
  - `wrapper_rows=14`
  - `python_import_blocked_rows=0`
  - `guarded_docs_only_rows=14`
  - `missing_compatibility_guard_rows=0`

## Meaning in plain language

For the root `project_*.py` cleanup story, we are no longer in the dangerous
middle where files are half-classified and half-moved.

The safe relocation work for obvious `legacy` / `experiment` surfaces is
already done. The active root support layer is now governed as either:

1. a real root runtime contract, or
2. a compatibility wrapper with a canonical implementation somewhere else.

That means the structural cleanup batch for root `project_*.py` is effectively
closed for now. There is no honest next "move these root modules" batch
without opening a new, explicitly separate runtime/design task.

## What is still not "done"

This release point does **not** mean the whole repo is perfect.

The next queue is quality-maintenance, not structural root cleanup:

- large active-runner script review rows still exist
- large test-file review rows still exist
- reports retention/consumer cleanup is still an operational governance queue
- runtime/board repair work remains separate from repo structure work

In other words:

- **structure**: stable and governed
- **root-module migration queue**: currently empty
- **quality/runtime queue**: still active

## Next correct move

Do not reopen broad root relocation from habit.

The next correct tracks are:

1. quality-repair on concrete runtime/board problems, or
2. focused large-script / large-test review work that preserves entry paths.

If a future root cleanup batch is opened again, it should start only after a
new audit produces non-zero dependency or graph migration rows.
