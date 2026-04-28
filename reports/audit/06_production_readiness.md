# 06 Production Readiness

- Ops files: `14`
- systemd files: `9`
- `.env.example` variables: `11`

## systemd Validation

- `ops/ltac/systemd/ltac-closeout.service`: `PASS`
- `ops/ltac/systemd/ltac-closeout.timer`: `PASS`
- `ops/ltac/systemd/ltac-healthcheck.service`: `PASS`
- `ops/ltac/systemd/ltac-healthcheck.timer`: `PASS`
- `ops/ltac/systemd/ltac-nowcast.service`: `PASS`
- `ops/ltac/systemd/ltac-nowcast.timer`: `PASS`
- `ops/polymeteo/systemd/polymeteo-bot.service`: `PASS`
- `ops/polymeteo/systemd/polymeteo-prod.service`: `PASS`
- `ops/polymeteo/systemd/polymeteo-staging.service`: `PASS`

## .gitignore Checks

- `.env excluded`: `PASS`
- `__pycache__ excluded`: `PASS`
- `*.pyc excluded`: `PASS`
- `logs excluded`: `PASS`
- `runtime excluded`: `PASS`
- `reports excluded`: `PASS`
- `data excluded`: `PASS`
- `monitoring runtime excluded`: `PASS`
- `backtest_results excluded`: `WATCH`

## .env.example Variables

- `AG2_API_KEY`
- `AG2_BASE_URL`
- `CHECKWX_API_KEY`
- `GRIBSTREAM_API_TOKEN`
- `METEOBLUE_API_KEY`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `WU_API_KEY`
- `WU_HISTORY_API_KEY`
- `XWEATHER_CLIENT_ID`
- `XWEATHER_CLIENT_SECRET`

- PASS: `.env.example` contains placeholder values, not real secrets.
