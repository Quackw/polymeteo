# Polymeteo Data Contracts Audit

Generated: 2026-05-11
Scope: sampled runtime files in `data/` and `reports/analysis/`. No data was modified or deleted.

## Summary

Most active runtime files are readable and internally consistent enough for current scripts. The main risk is not corruption; it is schema drift:

- old/new timestamp fields coexist: `timestamp`, `timestamp_utc`, `ts`;
- old/new date fields coexist: `local_date`, `date_local`, `target_local_date`, `trade_date`;
- market bucket fields coexist: `bucket_c`, `strike`, `market_strike`, `target_bucket`, `contract_label`;
- some files are intentionally sparse because they mix live/provisional rows with confirmed closeout rows;
- Herbie raw backfill includes many `download_error` / no-data rows that downstream code must keep treating as observation-only.

## Dataset Table

| Dataset | Path | Format | Observed Status | Key Fields Observed | Issues / Notes |
|---|---|---|---|---|---|
| Day state | `data/day_state.json` | JSON object keyed by ICAO | ok | top-level ICAO keys: `UUWW`, `LLBG`, `LTFM`, `EGLC`, `ZSPD`, `RJTT`, `RKSI`, `EDDM`, `LFPG`, `EPWA`, `EHAM`, `LEMD`, `LTAC`, `EFHK` | Contract is object-per-city, not row list. Consumers must not assume JSONL/rows. |
| Source closeout audit | `data/source_closeout_audit.jsonl` | JSONL | ok/minor | `timestamp_utc`, `icao`, `date_local`, `reason`, `day_max`, `consensus_status`, `temperature_phase` | `day_max` absent/null in a few rows; acceptable for non-final/provisional closeout. |
| Dry-run signal audit | `data/dry_run_signal_audit.jsonl` | JSONL | ok/minor | `timestamp_utc`, `icao`, `city`, `target_local_date`, `decision`, `market_prob`, `our_prob`, `day_max` | Some `current_temp`, `day_max`, `decision_score` null. This is normal during partial snapshots but should be documented. |
| Dry-run ledger | `data/dry_run_ledger.jsonl` | JSONL | fragile/minor | `timestamp`, `city`, `position`, `strike`, `bot_prob`, `implied_prob`, optional `target_local_date` | Uses old `timestamp` and `strike` naming. Newer scripts should normalize before joining. |
| Operator shadow trades | `data/operator_shadow_trades.jsonl` | JSONL | fragile/minor | `timestamp` or `timestamp_utc`, `icao`, `action`, `market_strike`, `target_local_date`, `execution_mode` | Mixed old/new rows. Some old rows do not have `timestamp_utc`; joins must fallback to `timestamp`. |
| Micro-live entries | `data/micro_live_entries.jsonl` | JSONL | missing/empty | expected from `project_micro_live_entries.py` | File does not exist yet. This is acceptable until first `/entry`/micro trade entry is recorded. |
| QRF feature log | `data/qrf_feature_log.jsonl` | JSONL | ok/large | `feature_schema_version`, `feature_key`, `timestamp_utc`, `icao`, `city`, `local_date`, many feature columns | Large file (~96 MB). Schema version exists, which is good. Needs retention/Parquet plan if growth continues. |
| Weather core feature log | `data/weather_core_feature_log.jsonl` | JSONL | ok/large | `timestamp_utc`, `icao`, `city`, `local_date`, `confidence`, `day_max_c`, `exact_bucket_hit`, correction fields | Correction fields currently mostly null in sample. That is acceptable while correction is shadow/partial. |
| NO/avoid candidates | `data/polymeteo2_no_avoid_candidates.jsonl` | JSONL | ok | `candidate_key`, `icao`, `city`, `local_date`, `bucket_c`, `mode`, `no_price`, `edge_pct`, `seen_count` | Good candidate-key contract. Keep append-only. |
| Today strategy desk history | `data/polymeteo2_today_strategy_desk_history.jsonl` | JSONL | ok/small | `candidate_key`, `icao`, `city`, `local_date`, `bucket_c`, `desk_action`, `battle_side`, `priority` | Good for morning replay; small sample size. |
| Herbie raw shadow | `data/polymeteo2_herbie_tmax_shadow.jsonl` | JSONL | fragile/by design | `generated_at_utc`, `icao`, `city`, `model`, `mode`, `cycle_utc`, optional `local_date`, `download_error`, `forecast_tmax_c` | Sample includes many no-data/download-error rows. Downstream must filter by status before scoring. |
| Herbie bucket probabilities | `data/polymeteo2_herbie_bucket_probabilities.jsonl` | JSONL | ok | `icao`, `city`, `local_date`, `cycle_utc`, `forecast_tmax_c`, `best_bucket_c`, `probabilities`, `probability_rows` | Good probabilistic contract. |
| Herbie probability scoreboard | `data/polymeteo2_herbie_probability_scoreboard.jsonl` | JSONL | ok/minor | `icao`, `city`, `local_date`, `best_bucket_c`, `probability_assigned_to_truth`, `abs_bucket_error` | Many rows are unscored because final facts are missing/provisional. Correct behavior: only confirmed facts count seriously. |
| Strategy risk nightly run | `reports/analysis/polymeteo_2_0_strategy_risk_nightly_run.json` | JSON | ok | `generated_at_utc`, `mode`, `schema_version`, `steps`, `summary` | Good machine-readable nightly summary. |
| City trust radar | `reports/analysis/polymeteo_2_0_city_trust_radar.json` | JSON array | ok | `icao`, `city`, `city_status`, `trust_level`, `battle_side`, `herbie_trust`, `no_wins`, `no_losses` | Good for morning report/card integration. |
| Today strategy desk | `reports/analysis/polymeteo_2_0_today_strategy_desk.json` | JSON array | ok | `icao`, `city`, `local_date`, `bucket_c`, `desk_action`, `city_status`, `trust_level`, `model_context` | Good for daily radar. |
| Micro-live replay | `reports/analysis/polymeteo_2_0_micro_live_replay.json` | JSON | ok/empty | currently no rows | Empty because no micro-live entries file exists yet. |

## Contract Risks

### 1. Timestamp normalization

Current files use multiple timestamp names. New readers should normalize in this order:

1. `timestamp_utc`
2. `generated_at_utc`
3. `first_seen_at_utc`
4. `timestamp`
5. `ts`

Recommended canonical field for new rows: `timestamp_utc`.

### 2. Date normalization

Current files use `local_date`, `date_local`, `target_local_date`, and `trade_date`.

Recommended canonical field for new city-day rows: `local_date`.

Readers should fallback:

1. `local_date`
2. `target_local_date`
3. `date_local`
4. `trade_date`

### 3. Bucket normalization

Current files use `bucket_c`, `strike`, `market_strike`, `target_bucket`, and text labels.

Recommended canonical field for new strategy rows: `bucket_c` as integer Celsius.

Text labels like `contract_label` and `market_label` should be treated as display fields only.

### 4. Confirmed vs provisional facts

Herbie scoreboards and strategy replay include many rows where truth is not final. The standing rule is correct:

- confirmed rows can be scored;
- provisional/future-local rows are observation-only;
- no strategy PnL should be presented as evidence from provisional rows.

### 5. Large append-only logs

Large files are currently workable but will become harder to query:

- `data/qrf_feature_log.jsonl` ~96 MB
- `data/weather_core_feature_log.jsonl` ~49 MB
- recent `data/backtest_snapshots/*.jsonl` around 20-25 MB per day
- `reports/analysis/preview_gate_history.csv` ~107 MB
- `reports/analysis/qrf_feature_log_shadow.jsonl` ~76 MB

Recommended next step: keep JSONL as source-of-truth, but add generated Parquet/summary indexes for heavy replay.

## Proposed Canonical Contracts

### City-Day Fact Row

Required:

- `icao`: string
- `city`: string
- `local_date`: `YYYY-MM-DD`
- `timestamp_utc`: ISO string for row generation/event time
- `final_temp_c`: number or null
- `fact_status`: `confirmed` / `provisional` / `missing`
- `source`: string

### Strategy Candidate Row

Required:

- `candidate_key`: stable string
- `timestamp_utc`: ISO string
- `icao`: string
- `city`: string
- `local_date`: `YYYY-MM-DD`
- `bucket_c`: integer
- `mode`: `NO_candidate_shadow` / `avoid_yes` / `watch_only` / other known mode
- `market_probability`: number or null
- `no_price`: number or null
- `edge_pct`: number or null
- `shadow_only`: true

### Model Voice Row

Required:

- `timestamp_utc`: ISO string
- `icao`: string
- `city`: string
- `local_date`: `YYYY-MM-DD`
- `model`: string
- `cycle_utc`: ISO string
- `window_type`: `T_minus_30h` / `T_minus_18h` / `T_minus_12h` / `T_minus_6h` / `unknown`
- `forecast_tmax_c`: number or null
- `status`: `ok` / `no_data` / `error`

## Migration Plan

No migration was executed in this audit. Safe future migration should be additive:

1. Add normalizer helpers that read old and new field names.
2. Write new rows with canonical fields while preserving old fields for one transition period.
3. Update reports to read canonical fields first and old fields as fallback.
4. Only after all reports pass, consider backfilling canonical aliases into derived files.
5. Never rewrite original raw/ledger history without a backup and explicit task.
