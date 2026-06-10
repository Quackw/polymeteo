# Local Project Structure

## Canonical Workspace

The canonical local project is:

`/Users/mac/Projects/polymeteo`

This is the only local directory that should be treated as the Git workspace,
runtime workspace, and source of truth for development.

## Legacy Alias

`/Users/mac/Documents/Погода` is reserved as a convenience alias to the canonical
workspace. It must be a symlink, not a second working copy.

If a real folder exists there, it should be preserved as a legacy shadow folder
before the alias is created:

`/Users/mac/Documents/Погода_legacy_shadow_<timestamp>`

Legacy shadow content is evidence only. Do not merge it into runtime without a
focused review because it may contain older generated state, local reports, or
partial scripts from previous sessions.

## Directory Roles

- `data/`: local runtime/evidence state. Ignored by Git.
- `reports/`: generated analysis and audit outputs. Ignored by Git.
- `logs/`: runtime logs. Ignored by Git.
- `runtime/`: process health and heartbeat files. Ignored by Git.
- `monitoring/`: live status snapshots. Generated files are ignored; only `monitoring/README.md` is tracked.
- `docs/`: durable operating documents and project specifications. Tracked.
- `scripts/`: reusable operators/builders/auditors. Tracked unless they are local-only experiments.
- `tests/`: guardrails for source reliability, runtime safety, and project structure. Tracked.

## Path Rules

- New Python code must derive project-local paths from `project_paths.BASE_DIR`.
- Do not hard-code `/Users/mac/Documents/Погода` in executable code.
- Deployment templates may mention an absolute path, but they must be reviewed
  before use if the canonical root changes.
- Generated runtime files must not be committed unless explicitly promoted to a
  documented report/spec.

## Audit Command

Run:

```bash
python3 scripts/local_project_structure_audit.py
```

Outputs:

- `reports/analysis/local_project_structure_audit.md`
- `reports/analysis/local_project_structure_audit.csv`
- `reports/analysis/local_project_structure_audit.json`

The audit checks the canonical Git root, the legacy alias/shadow folder, and
tracked hard-coded references to the old local path.
