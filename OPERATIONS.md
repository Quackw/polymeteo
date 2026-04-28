# Operations

Этот файл нужен для простого и безопасного управления weather-ботом.

## Основные команды

Запуск:

```bash
./run_bot.sh
```

Проверка состояния:

```bash
./check_health.sh
```

Перезапуск:

```bash
./restart_bot.sh
```

Остановка:

```bash
./stop_bot.sh
```

## Что показывает healthcheck

Скрипт `./check_health.sh` выводит:

- `PID` — найденный процесс бота
- `Process` — видим ли мы живой процесс
- `Healthcheck` — свежий ли heartbeat-файл
- `Runtime status`:
  - `ok` — бот работает штатно
  - `degraded` — бот жив, но часть внешних источников сейчас нестабильна
  - `legacy-ok` — heartbeat записан старым форматом, это не авария
- `Degraded endpoints` — какие внешние сервисы сейчас деградировали

## Где смотреть файлы

- Основной лог запуска: `logs/bot_manual.log`
- Runtime-лог сети и ошибок: `logs/runtime.log`
- Heartbeat: `runtime/polymeteo_healthcheck.txt`
- Snapshot-датасет для бэктеста: `data/backtest_snapshots/`

## Как понимать деградацию

Если `Runtime status: degraded`, это обычно значит:

- Telegram отвечает нестабильно
- DNS/VPN сейчас ломает доступ к внешним API
- AviationWeather / NOAA / Polymarket временно недоступны

Это не обязательно означает, что бот упал. Сначала всегда проверяйте `./check_health.sh`.

## Рекомендуемый порядок действий

1. Выполнить `./check_health.sh`
2. Если `Healthcheck: true`, но `Runtime status: degraded`, подождать стабилизации сети
3. Если heartbeat несвежий или бот реально не отвечает, выполнить `./restart_bot.sh`
4. Если нужно постоянное наблюдение, запускать `./bot_supervisor.sh`

## Важно

- Скрипты управления не трогают торговую папку `trader/`
- Weather-бот и `trader/` сейчас считаются разными продуктами
- Живые данные и runtime-файлы не нужно бездумно коммитить в Git
