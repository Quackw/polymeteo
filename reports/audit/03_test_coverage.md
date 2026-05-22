# 03 Test Coverage

- Test files: `254`
- `tests/__init__.py`: `missing`
- Full unittest status: `PASS`
- Tests run: `1138`

## Full Test Command

`python3 -m unittest discover -s tests -p 'test_*.py'`

```text
t is available
  [CALLBACK] data=shdw_EGLC_no_19.0_20260501 chat=chat-1
  🔒 EGLC day_state floor preserved: 13.0°C > missing°C
  [odds EGLC] live odds fetch failed and no cached context is available
  🔄 EGLC авто-сброс day_max: unknown → 2026-05-19 (старый MAX 18.0°C в 14:20, offset=+1.0h)
  [CALLBACK] data=shdw_EHAM_center_18.0_20260501 chat=chat-1
  [CALLBACK] data=shdw_UUWW_center_27.5_20260501 chat=chat-1
  [CALLBACK] data=shdw_EGLC_buy_19.0_20260501 chat=chat-1
  [CALLBACK] data=shdm_EGLC_buy_14.0_20260501 chat=chat-1
  [CALLBACK] data=shdw_EGLC_wait_19.0_20260501 chat=chat-1
  🔒 LTFM day_state floor preserved: 21.0°C > missing°C
  [odds LTFM] live odds fetch failed and no cached context is available
  🔄 LTFM авто-сброс day_max: unknown → 2026-05-19 (старый MAX 11.0°C, offset=+3.0h)
  [TMR] LTAC: 13 chars
  [TMR] EFHK: 13 chars
  🧾 card signal scoreboard: date=2026-05-07 cities=13 problems=2
  ⚠️ card signal scoreboard skipped: boom
mode=dry-run groups=1 manifest=/private/tmp/iem_asos_manifest_test.csv
  [LTACProvider] [WARNING] event=ltac_read station=LTAC status=stale publish_status=published source_kind=canonical_published_surface legacy_fallback_used=false model_version=ridge__canonical_test fallback_used=false error_reason=forecast_date_mismatch:2026-04-17->2026-04-22
  [LTACProvider] [ERROR] event=ltac_read station=LTAC status=dns_unavailable publish_status=blocked source_kind=legacy_published_latest_forecast_input legacy_fallback_used=true model_version=- fallback_used=false error_reason=live_data_status:dns_unavailable
  [LTACProvider] [WARNING] event=ltac_read station=LTAC status=source_unavailable publish_status=blocked source_kind=legacy_direct_today_result legacy_fallback_used=true model_version=- fallback_used=false error_reason=upstream_source_error
  [LTACProvider] [ERROR] event=ltac_read station=LTAC status=validation_failed publish_status=blocked source_kind=legacy_direct_today_result legacy_fallback_used=true model_version=- fallback_used=false error_reason=missing_required_fields_on_latest_today_row:pressure_reference_hpa
  [LTACProvider] [INFO] event=ltac_read station=LTAC status=success publish_status=published source_kind=canonical_published_surface legacy_fallback_used=false model_version=ridge__canonical_test fallback_used=false error_reason=-
  [LTACProvider] [INFO] event=ltac_read station=LTAC status=success publish_status=- source_kind=legacy_direct_today_result legacy_fallback_used=true model_version=ridge__ckpt_1200__sha256_test fallback_used=false error_reason=-
  [LTACProvider] [ERROR] event=ltac_read station=LTAC status=invalid/latest_missing publish_status=- source_kind=missing legacy_fallback_used=false model_version=- fallback_used=false error_reason=latest_missing
  🧠 QRF feature log: rows=3 resolved=2 exact=1
  ⚠️ QRF feature logging skipped: boom
  ⚖️ model weights recalibration: status=weights_ready stations=1 fallback=0
  ⚠️ model weights recalibration skipped: boom
  🔒 EHAM in-memory day_max floor restored: 16.5°C > 11.0°C в 15:10
  📊 EHAM статистика за день (2026-04-14): реально=15.0°C, прогноз=15.0°C, ошибка=+0.0°C, clouds=None
  🔄 EHAM авто-сброс day_max: 2026-04-14 → 2026-04-15 (старый MAX 15.0°C в 17:00, offset=+2.0h)
  📊 EHAM статистика за день (2026-04-14): реально=15.0°C, прогноз=14.5°C, ошибка=+0.5°C, clouds=None
  🔄 EHAM авто-сброс day_max: 2026-04-14 → 2026-04-15 (старый MAX 15.0°C в 17:00, offset=+2.0h)
  🔒 EHAM day_state floor preserved: 15.0°C > missing°C
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  [WU EHAM] Extra data: line 1 column 5 (char 4)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔄 EHAM авто-сброс day_max: unknown → 2026-05-19 (старый MAX —, offset=+2.0h)
  [WU EHAM] Extra data: line 1 column 5 (char 4)
  🔒 EHAM in-memory day_max floor restored: 15.0°C > missing°C в 10:25
  🔒 EHAM day_state floor preserved: 18.0°C > 12.0°C
[DRY-RUN] Telegram alert:
🚨 THERMAL WATCH: Амстердам
Температура резко ускорилась: +1.0°C за 30 мин.

Цель рынка: 18°C
Рынок оценивает: 35%
Наша вероятность: 62%
Преимущество: +27%

Смысл: рынок мог не успеть переоценить новый прогрев.
Действие: открыть карточку Амстердам и проверить YES вручную.
[DRY-RUN] Telegram alert:
🚨 EXACT_BUCKET_WATCH: Токио
Bucket уже активен: max 20.6°C → 21°C
Расчетный пик: 20.8°C; следующий bucket 22°C не подтвержден.
YES 21°C: 34c | YES 22°C: 18c
Рынок: 34% | Наша: 58% | Edge: +24%
Смысл: не прыгать механически на следующий градус, а проверить удержание exact bucket.
Действие: открыть карточку Токио, сверить WU/NOAA и цену вручную.
[DRY-RUN] Telegram alert:
🚨 FALSE CAP DETECTED (EFHK): Marine shield failing. Dry continental mixing in progress. Temp dip is noise. Breakout highly probable. Look for cheap YES shares.
[DRY-RUN] Telegram alert:
🚨 THERMAL WATCH: Лондон
Температура резко ускорилась: +1.0°C за 30 мин.

Цель рынка: 12°C
Рынок оценивает: 35%
Наша вероятность: 60%
Преимущество: +25%

Смысл: рынок мог не успеть переоценить новый прогрев.
Действие: открыть карточку Лондон и проверить YES вручную.
[DRY-RUN] Telegram alert:
🚨 THERMAL WATCH: Лондон
Температура резко ускорилась: +1.0°C за 30 мин.

Цель рынка: >= 12°C
Рынок оценивает: 35%
Наша вероятность: 60%
Преимущество: +25%

Смысл: рынок мог не успеть переоценить новый прогрев.
Действие: открыть карточку Лондон и проверить YES вручную.
  [odds RJTT] live odds fetch failed; last-known odds kept as context only
  [odds LTAC] live odds fetch failed; last-known odds kept as context only
  [odds EGLC] live odds fetch failed; last-known odds kept as context only
  [odds ZSPD] live odds fetch failed; last-known odds kept as context only
  [odds UUWW] live odds fetch failed; last-known odds kept as context only
  [odds LLBG] live odds fetch failed; last-known odds kept as context only
  [odds LTFM] live odds fetch failed; last-known odds kept as context only
  [odds EGLC] live odds fetch failed; last-known odds kept as context only
  [odds ZSPD] live odds fetch failed; last-known odds kept as context only
  [odds ZGSZ] live odds fetch failed; last-known odds kept as context only
  [odds RJTT] live odds fetch failed; last-known odds kept as context only
  [odds RKSI] live odds fetch failed; last-known odds kept as context only
  [odds RKPK] live odds fetch failed; last-known odds kept as context only
  [odds HKO] live odds fetch failed; last-known odds kept as context only
  [odds KLGA] live odds fetch failed; last-known odds kept as context only
  [odds KLAX] live odds fetch failed; last-known odds kept as context only
  [odds KSEA] live odds fetch failed; last-known odds kept as context only
  [odds KAUS] live odds fetch failed; last-known odds kept as context only
  [odds KDAL] live odds fetch failed; last-known odds kept as context only
  [odds LIMC] live odds fetch failed; last-known odds kept as context only
  [odds EDDM] live odds fetch failed; last-known odds kept as context only
  [odds LFPG] live odds fetch failed; last-known odds kept as context only
  [odds EPWA] live odds fetch failed; last-known odds kept as context only
  [odds EHAM] live odds fetch failed; last-known odds kept as context only
  [odds LEMD] live odds fetch failed; last-known odds kept as context only
  [odds LTAC] live odds fetch failed; last-known odds kept as context only
  [odds EFHK] live odds fetch failed; last-known odds kept as context only
  [odds NZWN] live odds fetch failed; last-known odds kept as context only
  [odds EGLC] live odds fetch failed; last-known odds kept as context only
  🧭 weather core bias corrections: training=10 cities=2 corrections=3
  ⚠️ weather core bias corrections skipped: boom
  📏 weather core calibration: resolved=5
  ⚠️ weather core calibration skipped: boom
  🌦 weather core feature log: rows=3 resolved=2 exact=1
  ⚠️ weather core feature logging skipped: boom
  🌦 weather core scoreboard: snapshots=2 hit=50.0% mae=0.80C
  ⚠️ weather core scoreboard skipped: boom
............/Users/mac/Projects/polymeteo/scripts/anti_upper_neighbor_audit.py:307: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
............................................................................................................................./Users/mac/Projects/polymeteo/scripts/card_signal_scoreboard.py:302: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
..................................................................................................................................................................................................................../Users/mac/Projects/polymeteo/evidence/project_llbg_autonomous_watch.py:663: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  "generated_at_utc": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
........................................................ssss............................................................................................................................/Users/mac/Projects/polymeteo/tests/test_network_readiness_repair_v3.py:118: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  end = datetime.utcnow().replace(minute=0, second=0, microsecond=0)
............................................/Users/mac/Projects/polymeteo/analysis/nothing_happens_report.py:256: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
..................../Users/mac/Projects/polymeteo/scripts/operator_daily_market_report.py:301: DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
  "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
.............................................................................................................................................................................................................................................................................................................................................................................................................................................................................................................................................................
----------------------------------------------------------------------
Ran 1138 tests in 138.742s

OK (skipped=4)

```

## Critical Path Coverage

- `ank`: `7` matching test files
  - `tests/test_ankara_manual_pilot_policy.py`
  - `tests/test_ankara_pilot_log.py`
  - `tests/test_ankara_recent_archive_repair.py`
  - `tests/test_ankara_settlement_refresh.py`
  - `tests/test_ltac_operational_readiness.py`
  - `tests/test_ltac_provider.py`
  - `tests/test_ltac_recent_sources.py`
- `tomorrow`: `1` matching test files
  - `tests/test_tomorrow_narrative_card.py`
- `pm`: `19` matching test files
  - `tests/test_austin_market_history_refresh.py`
  - `tests/test_dallas_market_history_refresh.py`
  - `tests/test_hong_kong_market_history_refresh.py`
  - `tests/test_hot_market_alerts.py`
  - `tests/test_los_angeles_market_history_refresh.py`
  - `tests/test_market_edge_study.py`
  - `tests/test_market_evidence_factory.py`
  - `tests/test_market_repricing.py`
  - `tests/test_milan_market_history_refresh.py`
  - `tests/test_nyc_market_history_refresh.py`
  - `tests/test_operator_daily_market_report.py`
  - `tests/test_paris_tmin_market.py`
  - `tests/test_paris_tmin_market_intelligence.py`
  - `tests/test_polymarket_client.py`
  - `tests/test_polymarket_live_executor.py`
  - `tests/test_polymarket_monitor.py`
  - `tests/test_seattle_market_history_refresh.py`
  - `tests/test_weather_market_backtest_paths.py`
  - `tests/test_wellington_market_history_refresh.py`
- `status`: `5` matching test files
  - `tests/test_autonomous_status.py`
  - `tests/test_minute_runtime_health.py`
  - `tests/test_monitoring.py`
  - `tests/test_runtime_health.py`
  - `tests/test_source_health.py`
- `ltac_contract`: `3` matching test files
  - `tests/test_ltac_operational_readiness.py`
  - `tests/test_ltac_provider.py`
  - `tests/test_ltac_recent_sources.py`
- `ensemble`: `6` matching test files
  - `tests/test_ecmwf_ai_benchmark.py`
  - `tests/test_ecmwf_ai_deepening.py`
  - `tests/test_ensemble_deb_engine.py`
  - `tests/test_istanbul_free_ensemble_sources.py`
  - `tests/test_london_dual_temperature_ensemble.py`
  - `tests/test_polymeteo_2_0_ensemble_registry.py`

## Test Isolation Risk

- WATCH: tests containing network/client patterns; verify they mock calls:
- `tests/test_ankara_settlement_refresh.py`
- `tests/test_austin_market_history_refresh.py`
- `tests/test_auto_trading_bot.py`
- `tests/test_busan_readiness.py`
- `tests/test_chaos_resilience.py`
- `tests/test_city_reply_context.py`
- `tests/test_city_reply_detailed_presenter.py`
- `tests/test_city_reply_payload.py`
- `tests/test_city_trade_base_audit.py`
- `tests/test_dallas_market_history_refresh.py`
- `tests/test_external_vendor_probe.py`
- `tests/test_gamma_anchor.py`
- `tests/test_hong_kong_hko_history.py`
- `tests/test_hong_kong_market_history_refresh.py`
- `tests/test_iem_asos_backfill_fetcher.py`
- `tests/test_los_angeles_market_history_refresh.py`
- `tests/test_milan_market_history_refresh.py`
- `tests/test_nyc_market_history_refresh.py`
- `tests/test_operator_lessons_parser.py`
- `tests/test_paris_dual_readiness.py`
- `tests/test_paris_tmin_evidence_refresh.py`
- `tests/test_paris_tmin_market.py`
- `tests/test_paris_tmin_settlement_verification.py`
- `tests/test_polymarket_live_executor.py`
- `tests/test_polymeteo_2_0_edge_shadow.py`
- `tests/test_qrf_feature_logger.py`
- `tests/test_quant_intel.py`
- `tests/test_resolution_guard.py`
- `tests/test_runtime_health.py`
- `tests/test_seattle_market_history_refresh.py`
- `tests/test_settlement_passports.py`
- `tests/test_shadow_forward_snapshot_sync.py`
- `tests/test_signal_alerter.py`
- `tests/test_strategy_risk_layer.py`
- `tests/test_system_source_reliability_hardening.py`
- `tests/test_wellington_market_history_refresh.py`
- `tests/test_wu_history_confirm.py`
