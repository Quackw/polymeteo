# Project Review Readiness

Last updated: 2026-05-12

This document is the reviewer-facing checklist for Polymeteo. It explains what
is safe to inspect, what is intentionally local/runtime-only, and which command
must pass before a branch is promoted.

## Canonical Workspace

- Local canonical path: `/Users/mac/Projects/polymeteo`
- Compatibility path: `/Users/mac/Documents/Погода` symlinked to the canonical path
- Server path: `/opt/polymeteo`
- Current deployment branch: `codex/deployment-cleanup`

## Hard Safety Boundaries

- `.env` files are local only and must never be committed.
- `data/`, `reports/`, `runtime/`, `logs/`, `backups/`, model checkpoints, PDFs,
  and local research downloads are ignored by default.
- Live trading remains disabled unless a separate live-trading task explicitly
  changes the environment and readiness gates:
  `POLYMETEO_LIVE_TRADING_ENABLED=false`.
- Generated state writes must be atomic when they can affect runtime continuity.

## Quality Gate

Run the quick gate before pushing or deploying:

```bash
POLYMETEO_PYTHON_BIN=/Users/mac/.venvs/polymeteo2/bin/python bash scripts/project_quality_gate.sh
```

Run the full gate before merging larger changes:

```bash
POLYMETEO_PYTHON_BIN=/Users/mac/.venvs/polymeteo2/bin/python bash scripts/project_quality_gate.sh full
```

The gate checks:

- `.env` is not tracked.
- Python caches are not tracked.
- `git diff --check` is clean.
- all tracked Python files compile.
- root-level Python files are covered by
  `config/root_python_runtime_contracts.txt` and
  `config/root_python_compatibility_wrappers.txt`.
- deployment smoke tests pass.
- optional full pytest passes in `full` mode.

Last local verification on 2026-05-12:

- quick quality gate: passed
- full pytest: `1252 passed, 4 skipped`
- deployment smoke subset: `54 passed`

## Root Module Policy

The root still contains legacy direct-import modules. That is not ideal, but it
is intentional for runtime safety. New root Python files are blocked by the
structure guard unless they are explicitly reviewed into either
`config/root_python_runtime_contracts.txt` or
`config/root_python_compatibility_wrappers.txt`.

Future cleanup should move one domain at a time, with compatibility shims and
targeted tests. Do not mass-move runtime modules.

## Local Research Papers

Research PDFs live in `docs/research/papers/` and are ignored. Durable
takeaways belong in `docs/research/README.md` or a named design note.

## Runtime State Policy

Runtime truth and trading/replay memory are operational data, not source code.
They must be synchronized to servers with explicit rsync/data-sync plans, never
by committing bulk generated files to Git.
