# Cache Cleanup Dry Run 2026-06-17

Status: dry-run inventory only. No files were deleted, moved, renamed, or
rewritten.

This checkpoint does not enable live trading, change risk, place orders, or
weaken Telegram/live gates.

## Local Workspace

- Path: `/Users/mac/Projects/polymeteo`
- Branch: `codex/paper-brain-quality-frontier`
- Git state: clean and synced with origin before this report was written.
- `__pycache__/` directories: `22`
- `*.pyc` files: `1736`
- `.pytest_cache/` size: `556K`
- Tracked cache files: `0`

Local dry-run commands:

```bash
git status --short --branch
find . -type d -name __pycache__ -not -path './.git/*' | wc -l
find . -type f -name '*.pyc' -not -path './.git/*' | wc -l
du -sh .pytest_cache
git ls-files '*.pyc' '**/__pycache__/**' '.pytest_cache/**'
```

Local verdict: cache cleanup is structurally safe because the candidates are
not tracked by git. Actual deletion still needs a separate approval because it
is destructive.

## VPS Executor

- Path: `root@174.138.0.113:/opt/polymeteo_executor`
- Branch: `codex/server-autopower-checkpoint-2026-05-28`
- Dirty status lines: `360`
- `__pycache__/` directories: `1232`
- `*.pyc` files: `11583`
- `.pytest_cache/` size: `84K`
- Tracked cache files: `0`

VPS dry-run command:

```bash
ssh -o ConnectTimeout=10 root@174.138.0.113 \
  "cd /opt/polymeteo_executor && \
  git branch --show-current && \
  git status --short | wc -l && \
  find . -type d -name __pycache__ -not -path './.git/*' | wc -l && \
  find . -type f -name '*.pyc' -not -path './.git/*' | wc -l && \
  du -sh .pytest_cache 2>/dev/null || true && \
  git ls-files '*.pyc' '**/__pycache__/**' '.pytest_cache/**' | wc -l"
```

VPS verdict: cache files are not tracked, but the server checkout is an active
runtime surface with substantial dirty state. Do not clean server caches until
the running processes are checked immediately before deletion.

## Runtime Check

Fresh VPS health evidence during this dry run:

- Runtime process: running.
- Heartbeat: fresh.
- Telegram listener: fresh and healthy.
- METAR source: fresh and healthy.
- Detailed health: `DEGRADED`.
- Strict window observer: running in `screen`.
- Observer status: `waiting_for_entry_window`.
- Strict observer candidates: `0`.

Runtime verdict: the system is alive, but not in a perfect green state. Cache
cleanup should stay separate from paper-signal work and must not change gates,
risk, live flags, or order paths.

## Safe Next Step

If approved, the first destructive cleanup batch should be limited to local
execution caches only:

- local `*.pyc`;
- local `__pycache__/` directories;
- local `.pytest_cache/`.

After that, run the safety checks again and commit only documentation or
governance changes. Server cache deletion should be a separate batch after a
fresh process and health check.
