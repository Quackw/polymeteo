# Root Surface Status

Verified on 2026-08-26 after the dependency-aware package migration.

## Python

Only these tracked Python files remain in the repository root:

| Path | Role |
| --- | --- |
| `polymeteo_unified.py` | Stable application/runtime entrypoint |
| `project_config.py` | Environment/configuration contract |
| `project_paths.py` | Canonical path contract |

Compatibility wrappers: **0**. Unexpected root Python modules: **0**.

## Operator shell entrypoints

The small root shell files remain intentionally discoverable for operators:

- `run_bot.sh`, `stop_bot.sh`, `restart_bot.sh`;
- `check_health.sh`, `auto_restart.sh`, `bot_supervisor.sh`.

Their implementation lives under `scripts/bin/`; the root files are stable
operator commands rather than application modules.

## Support files

README, contribution/security policy, dependency files, environment templates,
and the station database remain at root because developers need them before
Python starts. Generated state, logs, reports, caches, secrets, and local data
remain ignored.

The executable guard is `python3 scripts/project_structure_guard.py`.
