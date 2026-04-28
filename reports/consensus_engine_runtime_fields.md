# Parallel Consensus Runtime Fields

## State Field

New station state field:

- `last_parallel_consensus_info`

This name is intentionally separate from `last_consensus_info`, which already means observation/source consensus in the existing runtime.

## Consensus Object

```json
{
  "version": "v1",
  "station": "EGLC",
  "consensus_max": 18.7,
  "consensus_confidence": 74.0,
  "consensus_spread": 1.2,
  "raw_cluster_min": 18.0,
  "raw_cluster_max": 19.2,
  "raw_cluster_mean": 18.6,
  "alignment_with_primary": "aligned",
  "delta_vs_primary": -0.2,
  "consensus_regime": "cloud_limited",
  "consensus_quality_flag": "ok",
  "reason_codes": ["tight_model_cluster", "cloud_penalty_limits_upside"],
  "supporting_models": {"ecmwf_ifs025": 18.4, "gfs_seamless": 19.0},
  "adjustment_summary": {
    "local_adjustment_c": -0.25,
    "station_bias_adjustment_c": 0.0,
    "observed_floor_c": 16.5,
    "taf_tx_c": null
  },
  "raw_model_consensus": 18.8,
  "adjusted_consensus": 18.6,
  "primary_max": 18.8,
  "primary_confidence": 70.0
}
```

## Trade Snapshot Fields

`refresh_trade_snapshot()` now includes:

- `parallel_consensus_max`
- `parallel_consensus_confidence`
- `parallel_consensus_spread`
- `parallel_consensus_quality_flag`
- `parallel_consensus_alignment`
- `parallel_consensus_delta_vs_primary`
- `parallel_consensus_regime`
- `parallel_consensus_reason_codes`

## Trade Feed Fields

`project_trade_feed.py` exports:

- `parallel_consensus_max_c`
- `parallel_consensus_confidence`
- `parallel_consensus_spread_c`
- `parallel_consensus_regime`
- `parallel_consensus_quality_flag`
- `parallel_consensus_alignment`
- `parallel_consensus_delta_vs_primary_c`
- `parallel_consensus_reason_codes`

## History Fields

Rows in `data/parallel_consensus_forecast_history.jsonl` include:

- station
- local_date
- forecast_timestamp_utc
- source
- primary_predicted_max
- primary_confidence
- consensus_predicted_max
- consensus_confidence
- consensus_spread
- consensus_regime
- consensus_quality_flag
- alignment_with_primary
- delta_vs_primary
- reason_codes
- supporting_models
- truth_max when finalized truth is already available
- temperature truth status fields
- closeout and past-peak flags
- source quality/reliability fields

## Compatibility Notes

- Existing primary forecast fields are unchanged.
- Existing observation consensus fields are unchanged.
- Existing Telegram card format is unchanged.
- Existing trading decision logic reads the same primary values as before.
- If consensus fails, the exception is swallowed at the shadow logging boundary and the live path continues.
