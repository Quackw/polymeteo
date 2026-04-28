# 04 Dependencies

- `requirements.txt` exists: `True`
- Main requirements: `['pytz', 'requests']`
- `analysis/requirements-ltac.txt` exists: `True`
- LTAC requirements: `['astral', 'numpy', 'pandas', 'requests', 'scikit-learn']`
- Detected external dependencies: `['astral', 'numpy', 'pandas', 'pytz', 'requests', 'scikit-learn', 'xarray']`

## Findings

- WATCH: detected imports missing from main `requirements.txt`:
- `astral`
- `numpy`
- `pandas`
- `scikit-learn`
- `xarray`

- WATCH: dependencies in `analysis/requirements-ltac.txt` not present in main requirements:
- `astral`
- `numpy`
- `pandas`
- `scikit-learn`

## Top Imports

- `pathlib`: `244`
- `__future__`: `213`
- `typing`: `197`
- `datetime`: `164`
- `json`: `132`
- `unittest`: `118`
- `csv`: `117`
- `sys`: `113`
- `collections`: `69`
- `scripts`: `69`
- `math`: `48`
- `tempfile`: `47`
- `dataclasses`: `38`
- `statistics`: `30`
- `re`: `28`
- `urllib`: `27`
- `zoneinfo`: `27`
- `project_paths`: `25`
- `os`: `21`
- `argparse`: `21`
- `project_runtime`: `20`
- `time`: `18`
- `project_config`: `18`
- `pandas`: `18`
- `numpy`: `14`
- `subprocess`: `10`
- `project_market_repricing`: `10`
- `hashlib`: `9`
- `project_range_hint`: `9`
- `project_model_signal`: `9`
- `telegram_weather_card`: `8`
- `project_weather`: `8`
- `project_paris_tmin_market`: `8`
- `city_reply_payload`: `7`
- `city_reply_context`: `7`
- `threading`: `7`
- `project_historical_hint`: `7`
- `project_backtest_verification`: `7`
- `copy`: `7`
- `project_temperature_truth`: `7`
- `project_wu_history_confirm`: `7`
- `project_llbg_bucket_calibration`: `7`
- `project_llbg_hourly_archive`: `7`
- `sklearn`: `7`
- `project_support_layer_rollout`: `6`
- `project_forecast_engine`: `6`
- `project_trade_feed`: `6`
- `project_source_reliability`: `6`
- `polymeteo_unified`: `6`
- `text_formatters`: `5`
- `card_renderers`: `5`
- `project_trading`: `5`
- `project_confidence`: `5`
- `project_source_verification`: `5`
- `project_ecmwf_ai_benchmark`: `5`
- `city_reply_semantic_adapter`: `4`
- `project_polymarket_client`: `4`
- `project_station_consensus`: `4`
- `project_hot_market_alerts`: `4`
- `project_performance`: `4`
