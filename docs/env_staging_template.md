# Staging .env Template

Дата: 2026-05-11
Назначение: безопасный шаблон `/opt/polymeteo_staging/.env`.

Этот файл не содержит секретов. Его нужно использовать как инструкцию для создания staging `.env` на сервере.

## Главные правила

- Не копировать production `.env` целиком.
- Не использовать production Telegram chat id.
- Не включать live trading.
- Не переносить production `telegram_offset.txt`.
- Staging должен быть заметно отличим от production.

## Минимальный безопасный шаблон

```bash
# Telegram staging
# Лучше создать отдельного бота через BotFather и отдельный приватный чат/группу.
TELEGRAM_BOT_TOKEN=your-staging-telegram-bot-token
TELEGRAM_CHAT_ID=your-staging-chat-id

# Timezone
POLYMETEO_USER_TIMEZONE=Europe/Kyiv

# Weather sources
WU_API_KEY=your-weather-underground-api-key
WU_HISTORY_API_KEY=your-weather-underground-history-api-key

# Disable PWS/Weather.com on staging unless a valid Weather.com PWS key exists.
# This avoids permanent HTTP 401 alert noise.
POLYMETEO_PWS_ENABLED=false

# Optional weather/model providers.
# Fill only if available. Empty values should be accepted by optional layers.
GRIBSTREAM_API_TOKEN=
CHECKWX_API_KEY=
METEOBLUE_API_KEY=
METOFFICE_SITESPECIFIC_API_KEY=
METOFFICE_ATMOSPHERIC_API_KEY=
METOFFICE_LANDOBS_API_KEY=
XWEATHER_CLIENT_ID=
XWEATHER_CLIENT_SECRET=
AG2_API_KEY=
AG2_BASE_URL=

# Dry-run / shadow logging
POLYMETEO_DRY_RUN_SIGNAL_AUDIT_ENABLED=true
POLYMETEO_DRY_RUN_LEDGER_ENABLED=true
POLYMETEO_DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW=true
POLYMETEO_DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE=0.10
POLYMETEO_DRY_RUN_LEDGER_MIN_ABS_EDGE=0.05
POLYMETEO_DRY_RUN_FEATURE_LOG_ENABLED=true
POLYMETEO_DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE=0.00
POLYMETEO_DRY_RUN_OPERATOR_REPORT_ENABLED=true

# Morning reports
# For staging, keep city briefs off by default until Telegram noise is confirmed safe.
POLYMETEO_MORNING_SUMMARY_ENABLED=true
POLYMETEO_MORNING_CITY_BRIEFS_ENABLED=false
POLYMETEO_MORNING_CITY_BRIEF_ICAOS=

# Automatic bot: paper only
POLYMETEO_AUTO_BOT_ENABLED=true
POLYMETEO_AUTO_BOT_MODE=paper
POLYMETEO_AUTO_BOT_ALLOWED_SIDES=NO
POLYMETEO_AUTO_BOT_MAX_STAKE_USD=1
POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN=3

# Live trading hard-off
POLYMETEO_LIVE_TRADING_ENABLED=false
POLYMETEO_LIVE_TRADING_CONFIRM=
POLYMETEO_LIVE_MAX_STAKE_USD=1
POLYMETEO_LIVE_MIN_PRICE=0.01
POLYMETEO_LIVE_MAX_PRICE=0.95
POLYMETEO_LIVE_MIN_SIZE=0.01
POLYMETEO_LIVE_ORDER_TYPE=GTC

# Polymarket CLOB credentials
# Leave empty for staging unless testing live-readiness with a dedicated tiny test wallet.
POLYMETEO_POLYMARKET_HOST=https://clob.polymarket.com
POLYMETEO_POLYMARKET_CHAIN_ID=137
POLYMETEO_POLYMARKET_SIGNATURE_TYPE=3
POLYMETEO_POLYMARKET_PRIVATE_KEY=
POLYMETEO_POLYMARKET_API_KEY=
POLYMETEO_POLYMARKET_API_SECRET=
POLYMETEO_POLYMARKET_API_PASSPHRASE=
POLYMETEO_POLYMARKET_FUNDER_ADDRESS=
```

## Что должно отличаться от production

| Переменная | Staging | Production |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | отдельный staging-бот | боевой бот |
| `TELEGRAM_CHAT_ID` | staging-чат | боевой чат |
| `POLYMETEO_AUTO_BOT_MODE` | `paper` | `paper`, пока не принято отдельное live-ТЗ |
| `POLYMETEO_LIVE_TRADING_ENABLED` | `false` | `false`, пока live не разрешён отдельно |
| `POLYMETEO_LIVE_TRADING_CONFIRM` | пусто | пусто, пока live не разрешён отдельно |
| `POLYMETEO_PWS_ENABLED` | `false` | `false`, если нет валидного PWS Weather.com ключа |

## Как создать staging .env на сервере

```bash
cd /opt/polymeteo_staging
nano .env
```

Вставить шаблон выше, заменить:

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
WU_API_KEY
WU_HISTORY_API_KEY
```

Если ключей нет, staging всё равно можно запустить для smoke-проверки, но часть источников будет degraded.

## Проверка, что live выключен

```bash
cd /opt/polymeteo_staging
grep -E "POLYMETEO_AUTO_BOT_MODE|POLYMETEO_LIVE_TRADING_ENABLED|POLYMETEO_LIVE_TRADING_CONFIRM" .env
```

Ожидание:

```text
POLYMETEO_AUTO_BOT_MODE=paper
POLYMETEO_LIVE_TRADING_ENABLED=false
POLYMETEO_LIVE_TRADING_CONFIRM=
```

## Foreground smoke перед systemd

Перед созданием systemd-сервиса полезно один раз запустить staging руками:

```bash
cd /opt/polymeteo_staging
source .venv/bin/activate
python polymeteo_unified.py
```

Если видны импорты, старт Telegram polling и нет падения на timezone/env, можно переходить к `polymeteo-staging.service`.

## Важное про `[STAGING]` в сообщениях

В текущем коде не найден универсальный env-флаг вроде `POLYMETEO_BOT_TAG` или `MESSAGE_PREFIX`, который автоматически добавляет `[STAGING]` ко всем Telegram-сообщениям.

Поэтому на первом этапе различимость делается через:

- отдельного Telegram-бота;
- отдельный staging-чат;
- имя бота в Telegram, например `Polymeteo Staging`.

Если нужен обязательный текстовый префикс `[STAGING]` внутри каждой карточки, это отдельная кодовая задача.
