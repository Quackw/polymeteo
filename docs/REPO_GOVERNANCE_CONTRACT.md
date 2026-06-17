# Repo Governance Contract

This contract keeps Polymeteo from drifting back into mixed experimental,
runtime, and production surfaces. It is intentionally short and mandatory for
new work.

## Rule 0: Safety First

No repo-cleanup, refactor, diagnostic, or quality batch may:

- enable live trading;
- change risk limits;
- place orders;
- weaken Telegram/live gates;
- rename production entrypoints without a compatibility wrapper and smoke
  tests.

If a change needs any of those actions, it is not repo hygiene. Open a separate
operator-approved runtime task.

## New File Placement

Use the first matching home:

| New thing | Required home |
| --- | --- |
| Production/runtime entrypoint | Existing path, unless a migration plan and wrapper exist |
| Weather-brain or thermal-core active board | Existing `scripts/weather_brain_*.py` or `scripts/thermal_core_*.py` path until runner references are migrated |
| Backfill or repair tool | `scripts/backfill/` or `scripts/repair/` |
| One-off experiment or diagnostic | `scripts/research/` or `experiments/` |
| Deploy/service helper | `scripts/deploy/` with target/service notes |
| Generated board/report output | `reports/analysis/`, ignored unless explicitly curated |
| Stable architecture or governance note | `docs/` or `docs/architecture/` |
| Runtime state/cache/log | `data/`, `runtime/`, or `logs/`; never commit it |
| Root Python module | Avoid. Use package homes unless listed in root runtime contracts |

Do not add new operational files to the repository root unless the file is a
documented compatibility wrapper or a listed runtime contract.

## Mandatory Metadata

Every new durable script must have one of these:

- an entry in `docs/script-catalog.md`, or
- a clear temporary location under `scripts/research/` with no runner/systemd
  references.

Every new durable root module must be represented in one of:

- `config/root_python_runtime_contracts.txt`;
- `config/root_python_compatibility_wrappers.txt`;
- `docs/module-status.md`.

Every curated report under `reports/analysis/` must be represented in
`reports/analysis/manifest.csv`. All other report outputs stay generated and
ignored.

## Experiment Promotion

An experiment can become active only after all are true:

1. It has an owner/status in the catalog or module inventory.
2. All old paths that users/runners may call are preserved by wrappers.
3. `rg` shows no unreviewed runner, test, doc, cron, or systemd references to
   the old behavior.
4. Focused tests and both safety smokes pass:
   - `/Users/mac/miniforge3/bin/python3 -m pytest <focused tests>`
   - `bash scripts/runner_safety_smoke.sh`
   - `bash scripts/money_weather_brain_smoke.sh`
5. VPS deploy, if needed, copies only changed files and rebuilds only relevant
   reports.

## Cleanup Rules

- Prefer dry-run inventory scripts before moving, deleting, or archiving.
- Do not delete reports just because they are old; use manifest and retention
  tooling.
- Do not move active runner paths just because Python import reachability is
  zero; shell, docs, cron, and systemd references count.
- Do not split a large script unless the extracted helper is pure or has a
  documented side-effect boundary.
- Keep compatibility wrappers until their lifecycle plan says they are safe to
  retire.

## Required Pre-Commit Check

Before committing hygiene, structure, runtime-board, or diagnostic changes:

```bash
git status --short
/Users/mac/miniforge3/bin/python3 -m pytest <focused tests>
bash scripts/runner_safety_smoke.sh
bash scripts/money_weather_brain_smoke.sh
```

If the change touches only docs, replace focused tests with:

```bash
python3 scripts/docs_inventory.py
```

If any command fails, fix or explicitly record why the batch is not ready.

## Current Checkpoint

As of the 2026-06-13 structure release point:

- root-module structural cleanup is closed for now;
- remaining root modules are governed as runtime contracts or compatibility
  wrappers;
- broad repo cleanup should not be reopened without a new non-zero audit queue;
- the next work should be focused runtime/quality repair or targeted
  large-script/test/report governance.

See also:

- `docs/repo-layout.md`
- `docs/script-catalog.md`
- `docs/module-status.md`
- `docs/REPO_STRUCTURE_RELEASE_POINT_2026-06-13.md`
