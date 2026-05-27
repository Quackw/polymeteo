# 02 Code Health

- Python files tracked: `791`
- Critical files checked: `polymeteo_unified.py, project_config.py, project_paths.py, project_runtime.py, night_runner.py`
- TODO/FIXME/HACK/XXX hits: `46`
- Missing local import candidates: `0`
- Environment variables used in code: `52`
- Environment variables missing from `.env.example`: `31`

## Critical File Importability

- `polymeteo_unified.py`: PASS
- `project_config.py`: PASS
- `project_paths.py`: PASS
- `project_runtime.py`: PASS
- `night_runner.py`: PASS

## TODO / FIXME / HACK / XXX

- `analysis/project_unfinished_algorithm_audit.py:73` — `("todo", re.compile(r"\bTODO\b", re.IGNORECASE)),`
- `analysis/project_unfinished_algorithm_audit.py:74` — `("fixme", re.compile(r"\bFIXME\b", re.IGNORECASE)),`
- `analysis/project_unfinished_algorithm_audit.py:75` — `("hack", re.compile(r"\bHACK\b", re.IGNORECASE)),`
- `analysis/project_unfinished_algorithm_audit.py:76` — `("xxx", re.compile(r"\bXXX\b", re.IGNORECASE)),`
- `analysis/project_unfinished_algorithm_audit.py:167` — `lines.append("# Unfinished Algorithm / TODO Audit (Autonomous Night)")`
- `project_product_control_layer.py:472` — `("reports/analysis/unfinished_algorithm_audit.md", "Unfinished algorithm audit missing", "scan codebase for TODO/FIXME/NotImplemented markers"),`
- `project_product_control_layer.py:529` — `next_step="review top TODO/FIXME/NotImplemented markers; either implement or document as intentional",`
- `scripts/build_austin_readiness.py:266` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_austin_readiness.py:272` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_austin_readiness.py:278` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_austin_readiness.py:284` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_busan_readiness.py:415` — `journal_status = "SEEDED" if journal_entries else "TODO"`
- `scripts/build_dallas_readiness.py:266` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_dallas_readiness.py:272` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_dallas_readiness.py:278` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_dallas_readiness.py:284` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_hong_kong_readiness.py:264` — `"status": "DONE" if HKO_DAILY_PATH.exists() else "TODO",`
- `scripts/build_hong_kong_readiness.py:270` — `"status": "DONE" if VHHH_HOURLY_PATH.exists() else "TODO",`
- `scripts/build_hong_kong_readiness.py:276` — `"status": "DONE" if SOURCE_COMPARISON_PATH.exists() else "TODO",`
- `scripts/build_hong_kong_readiness.py:282` — `"status": "DONE" if market_history_seeded() else "TODO",`
- `scripts/build_hong_kong_readiness.py:288` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_los_angeles_readiness.py:275` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_los_angeles_readiness.py:281` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_los_angeles_readiness.py:287` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_los_angeles_readiness.py:293` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_milan_readiness.py:266` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_milan_readiness.py:272` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_milan_readiness.py:278` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_milan_readiness.py:284` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_nyc_readiness.py:266` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_nyc_readiness.py:272` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_nyc_readiness.py:278` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_nyc_readiness.py:284` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_seattle_readiness.py:275` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_seattle_readiness.py:281` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_seattle_readiness.py:287` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_seattle_readiness.py:293` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_shenzhen_readiness.py:299` — `"status": "DONE" if DAILY_PATH.exists() else "TODO",`
- `scripts/build_shenzhen_readiness.py:305` — `"status": "DONE" if MARKET_REFRESH_PATH.exists() else "TODO",`
- `scripts/build_shenzhen_readiness.py:311` — `"status": "DONE" if WU_WEB_PROBE_PATH.exists() else "TODO",`
- `scripts/build_shenzhen_readiness.py:317` — `"status": "SEEDED" if journal_entries else "TODO",`
- `scripts/build_wellington_readiness.py:343` — `probe_status = "DONE_WU_WEB" if wu_web_probe.get("status") == "WU_WEB_MARKET_ALIGNED" else "TODO"`
- `scripts/build_wellington_readiness.py:350` — `journal_status = "SEEDED" if journal_entries else "TODO"`
- `scripts/full_project_audit.py:323` — `if re.search(r"\b(TODO|FIXME|HACK|XXX)\b", line, flags=re.IGNORECASE):`
- `scripts/full_project_audit.py:369` — `f"- TODO/FIXME/HACK/XXX hits: `{len(todo_hits)}`",`
- `scripts/full_project_audit.py:383` — `lines.extend(["", "## TODO / FIXME / HACK / XXX", ""])`

## Missing Local Imports

- PASS: no obvious missing local imports.

## `.env.example` Coverage

Missing from `.env.example`:
- `ADMIN_CHAT_ID`
- `ADMIN_TELEGRAM_BOT_TOKEN`
- `ADMIN_TELEGRAM_CHAT_ID`
- `CODEX_HOME`
- `ECMWF_AIFS_ENS_MEMBERS`
- `ECMWF_AIFS_RUN_DATES`
- `LTAC_DNS_CONFIG_PATH`
- `LTAC_DNS_DISABLE_CACHE`
- `LTAC_MADIS_FILE`
- `LTAC_MADIS_URL`
- `LTAC_MODEL_CHECKPOINTS_DIR`
- `LTAC_PROVIDER_SOURCE_PATH`
- `LTFM_FETCH_SLEEP`
- `POLYMARKET_PROXY`
- `POLYMETEO_DATA_DIR`
- `POLYMETEO_ENABLE_TELEGRAM_LISTENER`
- `POLYMETEO_ENV_FILE`
- `POLYMETEO_LEGACY_SHADOW_DIR`
- `POLYMETEO_LOG_DIR`
- `POLYMETEO_RETENTION_DAYS`
- `POLYMETEO_RETENTION_DELETE`
- `POLYMETEO_RUNTIME_DIR`
- `POLYMETEO_SAFE_PREVIEW_REFRESH_EVERY_CITIES`
- `POLYMETEO_TELEGRAM_OUTBOUND_ENABLED`
- `POLYMETEO_USER_TIMEZONE`
- `RUN_DATE`
- `SOURCE_PREFLIGHT_LIVE_PROBE`
- `TELEGRAM_ADMIN_BOT_TOKEN`
- `TELEGRAM_ADMIN_ID`
- `TRADING_TELEGRAM_BOT_TOKEN`
- `TRADING_TELEGRAM_CHAT_ID`

Documented but not statically detected in code:
- `AG2_API_KEY`
- `AG2_BASE_URL`
- `METOFFICE_ATMOSPHERIC_API_KEY`
- `METOFFICE_LANDOBS_API_KEY`
- `POLYMETEO_AUTO_BOT_ALLOWED_SIDES`
- `POLYMETEO_AUTO_BOT_ENABLED`
- `POLYMETEO_AUTO_BOT_KILL_SWITCH_PATH`
- `POLYMETEO_AUTO_BOT_MAX_ORDERS_PER_RUN`
- `POLYMETEO_AUTO_BOT_MAX_STAKE_USD`
- `POLYMETEO_AUTO_BOT_MODE`
- `POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM`
- `POLYMETEO_DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE`
- `POLYMETEO_DRY_RUN_LEDGER_MIN_ABS_EDGE`
- `POLYMETEO_DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE`
- `POLYMETEO_LIVE_ALLOW_LOW_TRUST`
- `POLYMETEO_LIVE_BASE_STAKE_USD`
- `POLYMETEO_LIVE_DAILY_BUDGET_USD`
- `POLYMETEO_LIVE_LOSS_STREAK_STOP_ENABLED`
- `POLYMETEO_LIVE_MAX_CONSECUTIVE_REAL_LOSSES`
- `POLYMETEO_LIVE_MAX_ORDERS_PER_DAY`
- `POLYMETEO_LIVE_MAX_PRICE`
- `POLYMETEO_LIVE_MAX_RUNTIME_CYCLE_AGE_SECONDS`
- `POLYMETEO_LIVE_MAX_SIGNAL_AGE_MINUTES`
- `POLYMETEO_LIVE_MAX_STAKE_USD`
- `POLYMETEO_LIVE_MIN_ABS_EDGE_PCT`
- `POLYMETEO_LIVE_MIN_PRICE`
- `POLYMETEO_LIVE_MIN_SIZE`
- `POLYMETEO_LIVE_ORDER_TYPE`
- `POLYMETEO_LIVE_REQUIRE_HIGH_PRIORITY`
- `POLYMETEO_LIVE_REQUIRE_RUNTIME_HEALTHY`
- `POLYMETEO_LIVE_STRONG_EDGE_PCT`
- `POLYMETEO_LIVE_STRONG_PRIORITY_SCORE`
- `POLYMETEO_LIVE_STRONG_STAKE_USD`
- `POLYMETEO_LIVE_TOTAL_BUDGET_USD`
- `POLYMETEO_LIVE_TRADING_CONFIRM`
- `POLYMETEO_LIVE_TRADING_ENABLED`
- `POLYMETEO_POLYMARKET_API_KEY`
- `POLYMETEO_POLYMARKET_API_PASSPHRASE`
- `POLYMETEO_POLYMARKET_API_SECRET`
- `POLYMETEO_POLYMARKET_CHAIN_ID`
- `POLYMETEO_POLYMARKET_FUNDER_ADDRESS`
- `POLYMETEO_POLYMARKET_HOST`
- `POLYMETEO_POLYMARKET_PRIVATE_KEY`
- `POLYMETEO_POLYMARKET_SIGNATURE_TYPE`
- `XWEATHER_CLIENT_ID`
- `XWEATHER_CLIENT_SECRET`

## Config / Metadata Validation

- `config/ltac_dns_resolver.json`: PASS — valid
- `config/ltac_dns_resolver_test_unreachable.json`: PASS — valid
- `models/metadata/ltac_data_contracts.json`: PASS — valid
- `models/metadata/intraday_rolling_schema.json`: PASS — valid
- `models/metadata/model_14_meta.json`: PASS — valid
- `models/metadata/ltac_canonical_input_map.json`: PASS — valid
- `models/metadata/feature_schema.json`: PASS — valid
- `config/ltac_data_contracts.yaml`: WATCH — PyYAML not installed; YAML syntax not validated by parser

## Monitoring Freshness

- `monitoring/summary.md`: `fresh` — age=16s size=484
- `monitoring/live_status.csv`: `fresh` — age=16s size=918
- `monitoring/live_status.json`: `fresh` — age=16s size=3363
- `monitoring/nightly_status.csv`: `old` — age=25629s size=268
- `monitoring/nightly_status.json`: `old` — age=25629s size=360

### monitoring/summary.md excerpt

```text
# Monitoring summary

## Live contour
- Status: **OK**.
- METAR pipeline: `fresh` / `healthy` / `noaa_primary`.
- Non-critical source issues: `2`.
- Preview gate: allow `0`, review `5`, blocked `19`.
- Recent log pressure: errors 15m `0`, tracebacks 60m `0`, nameerrors 60m `0`.
- Reasons: non_critical_source_issues=satellite, odds.

## Nightly contour
- Status: **OK**.
- Modules: `26` ok / `0` failed.
- Artifact completeness: `224` / `224` present.
- Reasons: covered cities: 13.

```

## Import Hotspots

- `pathlib` imported in `542` files
- `__future__` imported in `503` files
- `typing` imported in `423` files
- `datetime` imported in `408` files
- `json` imported in `393` files
- `sys` imported in `320` files
- `scripts` imported in `279` files
- `csv` imported in `258` files
- `project_paths` imported in `247` files
- `unittest` imported in `204` files
- `collections` imported in `165` files
- `argparse` imported in `151` files
- `math` imported in `147` files
- `tempfile` imported in `84` files
- `dataclasses` imported in `83` files
- `forecast` imported in `67` files
- `re` imported in `63` files
- `urllib` imported in `59` files
- `zoneinfo` imported in `48` files
- `project_runtime` imported in `45` files
- `os` imported in `44` files
- `evidence` imported in `42` files
- `statistics` imported in `38` files
- `analysis` imported in `34` files
- `market` imported in `34` files
- `time` imported in `33` files
- `project_config` imported in `31` files
- `core` imported in `29` files
- `pandas` imported in `18` files
- `subprocess` imported in `17` files
