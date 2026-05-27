# Staging Environment Plan

Дата: 2026-05-11
Проект: Polymeteo / Wearher
Репозиторий: https://github.com/Quackw/Wearher.git

Цель: поднять отдельное staging-окружение, похожее на production, но полностью отделённое по директориям, `.env`, логам, runtime и systemd-unit. Этот документ является планом; production-сервис, production `.env`, данные и systemd не менялись.

## Staging Layout

### Рекомендуемый путь

Для текущего VPS лучше использовать простой отдельный checkout:

```text
/opt/polymeteo_staging/
  .venv/
  .env
  data/
  reports/
  runtime/
  logs/
  polymeteo_unified.py
  scripts/
  tests/
  ...
```

Почему не использовать `/opt/polymeteo/staging/app` прямо сейчас:

- production уже живёт в `/opt/polymeteo`;
- текущий код хранит `data/`, `reports/`, `runtime/`, `logs/` относительно корня проекта;
- отдельный путь `/opt/polymeteo_staging` проще и безопаснее: меньше риска случайно смешать prod и staging state.

### Production остаётся как есть

```text
/opt/polymeteo/
  .env                 # production env, не трогать
  data/                # production data, не удалять
  reports/             # production reports, не удалять
  runtime/             # production runtime, не перетирать
  logs/                # production logs
```

### Ветка Git для staging

Текущий безопасный вариант:

- staging временно деплоится из `codex/deployment-cleanup`, потому что именно эта ветка сейчас содержит серверные фиксы;
- после merge `codex/deployment-cleanup -> main` staging должен перейти на `main` или отдельную ветку `staging`.

Рекомендуемая будущая политика:

```text
codex/*  -> разработка
staging  -> предбоевой прогон
main     -> production baseline
```

Пока `main` отстаёт, staging из `main` поднимать рано: можно потерять timezone/PWS/deployment fixes.

### Пользователь Linux

Первый шаг можно сделать под `root`, чтобы не ломать текущий рабочий процесс.

Production hardening позже:

- создать пользователя `polymeteo`;
- перевести оба сервиса на него;
- аккуратно `chown` нужных директорий;
- проверить restart и логи.

Для первого staging-подъёма это не блокер.

## Code Deploy Flow

### Первичное развёртывание staging

Команды ниже являются планом. Не выполнять вслепую, если production сейчас в активной сессии.

```bash
cd /opt
git clone https://github.com/Quackw/Wearher.git polymeteo_staging
cd /opt/polymeteo_staging
git fetch origin
git switch codex/deployment-cleanup
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pytest
```

Если нужны live-trading зависимости для readiness-проверок, но не для реальной торговли:

```bash
python -m pip install -r requirements-live-trading.txt
```

Live trading всё равно должен оставаться выключенным через `.env`.

### Что нельзя копировать из prod в staging

Не копировать напрямую:

```text
/opt/polymeteo/.env
/opt/polymeteo/runtime/telegram_offset.txt
/opt/polymeteo/runtime/polymeteo.lock
/opt/polymeteo/runtime/polymeteo.pid
/opt/polymeteo/runtime/polymeteo_healthcheck.txt
/opt/polymeteo/logs/*
```

Причины:

- prod `.env` содержит production secrets и production Telegram;
- Telegram offset нельзя смешивать между ботами/чатами;
- lock/pid/healthcheck принадлежат конкретному процессу;
- логи должны быть раздельными.

### Можно копировать осторожно

Если нужно быстро дать staging память:

```bash
rsync --archive --update --dry-run /opt/polymeteo/data/ /opt/polymeteo_staging/data/
rsync --archive --update --dry-run /opt/polymeteo/reports/ /opt/polymeteo_staging/reports/
```

После dry-run можно выполнить без `--dry-run`.

Для первого запуска staging можно вообще не копировать большие данные: пусть staging проверит только boot, Telegram, healthcheck и minute loop.

### Обновление staging

```bash
cd /opt/polymeteo_staging
git fetch origin
git switch codex/deployment-cleanup
git pull --ff-only origin codex/deployment-cleanup
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest tests/test_auto_trading_bot.py tests/test_auto_paper_executor.py tests/test_polymarket_client.py
bash scripts/polymeteo_deploy_smoke.sh
systemctl restart polymeteo-staging
```

После merge в `main` команда меняется на:

```bash
git switch main
git pull --ff-only origin main
```

## Staging Systemd Unit

Unit-файл должен быть отдельным от production.

Путь:

```text
/etc/systemd/system/polymeteo-staging.service
```

Черновик unit-файла:

```ini
[Unit]
Description=Polymeteo Staging Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/polymeteo_staging
EnvironmentFile=/opt/polymeteo_staging/.env
ExecStart=/opt/polymeteo_staging/.venv/bin/python /opt/polymeteo_staging/polymeteo_unified.py
Restart=always
RestartSec=10
StandardOutput=append:/opt/polymeteo_staging/logs/polymeteo_staging_service.log
StandardError=append:/opt/polymeteo_staging/logs/polymeteo_staging_service.err.log

[Install]
WantedBy=multi-user.target
```

На первом шаге unit не указывает `User=`, то есть будет работать как текущий prod. Это не идеальный финальный вариант, но безопаснее для первого запуска, потому что меньше permission-рисков.

Целевой hardened-вариант позже:

```ini
User=polymeteo
Group=polymeteo
```

### Включение staging-сервиса

```bash
mkdir -p /opt/polymeteo_staging/logs /opt/polymeteo_staging/runtime /opt/polymeteo_staging/data /opt/polymeteo_staging/reports
nano /etc/systemd/system/polymeteo-staging.service
systemctl daemon-reload
systemctl enable polymeteo-staging
systemctl start polymeteo-staging
systemctl status polymeteo-staging --no-pager -l
```

### Просмотр логов

```bash
journalctl -u polymeteo-staging -f
tail -f /opt/polymeteo_staging/logs/polymeteo_staging_service.log
tail -f /opt/polymeteo_staging/logs/polymeteo_staging_service.err.log
```

## Monitoring & Labelling

### Healthcheck

Текущий код пишет healthcheck в:

```text
runtime/polymeteo_healthcheck.txt
```

Так как staging живёт в отдельном корне, файл будет отдельный:

```text
/opt/polymeteo/runtime/polymeteo_healthcheck.txt
/opt/polymeteo_staging/runtime/polymeteo_healthcheck.txt
```

Менять имя файла не обязательно: изоляция достигается разными корневыми директориями.

### Telegram-различимость

Самый безопасный вариант без изменения кода:

- отдельный Telegram bot token для staging;
- отдельный Telegram chat id для staging;
- имя бота в Telegram: например `Polymeteo Staging`.

Это лучше, чем отправлять staging-сообщения в production-чат.

Если нужен явный текстовый префикс `[STAGING]` в каждом сообщении, это отдельная кодовая доработка. В текущем коде не найден универсальный `BOT_TAG`/`MESSAGE_PREFIX`, который можно просто включить через `.env`.

### Команда статуса обоих сервисов

```bash
systemctl status polymeteo --no-pager -l
systemctl status polymeteo-staging --no-pager -l
```

Короткая версия:

```bash
systemctl is-active polymeteo polymeteo-staging
```

Healthcheck обоих:

```bash
echo "=== prod ==="
cat /opt/polymeteo/runtime/polymeteo_healthcheck.txt

echo "=== staging ==="
cat /opt/polymeteo_staging/runtime/polymeteo_healthcheck.txt
```

### Минимальные проверки после старта staging

```bash
cd /opt/polymeteo_staging
systemctl status polymeteo-staging --no-pager -l
sleep 90
cat runtime/polymeteo_healthcheck.txt
bash scripts/polymeteo_deploy_smoke.sh
```

Ожидание:

- `Active: active (running)`
- `cycle_status=success`
- `failed_cities=` пусто или понятный список временных внешних failures;
- Telegram staging-бот отвечает в staging-чате;
- production service не перезапускался.

## Safety Checklist

Перед запуском staging:

- [ ] `/opt/polymeteo` не трогается.
- [ ] `/etc/systemd/system/polymeteo.service` не меняется.
- [ ] `/opt/polymeteo/.env` не меняется.
- [ ] `/opt/polymeteo_staging/.env` создан отдельно.
- [ ] `POLYMETEO_LIVE_TRADING_ENABLED=false`.
- [ ] `POLYMETEO_LIVE_TRADING_CONFIRM=` пусто.
- [ ] `POLYMETEO_AUTO_BOT_MODE=paper`.
- [ ] Staging использует отдельный Telegram bot/chat.
- [ ] Staging не копирует prod `telegram_offset.txt`.
- [ ] Staging service называется `polymeteo-staging.service`.

## Рекомендованный Порядок Дальше

1. Создать отдельный Telegram bot/chat для staging.
2. Подготовить `/opt/polymeteo_staging`.
3. Создать `/opt/polymeteo_staging/.env` по шаблону из `docs/env_staging_template.md`.
4. Запустить staging вручную в foreground один раз:

```bash
cd /opt/polymeteo_staging
source .venv/bin/activate
python polymeteo_unified.py
```

5. Если foreground стартует, оформить `polymeteo-staging.service`.
6. Проверить, что production `polymeteo.service` продолжает работать.
7. Только потом использовать staging для проверки deploy/data sync/новых фич.
