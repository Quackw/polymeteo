# VPS Thermal Runner Rotation Status 2026-06-17

Status: verification checkpoint. No server files were changed. No local runner
code was changed.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Scope

Reviewed active VPS runner:

```text
root@174.138.0.113:/opt/polymeteo_executor/scripts/thermal_core_live_micro_runner.sh
```

against local runner:

```text
scripts/thermal_core_live_micro_runner.sh
```

and the runtime artifact rotation helper:

```text
scripts/rotate_polymeteo_runtime_artifacts.py
```

## Runner Verdict

The local and VPS runner files are byte-identical at this checkpoint.

Evidence:

```text
89a0e7f9d5158c50eb5974f5e68968b0455fbd145184ab5b5a1311c675a61b3f  scripts/thermal_core_live_micro_runner.sh
89a0e7f9d5158c50eb5974f5e68968b0455fbd145184ab5b5a1311c675a61b3f  scripts/thermal_core_live_micro_runner.sh on VPS
```

So there is no remaining blind copy-back action for the active runner.

## Safety Classification

The runner is an active operational runner, not cleanup debris.

Protective defaults already present locally and on the VPS:

- `POLYMETEO_AUTO_BOT_ENABLED=false`
- `POLYMETEO_AUTO_BOT_MODE=shadow`
- `POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false`
- `POLYMETEO_LIVE_TRADING_ENABLED=false`
- `POLYMETEO_LIVE_TRADING_CONFIRM=` is cleared
- `POLYMETEO_LIVE_TOTAL_BUDGET_USD` defaults to `0`
- candidate generation is skipped unless explicitly allowed
- auto bot is skipped unless explicitly allowed
- upper-NO combined alerts are skipped unless explicitly allowed
- live fill alerts are skipped unless explicitly allowed

These defaults are stricter than the older runner diff and do not weaken live,
risk, or Telegram gates.

## Runtime Artifact Rotation

The runner can call:

```text
scripts/rotate_polymeteo_runtime_artifacts.py --apply
```

when its refresh interval is due.

This is data mutation, but it is retention-control mutation, not trading
mutation. The helper policy is:

- report-only by default when run without `--apply`;
- with `--apply`, copy oversized files to `archive/runtime_artifacts/*.gz`;
- then truncate the original path in place so active writers keep the same
  inode;
- preserve CSV headers when rotating CSV files;
- write `reports/analysis/runtime_artifact_rotation.json`;
- write `reports/analysis/runtime_artifact_rotation.md`.

Current VPS rotation report:

```text
generated_at_utc=2026-06-17T12:24:42+00:00
mode=apply
oversized_files=0
rotated_files=0
errors=0
```

So the latest VPS apply-mode check did not rotate or truncate any file.

## Cleanup Rule

Do not delete, split, rename, or disable the runner as part of repo cleanup.

Do not delete `archive/runtime_artifacts/` contents until a separate retention
inventory proves:

1. every archive maps back to a known source path;
2. the source file after rotation still exists or has an intentional successor;
3. the archive is no longer needed for replay, audit, paper closeout, or source
   truth investigation.

For future cleanup, treat artifact rotation as a governed retention mechanism,
not as junk generation.

## Test Coverage Already Present

Relevant focused local tests include:

- `tests/test_thermal_core_live_micro_runner_safety.py`
- `tests/test_rotate_polymeteo_runtime_artifacts.py`

These cover live-disabled runner defaults, env gates, runner phase ordering,
rotation placement after the cycle boards, dry-run behavior, gzip copy,
in-place truncation, CSV header preservation, and glob expansion.

## Next Cleanup Impact

For the cleanup queue:

- runner copy-back is closed;
- runtime artifact rotation is classified as guarded retention control;
- remaining VPS dirty-tree work should move to server-only archives/backups and
  other modified active files, one family at a time.
