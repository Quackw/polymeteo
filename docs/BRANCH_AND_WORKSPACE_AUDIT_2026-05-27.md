# Branch And Workspace Audit 2026-05-27

## Current Product Base

- Active branch: `main`
- Remote tracking: `origin/main`
- Current product commit: `0daaf36 Merge pull request #4 from Quackw/codex/product-integration-reviewed`
- Working tree status: clean at audit time
- Integration branch already merged through PR #4:
  - `codex/product-integration-reviewed`
  - local source branch: `codex/product-integration`

`main` is now the product trunk. New work should start from `main` in focused `codex/...` branches and return through PRs after tests.

## Branch Map

### Product Trunk

| Branch | Status | Action |
| --- | --- | --- |
| `main` | Synced with `origin/main` | Keep as protected product branch. Do not use for experiments. |

### Completed Safety/Integration Branches

| Branch | Status | Action |
| --- | --- | --- |
| `codex/product-integration` | Merged into `main` | Keep short term as local reference, then delete after one more stable product checkpoint. |
| `origin/codex/product-integration-reviewed` | Merged into `main` by PR #4 | Safe to delete remote after confirming GitHub no longer needs it. |
| `codex/product-cleanup-2026-05-27` | Checkpoint branch at `9060f0c` | Keep as safety restore point. |

### Merged Local Archive Branches

All local branches are currently merged into `main`; `git branch --no-merged main` returned no branches.

| Branch | Commit | Action |
| --- | --- | --- |
| `autopower` | `77a4ee4` | Archive/delete later if no separate worktree depends on it. |
| `post_peak_upper_NO` | `77a4ee4` | Archive/delete later. |
| `upper_bucket_NO_lag_early` | `77a4ee4` | Archive/delete later. |
| `Города` | `77a4ee4` | Archive/delete later. |
| `trampsay` | `0dfe2cc` | Archive/delete later after checking whether legacy Polymarket fixes are still useful. |
| `codex/deployment-cleanup` | `797bef7` local, `origin/codex/deployment-cleanup` at `2d5a743` | Needs compare before deletion because local is ahead of remote. |
| `codex/runtime-monitoring-hygiene-20260428` | `84643a2` | Archive/delete later. |
| `codex-github-safe-backup-20260428` | `3c94d2a` | Keep as historical backup unless storage cleanup requires deletion. |

### Active Worktree Branches With Uncommitted Work

Do not delete these folders or branches until their changes are either intentionally merged, checkpointed, or discarded.

| Worktree | Branch | State | Action |
| --- | --- | --- | --- |
| `/Users/mac/Projects/polymeteo-confirmed-lag` | `codex/confirmed-bucket-lag-strategy` | Modified YES LP repricing/exit monitor files plus subtype audit files | Review as a focused strategy branch. |
| `/Users/mac/Projects/polymeteo-goroda` | `codex/goroda` | Many untracked city onboarding/audit scripts and tests; folder size about `1.2G` | Treat as a city-program workspace; checkpoint before cleanup. |
| `/Users/mac/Projects/polymeteo-operator-lesson-chat` | `codex/operator-lesson-chat` | `.gitignore` modified plus operator lesson reports/scripts/tests | Review as operator-learning feature branch. |
| `/Users/mac/Projects/polymeteo-post-peak-upper-no` | `codex/post-peak-upper-no-strict` | Modified review package plus strict readiness/corridor/audit files | Review as post-peak Upper NO safety branch. |
| `/Users/mac/Projects/polymeteo-upper-no` | `codex/post-peak-upper-no-micro-live` | Untracked loss-flat layer audit files | Small focused branch; checkpoint or fold into strict branch. |
| `/Users/mac/Projects/polymeteo-upper-no-corridor` | `upper-no-micro-live-corridor` | Modified early executor/exit/review files plus several audit/runner scripts/tests | High-value but risky live-adjacent branch; checkpoint before any cleanup. |
| `/Users/mac/Projects/polymeteo-yes-lp-v2` | `codex/yes-lp-v2-shadow-lab` | Modified auto-live/runner/YES LP monitor files plus v2 shadow lab files | High-value but live-adjacent branch; checkpoint and safety-review first. |

### Clean Worktree Branches

| Worktree | Branch | Action |
| --- | --- | --- |
| `/Users/mac/Projects/polymeteo-command-center` | `codex/thermal-core-command-center` | Clean; can archive/delete worktree after confirming no manual notes outside git. |

### Detached Codex Worktrees

- Location: `/Users/mac/.codex/worktrees`
- Size: about `612M`
- Dirty check: no uncommitted changes found in sampled status scan
- Action: safe candidate for Codex worktree pruning after confirming no active thread needs those folders.

## Storage And Runtime Map

Main project size: about `3.7G`.

Largest local generated/ignored areas:

| Path | Size | Notes |
| --- | ---: | --- |
| `data/` | `2.1G` | Ignored runtime/research data; not tracked in git. |
| `reports/analysis/` | `1.2G` | Mostly generated analysis CSV/history artifacts; ignored except explicit tracked reports. |
| `logs/` | `45M` | Ignored runtime logs. |
| `runtime/` | `22M` | Ignored runtime state. |

Largest data subfolders/files:

| Path | Size |
| --- | ---: |
| `data/backtest_snapshots` | `725M` |
| `data/asian_history` | `555M` |
| `data/dry_run_feature_log.jsonl` | `147M` |
| `data/london` | `69M` |
| `data/ltac` | `65M` |
| `data/parallel_consensus_forecast_history.jsonl` | `62M` |

Tracked repository size is small; `git count-objects -vH` reported about `3.22 MiB` packed. The storage weight is mostly ignored local data, reports, logs, and side worktrees.

## Cleanup Policy

1. Keep `main` clean and synced. It is the product branch.
2. Never develop directly on `main`.
3. Before deleting any branch worktree, run `git status --short --branch` inside it.
4. Any dirty worktree must receive one of three decisions:
   - checkpoint commit;
   - port intentionally into a fresh branch from `main`;
   - discard only with explicit user approval.
5. Runtime/data cleanup should move or archive generated data first, not delete blindly.
6. Remote branch cleanup should happen only after local branch/worktree status is known.

## Recommended Next Sequence

1. Create checkpoint commits for the dirty worktrees that contain potentially valuable work:
   - `codex/goroda`
   - `codex/yes-lp-v2-shadow-lab`
   - `upper-no-micro-live-corridor`
   - `codex/post-peak-upper-no-strict`
   - `codex/confirmed-bucket-lag-strategy`
   - `codex/operator-lesson-chat`
   - `codex/post-peak-upper-no-micro-live`
2. Decide which one feature stream matters first for the product.
3. Rebase or recreate that stream from current `main` into a fresh branch.
4. Port only the useful files/changes, run targeted tests, then PR.
5. After all valuable work is checkpointed, prune detached Codex worktrees and delete merged/archive branches.
