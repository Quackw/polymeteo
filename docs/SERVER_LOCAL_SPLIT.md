# Server / Local Split

Цель: сервер собирает forward/live данные 24/7, локальная машина хранит стратегию, research, паспорта, шаблоны, выводы и торговую логику.

## Local Only

- `docs/`, `reports/analysis/`, `analysis/`, `tests/`, `models/`, `evidence/`.
- Readiness passports, city onboarding notes, source-conflict research.
- Strategy scripts, replay/backtest experiments, shortlist reports.
- `.env`, private keys, Telegram/trading/API secrets.
- Full git history and working notes.

## Server Collector

- Minimal runtime bundle from `scripts/build_server_safe_package.py`.
- `POLYMETEO_SERVER_SAFE_MODE=1`.
- `POLYMETEO_COLLECTOR_ONLY=1`.
- `POLYMETEO_HIDE_CITY_LIST=1`.
- `POLYMETEO_DISABLE_STRATEGY_SURFACES=1`.
- Telegram listener and strategy surfaces off by default.
- Writes live evidence only: weather, forecast, market, source quality snapshots.

## What Server Still Knows

The server must know enough station/source configuration to collect data. If someone gets full filesystem access, they can infer collection targets from runtime config and network logs. The protection goal is therefore containment:

- no strategy/rules/research notebooks on server;
- no full readiness/history reports on server;
- no private git history;
- no trade keys or execution secrets;
- no public Telegram city menu/list.

## Deployment Flow

1. Build locally:

```bash
python3 scripts/build_server_safe_package.py
```

2. Upload only:

```text
dist/server_safe_collector.tar.gz
```

3. On server:

```bash
tar -xzf server_safe_collector.tar.gz
cd server_safe_collector
cp .env.server-safe.example .env
python3 -u polymeteo_unified.py
```

4. Bring data back locally:

```text
data/backtest_snapshots/*.jsonl
data/day_state.json
runtime/minute_runtime_snapshot.json
logs only when needed for debugging
```

5. Local machine runs:

```bash
python3 scripts/sync_shadow_forward_snapshots.py
python3 scripts/audit_city_trade_bases.py
```

## Rules

- Never upload `.env`.
- Never upload `docs/`, `reports/analysis/`, `analysis/`, `tests/`, or full repo clone.
- Server has no trading permission.
- Server is disposable: if compromised, rotate server secrets and rebuild from local.
- Promotion/trading decisions happen locally after imported evidence is reviewed.
