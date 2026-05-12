# Data / Reports / Runtime Sync Plan

Дата: 2026-05-11
Локальный проект: `/Users/mac/Documents/Погода`
Сервер: `root@159.65.19.209:/opt/polymeteo`

Цель: перенести на сервер историческую память и аналитические артефакты с локальной машины, чтобы сервер работал ближе к локальной системе. План не удаляет серверные файлы и не переносит секреты.

## Текущее Сравнение Размеров

| Директория | Локально | Сервер | Вывод |
|---|---:|---:|---|
| `data/` | ~1.1 GB | ~1.7 MB | сервер почти без исторических данных |
| `reports/` | ~454 MB | ~4.3 MB | сервер почти без аналитических отчётов |
| `runtime/` | ~13 MB | ~272 KB | сервер почти без локальной runtime-памяти |

## Общие Правила Синхронизации

Использовать только добавляющую/обновляющую синхронизацию:

```bash
rsync --archive --update --human-readable --info=progress2
```

Не использовать `--delete`.

Причина: сервер уже генерирует свои runtime-файлы, paper-сигналы и Telegram-offset. Их нельзя стирать.

Перед реальным копированием всегда запускать dry-run:

```bash
rsync --archive --update --dry-run --human-readable --info=progress2 ...
```

## Что Копировать

### 1. `data/`

Копировать полностью, без удаления серверных файлов.

| Local path | Server path | Режим | Размер |
|---|---|---|---:|
| `/Users/mac/Documents/Погода/data/` | `/opt/polymeteo/data/` | `rsync --archive --update` | ~1.1 GB |

Почему копировать:

- исторические backtest snapshots;
- Asian history;
- NOAA/IEM архивы;
- forecast/state/interim данные;
- Herbie/Polymeteo 2.0 replay и bias-слои, если они лежат в `data/`.

Крупные локальные поддиректории:

| Path | Размер |
|---|---:|
| `data/backtest_snapshots` | ~338 MB |
| `data/asian_history` | ~119 MB |
| `data/london` | ~69 MB |
| `data/ltac` | ~65 MB |
| `data/raw` | ~56 MB |
| `data/interim` | ~53 MB |
| `data/moscow` | ~45 MB |
| `data/llbg` | ~45 MB |
| `data/processed` | ~29 MB |

### 2. `reports/`

Копировать полностью, без удаления серверных файлов.

| Local path | Server path | Режим | Размер |
|---|---|---|---:|
| `/Users/mac/Documents/Погода/reports/` | `/opt/polymeteo/reports/` | `rsync --archive --update` | ~454 MB |

Почему копировать:

- strategy replay;
- city radar;
- trust/bias/scoreboard отчёты;
- deployment/audit отчёты;
- исторические operator/market разборы.

Крупные локальные поддиректории:

| Path | Размер |
|---|---:|
| `reports/analysis` | ~436 MB |
| `reports/archive` | ~10 MB |
| `reports/ensemble` | ~5.5 MB |
| `reports/trading_readiness` | ~964 KB |

### 3. Безопасная часть `runtime/`

Копировать только стабильные state/report файлы. Не копировать lock/pid/telegram offset/minute logs.

Разрешённые файлы:

```text
runtime/dry_run_operator_report.md
runtime/dry_run_recorder_state.json
runtime/manual_operator_console_state.json
runtime/manual_watch_journal_state.json
runtime/shadow_learning_journal_state.json
runtime/shadow_verification_scoreboard_state.json
runtime/data_layout_shadow_status.json
runtime/data_continuity_guard.json
runtime/operator_console_state.json
runtime/settlement_alignment.csv
runtime/settlement_alignment.json
runtime/temperature_safety_dashboard.csv
runtime/temperature_safety_dashboard.json
runtime/backtest_runtime_guard.json
runtime/backtest_closeout_accumulator.json
runtime/wu_daily_history_confirm.json
runtime/polymeteo2_herbie_historical_backfill_state.json
runtime/polytrade_signals.json
```

Почему не весь `runtime/`:

- там есть файлы, которые должны быть уникальны для сервера;
- Telegram offset нельзя перетирать;
- lock/pid нельзя переносить;
- minute jsonl лучше оставить серверу, иначе можно смешать локальную и серверную телеметрию.

## Что Не Копировать

| Path / pattern | Причина |
|---|---|
| `.env` | секреты и серверные флаги должны жить отдельно |
| `.venv/`, `.venv-*` | окружения разные на Mac и Linux |
| `.git/` | управляется git clone/fetch |
| `logs/` | локальные логи не нужны серверу |
| `__pycache__/`, `.pytest_cache/` | кэш |
| `runtime/polymeteo.lock` | локальный lock нельзя переносить |
| `runtime/polymeteo.pid` | pid от другой машины невалиден |
| `runtime/bot_manual.pid` | pid от другой машины невалиден |
| `runtime/signal_alerter.pid` | pid от другой машины невалиден |
| `runtime/telegram_offset.txt` | можно сломать Telegram polling |
| `runtime/polymeteo_healthcheck.txt` | сервер должен писать свой healthcheck |
| `runtime/polymeteo_minute_alerts.jsonl` | серверная telemetry должна быть отдельной |
| `runtime/polymeteo_minute_cycles.jsonl` | серверная telemetry должна быть отдельной |
| `bot_restart.log` | локальный dev-лог |
| PDF-файлы в корне | research artifacts, не нужны runtime-серверу |

## Команды Dry-Run

Выполнять с локальной машины.

### Проверка соединения

```bash
ssh root@159.65.19.209 'cd /opt/polymeteo && pwd && git status --short --branch && df -h /opt/polymeteo'
```

### Dry-run `data/`

```bash
rsync --archive --update --dry-run --human-readable --info=progress2 \
  /Users/mac/Documents/Погода/data/ \
  root@159.65.19.209:/opt/polymeteo/data/
```

### Dry-run `reports/`

```bash
rsync --archive --update --dry-run --human-readable --info=progress2 \
  /Users/mac/Documents/Погода/reports/ \
  root@159.65.19.209:/opt/polymeteo/reports/
```

### Dry-run безопасного `runtime/`

```bash
rsync --archive --update --dry-run --human-readable --info=progress2 \
  --include='dry_run_operator_report.md' \
  --include='dry_run_recorder_state.json' \
  --include='manual_operator_console_state.json' \
  --include='manual_watch_journal_state.json' \
  --include='shadow_learning_journal_state.json' \
  --include='shadow_verification_scoreboard_state.json' \
  --include='data_layout_shadow_status.json' \
  --include='data_continuity_guard.json' \
  --include='operator_console_state.json' \
  --include='settlement_alignment.csv' \
  --include='settlement_alignment.json' \
  --include='temperature_safety_dashboard.csv' \
  --include='temperature_safety_dashboard.json' \
  --include='backtest_runtime_guard.json' \
  --include='backtest_closeout_accumulator.json' \
  --include='wu_daily_history_confirm.json' \
  --include='polymeteo2_herbie_historical_backfill_state.json' \
  --include='polytrade_signals.json' \
  --exclude='*' \
  /Users/mac/Documents/Погода/runtime/ \
  root@159.65.19.209:/opt/polymeteo/runtime/
```

## Команды Реальной Синхронизации

Запускать только после dry-run.

### `data/`

```bash
rsync --archive --update --human-readable --info=progress2 \
  /Users/mac/Documents/Погода/data/ \
  root@159.65.19.209:/opt/polymeteo/data/
```

### `reports/`

```bash
rsync --archive --update --human-readable --info=progress2 \
  /Users/mac/Documents/Погода/reports/ \
  root@159.65.19.209:/opt/polymeteo/reports/
```

### Безопасный `runtime/`

```bash
rsync --archive --update --human-readable --info=progress2 \
  --include='dry_run_operator_report.md' \
  --include='dry_run_recorder_state.json' \
  --include='manual_operator_console_state.json' \
  --include='manual_watch_journal_state.json' \
  --include='shadow_learning_journal_state.json' \
  --include='shadow_verification_scoreboard_state.json' \
  --include='data_layout_shadow_status.json' \
  --include='data_continuity_guard.json' \
  --include='operator_console_state.json' \
  --include='settlement_alignment.csv' \
  --include='settlement_alignment.json' \
  --include='temperature_safety_dashboard.csv' \
  --include='temperature_safety_dashboard.json' \
  --include='backtest_runtime_guard.json' \
  --include='backtest_closeout_accumulator.json' \
  --include='wu_daily_history_confirm.json' \
  --include='polymeteo2_herbie_historical_backfill_state.json' \
  --include='polytrade_signals.json' \
  --exclude='*' \
  /Users/mac/Documents/Погода/runtime/ \
  root@159.65.19.209:/opt/polymeteo/runtime/
```

## Проверки После Sync

### Размеры

```bash
ssh root@159.65.19.209 'cd /opt/polymeteo && du -sh data reports runtime'
```

Ожидание: серверные `data/` и `reports/` должны стать близки к локальным размерам, но могут быть немного больше/меньше из-за серверных новых файлов.

### Git не должен измениться

```bash
ssh root@159.65.19.209 'cd /opt/polymeteo && git status --short --branch'
```

Ожидание:

```text
## codex/deployment-cleanup...origin/codex/deployment-cleanup
```

Допустимы только untracked runtime/data/report файлы, если они не отслеживаются git.

### Сервис

```bash
ssh root@159.65.19.209 'systemctl status polymeteo --no-pager -l'
```

Ожидание:

```text
Active: active (running)
```

### Healthcheck

```bash
ssh root@159.65.19.209 'cat /opt/polymeteo/runtime/polymeteo_healthcheck.txt'
```

Ожидание:

```text
cycle_status=success
failed_cities=
partial_cities=
```

Если `POLYMETEO_PWS_ENABLED=false` уже применён, `failed_sources=pws` должен уйти.

## Рекомендуемый Порядок Выполнения

1. Исправить `.env` на сервере: добавить `POLYMETEO_PWS_ENABLED=false`.
2. Перезапустить сервис и дождаться успешного healthcheck.
3. Сделать `rsync --dry-run` для `data/`.
4. Сделать `rsync --dry-run` для `reports/`.
5. Сделать `rsync --dry-run` для safe `runtime/`.
6. Если dry-run выглядит нормально, выполнить реальный sync.
7. Проверить размеры, git status, systemd, healthcheck.
8. Только после этого обсуждать merge `codex/deployment-cleanup` -> `main`.

## Почему Не Копируем Всё Одной Командой

Полный `rsync` корня проекта опасен:

- может перетереть `.env`;
- может перенести Mac-specific venv/cache;
- может смешать локальный Telegram offset с серверным;
- может принести pid/lock от другой машины;
- может загрузить research PDF и dev-артефакты, не нужные runtime.

Безопасная стратегия: код через GitHub, секреты через серверный `.env`, историческая память через точечный `rsync`.
