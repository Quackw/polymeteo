# Polymeteo Autonomous Server Operations

Цель: сервер сам собирает погоду, строит shortlist, фиксирует paper/live-candidates, проверяет live-readiness и пишет один понятный статус.

## Контуры

- `polymeteo.service` — основной Telegram/weather bot.
- `polymeteo-autobot.service` — отдельный автономный loop: strategy desk → shortlist → live readiness → guarded auto bot → replay/status.
- `reports/analysis/polymeteo_autonomous_status.md` — главный человеческий статус.
- `reports/analysis/polymeteo_autonomous_status.json` — машинный статус.
- `data/auto_bot_orders.jsonl` — ledger всех auto-bot решений.
- `data/auto_bot_kill_switch` — аварийный стоп live-исполнения.

## Безопасность реальных денег

Live order не уйдёт, пока одновременно не выполнено всё:

- `POLYMETEO_AUTO_BOT_MODE=live`
- `POLYMETEO_LIVE_TRADING_ENABLED=true`
- `POLYMETEO_LIVE_TRADING_CONFIRM=I_ACCEPT_REAL_MONEY_RISK`
- установлен и готов Polymarket CLOB SDK
- заполнены Polymarket credentials
- нет файла `data/auto_bot_kill_switch`
- сигнал свежий, high priority, не low trust, edge выше порога
- runtime полностью healthy: нет stale/failed/partial городов и источников
- не превышены дневной/общий budget limits

Для первых $20 дефолтные лимиты:

- base stake: `$1`
- strong stake: `$2`
- max stake: `$2`
- daily budget: `$10`
- total budget: `$20`
- max live orders per day: `8`
- allowed sides по умолчанию: `NO`

## Команды проверки

```bash
cd /opt/polymeteo
systemctl status polymeteo --no-pager -l
systemctl status polymeteo-autobot --no-pager -l
python scripts/polymeteo_autonomous_status.py
cat reports/analysis/polymeteo_autonomous_status.md
python scripts/polymeteo_2_0_live_readiness.py
cat reports/analysis/polymeteo_live_readiness.md
```

## Запуск auto-bot loop на сервере

```bash
cd /opt/polymeteo
cp ops/polymeteo/systemd/polymeteo-autobot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now polymeteo-autobot.service
systemctl status polymeteo-autobot --no-pager -l
journalctl -u polymeteo-autobot -n 100 --no-pager
```

## Emergency Stop

```bash
cd /opt/polymeteo
touch data/auto_bot_kill_switch
python scripts/polymeteo_autonomous_status.py
```

Удалять kill-switch можно только после ручной проверки:

```bash
rm -f data/auto_bot_kill_switch
```

## Что смотреть каждый день

1. `polymeteo_autonomous_status.md`: всё ли работает автономно.
2. `polymeteo_2_0_auto_bot.json`: что бот выбрал/пропустил/заблокировал.
3. `polymeteo_2_0_micro_live_replay.md`: как закрываются micro/paper сделки.
4. `polymeteo_live_readiness.md`: готов ли слой реального исполнения.
