# 07 Cleanup Plan

- Tracked junk candidates: `0`
- Ignored local/runtime entries: `39`
- Duplicate/parallel format pairs checked: `2`

## Tracked Junk

- PASS: no tracked junk candidates found.

## Ignored Local / Runtime Entries To Keep Out Of Git

- `.DS_Store`
- `.env`
- `.pycache`
- `.pycache_local`
- `.pycache_tmp`
- `.venv-ltac`
- `.venv_ecmwf_ai`
- `.venv_ltac`
- `bot.log`
- `bot_restart.log`
- `data-passive`
- `data`
- `day_state.json`
- `day_state.json.bak_20260426_1518_daymax_restore`
- `day_state.json.bak_20260426_1525_daymax_restore_after_stop`
- `day_state.json.bak_20260426_1530_daymax_restore_final`
- `day_state.json.bak_20260426_1535_daymax_restore_pre_guarded_restart`
- `day_state.json.bak_20260426_1540_daymax_floor_seed`
- `external`
- `forecast_history.json`
- `local_artifacts`
- `logs-passive`
- `logs`
- `models/.DS_Store`
- `models/checkpoints`
- `monitoring/live_status.csv`
- `monitoring/live_status.json`
- `monitoring/nightly_status.csv`
- `monitoring/nightly_status.json`
- `monitoring/summary.md`
- `nearby_stations_result.json`
- `night_runner.log`
- `ops/.DS_Store`
- `ops/ltac/.DS_Store`
- `polymeteo.log`
- `reports`
- `runtime-passive`
- `runtime`
- `trader`

## Duplicate / Parallel Formats

- `config/ltac_data_contracts.yaml` exists=True; `models/metadata/ltac_data_contracts.json` exists=True
  - Action: keep both only if one is source contract and one is generated/materialized metadata; document owner.
- `models/metadata/ltac_canonical_input_map.csv` exists=True; `models/metadata/ltac_canonical_input_map.json` exists=True
  - Action: keep both only if one is source contract and one is generated/materialized metadata; document owner.

## Ambiguous / Truncated Names

- `config/ltac_dns_resolver_test_unreachable.json`

## Recommendations

- Keep `reports/`, `data/`, `logs/`, `runtime/`, `monitoring/*.json/csv`, and `local_artifacts/` ignored.
- Do not delete legacy shadow content; review `project_runtime_vs_preview_diff.py` separately if needed.
- Do not mass-move root Python modules; follow `docs/ROOT_MODULE_MIGRATION_PLAN.md`.
