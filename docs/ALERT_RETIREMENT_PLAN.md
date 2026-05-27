# Alert Retirement Plan

Status: active mute, legacy quarantine.

## Keep

- `polymeteo_unified.py` command replies and city cards.
- `scripts/thermal_core_printed_bucket_early_executor.py` as a candidate/ledger producer.
- `scripts/thermal_core_upper_no_early_executor.py` as a candidate/ledger producer.
- `scripts/thermal_core_near_deal_alert_watcher.py` as a read-only near-deal report producer.
- `project_auto_trading_bot.py` live/fill notification formatters.

These paths must respect `project_runtime.project_alerts_enabled()` before selecting or sending operator alerts.

## Rewrite

- PRE-ALERT and new day-max cards from `polymeteo_unified.py`.
- Runtime/watchdog cards from `polymeteo_unified.py` and `bot_minute_runtime.py`.
- Night-runner summaries from `night_runner.py`.

Rewrite target: one alert event schema with explicit type, severity, city, strategy, source, idempotency key, and router.

## Retired Or Quarantined

- `scripts/signal_alerter.py`: keep as research/backtest helper only. Do not run as a daemon.
- `scripts/start_alerter.sh`: blocked when `runtime/alerts_disabled` exists.
- `monitor_llbg.py`, `monitor_ltfm.py`, `monitor_ltac.py`, `multi_monitor.py`: legacy/manual monitors only.
- `edge_finder.py`, `market/polymarket_scanner.py`, `backtest.py`, `db/nearby_stations.py`: report scripts only, no Telegram announcements while alerts are disabled.

## Deleted

- `com.polymeteo.monitor.plist`: removed local launchd autostart for the LLBG legacy monitor.

## Runtime Kill Switches

- `runtime/telegram_outbound_disabled` blocks Telegram outbound.
- `runtime/alerts_disabled` blocks operator-facing alert pipelines.

Both files should stay present on local, London, and Amsterdam executor until the new alert router is ready.
