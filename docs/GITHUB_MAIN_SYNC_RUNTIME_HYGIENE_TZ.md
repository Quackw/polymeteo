# GitHub Main Sync & Runtime Hygiene Pack

## Goal

Keep the local working tree aligned with GitHub `main` while preventing live runtime outputs
from polluting source-control state.

## Scope

- Sync local `main` after GitHub PR merges.
- Keep source code, tests, docs, config examples, and scripts in Git.
- Keep generated runtime/monitoring artifacts local.
- Do not change live truth, thresholds, alerts, settlement contracts, or trading logic.

## Tasks

1. Fetch and fast-forward local `main` from `origin/main`.
2. Identify files that change during normal bot runtime.
3. Move generated monitoring outputs out of Git tracking while leaving local files in place.
4. Add a README that documents what belongs in `monitoring/`.
5. Run syntax and targeted safety checks.
6. Restart the bot and verify health after sync.

## Acceptance Criteria

- Local `main` matches GitHub `main`.
- Generated monitoring files no longer appear as dirty Git changes.
- Monitoring artifacts remain on disk for the running bot.
- Bot starts after the sync and `check_health.sh` reports a live process.
- No secret, runtime, data, logs, or report artifacts are added to Git.
