# Polymeteo Server Parity Checklist

Use this checklist when deciding whether the local workspace, GitHub, and the
server runtime are aligned enough for normal operation.

## 1. Git Parity

- Local branch is the intended deploy branch.
- Local `HEAD` matches `origin/<branch>`.
- Server branch matches the same deploy branch.
- Server `HEAD` matches local/GitHub `HEAD`.
- Server working tree is clean, except for expected untracked runtime files.

Commands:

```bash
git status --short --branch
git rev-parse --short HEAD
git rev-parse --short origin/codex/deployment-cleanup

ssh root@159.65.19.209 'cd /opt/polymeteo && git status --short --branch && git rev-parse --short HEAD'
```

## 2. Local Runtime Boundary

- Local bot process is stopped when the server is the production-like runtime.
- Local Telegram listener is disabled unless local is intentionally being used
  as the only interactive bot.
- Local launchctl job named `polymeteo` is not running unless explicitly needed.

Commands:

```bash
ps aux | rg 'polymeteo_unified.py|python3 -u polymeteo' | rg -v rg || true
launchctl list | rg -i 'polymeteo' || true
```

## 3. Server Runtime

- `polymeteo.service` is active.
- `ExecStart` points to `/opt/polymeteo/polymeteo_unified.py`.
- Healthcheck is `status=ok`.
- `cycle_status=success` after at least one complete cycle.
- `failed_sources`, `degraded_endpoints`, and `failed_cities` are empty.

Commands:

```bash
ssh root@159.65.19.209 'systemctl status polymeteo --no-pager -l'
ssh root@159.65.19.209 'cat /opt/polymeteo/runtime/polymeteo_healthcheck.txt'
```

## 4. Safety Flags

These must stay safe unless there is a separate explicit live-trading task:

```env
POLYMETEO_AUTO_BOT_MODE=paper
POLYMETEO_LIVE_TRADING_ENABLED=false
POLYMETEO_LIVE_TRADING_CONFIRM=
```

Recommended server reliability flag when Weather.com/PWS credentials are not
valid:

```env
POLYMETEO_PWS_ENABLED=false
```

## 5. Quality Gate

Run the gate with the project Python environment, not an arbitrary shell
Python:

```bash
POLYMETEO_PYTHON_BIN=/Users/mac/.venvs/polymeteo2/bin/python bash scripts/project_quality_gate.sh
```

Expected quick result:

- structure guard OK;
- deploy smoke OK;
- trading safety smoke tests pass;
- live readiness may be `not_ready` while live trading is intentionally off.

## 6. Server Deploy Flow

When updating the server:

```bash
ssh root@159.65.19.209 'cd /opt/polymeteo && git pull --ff-only origin codex/deployment-cleanup'
ssh root@159.65.19.209 'cd /opt/polymeteo && . .venv/bin/activate && bash scripts/polymeteo_deploy_smoke.sh'
ssh root@159.65.19.209 'systemctl restart polymeteo'
sleep 90
ssh root@159.65.19.209 'cat /opt/polymeteo/runtime/polymeteo_healthcheck.txt'
```

## 7. Data/Reports Parity

Data and reports do not need to be byte-identical every minute because the
server is now a live runtime. They do need to be structurally healthy:

- `data/` exists and is not empty.
- `reports/` exists and contains analysis outputs.
- `runtime/` is server-owned and should not be overwritten from local.
- `logs/` are server-owned and should not be overwritten from local.

Use `rsync --archive --update` for intentional data syncs. Never sync `.env`,
logs, pid/lock files, healthcheck files, caches, or secrets.

