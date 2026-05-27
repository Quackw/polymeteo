# Server Deployment Alignment Report

Дата: 2026-05-11
Проект: Polymeteo / Wearher
Репозиторий: https://github.com/Quackw/Wearher.git
Сервер: `159.65.19.209`
Путь на сервере: `/opt/polymeteo`

Этот документ фиксирует текущий статус деплоя и план выравнивания. В рамках аудита код, данные, `.env` и `systemd` не изменялись.

## Git Alignment

### Текущее состояние

Локально:

- Ветка: `codex/deployment-cleanup`
- HEAD: `83c1364 Make PWS optional for server runtime`
- Remote: `origin https://github.com/Quackw/Wearher.git`
- Незакоммиченный/неотслеживаемый файл: `scripts/polymeteo_server_parity_sync.sh`

GitHub:

- `origin/main`: `fda2cc3`
- `origin/codex/deployment-cleanup`: `83c1364`
- Разница: `codex/deployment-cleanup` на 34 коммита впереди `main`; `main` не имеет отдельных коммитов поверх deployment-ветки.

Сервер:

- Ветка: `codex/deployment-cleanup`
- HEAD: `83c1364 Make PWS optional for server runtime`
- Git status: есть мусорный untracked-файл `..env.swp`

### Критичные фиксы, которые есть в `codex/deployment-cleanup`

- `0ca6d0c Prepare Polymeteo for deployment`
- `5112a30 Fix Kyiv timezone for server deployment`
- `83c1364 Make PWS optional for server runtime`
- Deployment/smoke инфраструктура и тесты для серверного запуска.

### Рекомендованная политика веток

Рекомендуемый путь: сделать `main` основной production-веткой и fast-forward/merge `codex/deployment-cleanup` в `main` после проверки.

Почему:

- Сейчас сервер уже работает на `codex/deployment-cleanup`, а `main` отстаёт.
- Если в будущем кто-то задеплоит `main`, можно случайно потерять timezone/PWS/deployment-фиксы.
- `origin/main` не имеет отдельных коммитов поверх deployment-ветки, поэтому конфликтов по истории ожидать не нужно.

Предлагаемая политика после merge:

- `main` = production baseline.
- Сервер должен деплоиться из `main`.
- Новые изменения идут через `codex/*` ветки и PR.
- Live trading остаётся выключенным отдельными `.env`-флагами, а не веткой.

Альтернатива: завести `server-prod` и держать сервер на ней. Это безопасно, но добавит ещё одну ветку и больше ручной дисциплины. Сейчас это менее удобно, чем привести `main` к актуальной production-версии.

## PWS Degradation Fix

### Что происходит сейчас

Серверный healthcheck:

- `cycle_status=success`
- `failed_cities=` пусто
- `partial_cities=` пусто
- `updated_cities=` содержит основные города
- Но общий `status=alert`

Причина alert:

- `failed_sources=pws`
- `degraded_endpoints=weather-com`
- `HTTP Error 401: Unauthorized`

То есть бот не упал и города обновляются, но Weather.com/PWS продолжает давать 401.

### Как код читает флаг

В `project_config.py`:

```python
PWS_ENABLED = get_env_bool("POLYMETEO_PWS_ENABLED", True)
```

В `polymeteo_unified.py`:

```python
if not PWS_ENABLED:
    set_source_mode(bot_state, "pws", mode="disabled", detail="POLYMETEO_PWS_ENABLED=false")
    return
```

Это значит: PWS уже можно отключить через `.env`, без изменения кода.

### Что добавить на сервере

В файл `/opt/polymeteo/.env` нужно добавить или изменить строку:

```bash
POLYMETEO_PWS_ENABLED=false
```

Важно: остальные торговые флаги не трогать. Должно остаться:

```bash
POLYMETEO_AUTO_BOT_MODE=paper
POLYMETEO_LIVE_TRADING_ENABLED=false
POLYMETEO_LIVE_TRADING_CONFIRM=
```

### Ручные шаги для человека

```bash
cd /opt/polymeteo
cp .env ".env.backup.$(date +%Y%m%d-%H%M%S)"
nano .env
```

Добавить:

```bash
POLYMETEO_PWS_ENABLED=false
```

Потом:

```bash
systemctl restart polymeteo
sleep 90
cat /opt/polymeteo/runtime/polymeteo_healthcheck.txt
```

Ожидаемый результат:

- `cycle_status=success`
- `failed_cities=` пусто
- `failed_sources=` больше не должен содержать `pws`
- `degraded_endpoints=` больше не должен держать `weather-com` как критичный источник

## Systemd & User Safety

### Текущее состояние unit-файла

```ini
[Unit]
Description=Polymeteo Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/polymeteo
EnvironmentFile=/opt/polymeteo/.env
ExecStart=/opt/polymeteo/.venv/bin/python /opt/polymeteo/polymeteo_unified.py
Restart=always
RestartSec=10
StandardOutput=append:/opt/polymeteo/logs/polymeteo_service.log
StandardError=append:/opt/polymeteo/logs/polymeteo_service.err.log

[Install]
WantedBy=multi-user.target
```

Сервис сейчас запускается от `root`, потому что в unit-файле нет `User=`.

### Рекомендуемая целевая схема

В будущем лучше запускать бота от отдельного пользователя `polymeteo`.

Черновик целевого unit-файла:

```ini
[Unit]
Description=Polymeteo Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=polymeteo
Group=polymeteo
WorkingDirectory=/opt/polymeteo
EnvironmentFile=/opt/polymeteo/.env
ExecStart=/opt/polymeteo/.venv/bin/python /opt/polymeteo/polymeteo_unified.py
Restart=always
RestartSec=10
StandardOutput=append:/opt/polymeteo/logs/polymeteo_service.log
StandardError=append:/opt/polymeteo/logs/polymeteo_service.err.log

[Install]
WantedBy=multi-user.target
```

### Миграционный план, не выполнять без отдельного окна

```bash
adduser --system --group --home /opt/polymeteo polymeteo
chown -R polymeteo:polymeteo /opt/polymeteo
systemctl stop polymeteo
nano /etc/systemd/system/polymeteo.service
systemctl daemon-reload
systemctl start polymeteo
systemctl status polymeteo --no-pager -l
```

Это не срочно для функциональности, но важно для production-безопасности.

### Мусорный файл

На сервере найден:

```text
/opt/polymeteo/..env.swp
```

Это swap-файл от `nano`. Его можно безопасно удалить вручную после проверки, что `.env` сохранён и сервис стартует:

```bash
rm /opt/polymeteo/..env.swp
```

Удаление не влияет на поведение бота.

## Что Сделано

- Сервер создан и доступен по SSH.
- Репозиторий развернут в `/opt/polymeteo`.
- Сервер на ветке `codex/deployment-cleanup`.
- Серверный HEAD совпадает с GitHub `origin/codex/deployment-cleanup`.
- Python-окружение создано.
- Smoke-тесты на сервере проходили: `54 passed`.
- `polymeteo.service` активен и запускает `/opt/polymeteo/polymeteo_unified.py`.
- Telegram-переменные в `.env` присутствуют.
- Live trading отключён: `POLYMETEO_LIVE_TRADING_ENABLED=false`.
- Auto bot находится в paper mode.
- Основной цикл бота обновляет города.

## Что Не Сделано / Неясно

- `main` ещё не синхронизирован с `codex/deployment-cleanup`.
- Полная локальная память `data/`, `reports/`, безопасная часть `runtime/` ещё не перенесена на сервер.
- `POLYMETEO_PWS_ENABLED=false` ещё не найден в серверном `.env`.
- Серверный healthcheck всё ещё в `alert` из-за Weather.com/PWS.
- Сервис пока работает от `root`.
- Нет staging-среды.
- Нет утверждённой политики: сервер деплоится из `main` или из отдельной `server-prod`.

## Риски

R1: `main` отстаёт от `codex/deployment-cleanup` на 34 коммита -> случайный deploy из `main` может откатить серверные фиксы.

R2: на сервере `data/` около 1.7 MB, локально около 1.1 GB -> серверная модель не имеет полной исторической памяти.

R3: на сервере `reports/` около 4.3 MB, локально около 454 MB -> отчёты, replay и trust-слои могут отличаться.

R4: `POLYMETEO_PWS_ENABLED=false` не выставлен -> PWS/Weather.com продолжает давать ложный alert.

R5: сервис работает от `root` -> выше риск при ошибке кода или компрометации.

R6: серверный `.env` содержит live Polymarket credentials, хотя live trading выключен -> нужно сохранять строгие флаги `POLYMETEO_LIVE_TRADING_ENABLED=false` и пустой confirm.

R7: `..env.swp` может путать будущие проверки `.env`.

R8: нет staging -> любые будущие изменения сразу попадают на рабочий VPS.

R9: runtime на сервере свежий и маленький -> некоторые Telegram-карточки могут показывать "данные загружаются", пока не накопится локальная/историческая память.

R10: локальный файл `scripts/polymeteo_server_parity_sync.sh` не зафиксирован в GitHub -> процедура синхронизации пока не воспроизводима для другого окружения.

## Рекомендованный Порядок Дальше

1. Выставить на сервере `POLYMETEO_PWS_ENABLED=false`.
2. Перезапустить сервис и проверить healthcheck.
3. Согласовать sync-план из `docs/data_sync_plan.md`.
4. Сначала сделать dry-run rsync.
5. Потом перенести `data/`, `reports/`, безопасную часть `runtime/` без удаления серверных файлов.
6. После успешной проверки решить вопрос веток: merge `codex/deployment-cleanup` -> `main`.
7. Позже вынести сервис из-под `root` в отдельного пользователя `polymeteo`.
