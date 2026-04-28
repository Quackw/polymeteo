# Parallel Consensus Engine Design

## Goal

The parallel consensus engine is a shadow-only Tmax forecast layer. It does not replace the current primary forecast, does not change settlement truth, does not change alerts, and does not change trading decisions. Its purpose is to answer one engineering question after a 30-day observation window: does a transparent consensus brain improve forecast quality versus the current primary engine?

## Architecture

- Module: `project_parallel_consensus.py`
- Runtime integration point: `refresh_trade_snapshot()` in `polymeteo_unified.py`
- Export surface: `project_trade_feed.py`
- History file: `data/parallel_consensus_forecast_history.jsonl`
- Verification report: `reports/analysis/parallel_consensus_verification_summary.md`

The runtime still computes the primary forecast first. The consensus engine then receives the same available forecast context and returns a serializable `parallel_consensus_info` object. The primary decision path remains unchanged.

## Inputs

The first version uses only existing runtime inputs:

- `primary_max` and primary confidence
- `model_maxes`, `model_max_avg`, and `model_max_range`
- TAF TX when parsed and relevant
- local adjustment fields from `last_factors`
- current temperature and day max as monotonic observation floors
- nowcast status
- day-state status
- source reliability score when available
- station systematic bias as a small capped correction

No new external source is invented by this layer.

## Aggregation Logic

The engine is not a simple average. It builds a weighted model cluster:

- ECMWF/IFS/AIFS family has the highest model weight.
- GFS/GEFS, ICON, Met Office/UKMO, ARPEGE, Meteoblue and regional models get lower weights.
- Unknown model names are accepted with a conservative low weight.
- TAF TX is treated as a constraint/signal, not as a full model replacement.

The raw model consensus is then adjusted lightly by existing local signals. These local adjustments are capped because the primary forecast already applied most of them. Observed current temperature and `day_max` act as a monotonic floor, so the shadow forecast cannot fall below what the system has already observed.

## Confidence Framework

`consensus_confidence` is on the same 0-100 scale as the primary runtime confidence. It increases when independent models cluster tightly and source reliability is good. It decreases when model spread is wide, model inputs are sparse, TAF conflicts with the model cluster, nowcast risk is active, or the consensus diverges materially from primary.

## Explainability

Each output includes reason codes such as:

- `tight_model_cluster`
- `wide_model_spread`
- `taf_conflicts_with_model_cluster`
- `cloud_penalty_limits_upside`
- `actual_max_floor_active`
- `large_delta_vs_primary`
- `source_reliability_supports_consensus`

These codes are intentionally compact and machine-readable, so future audits can group errors by cause.

## Runtime Object

The consensus object is stored under `last_parallel_consensus_info` to avoid colliding with the existing observation consensus field `last_consensus_info`.

Core fields:

- `consensus_max`
- `consensus_confidence`
- `consensus_spread`
- `consensus_regime`
- `consensus_quality_flag`
- `alignment_with_primary`
- `delta_vs_primary`
- `reason_codes`
- `supporting_models`
- `adjustment_summary`

## Known Failure Modes

- Sparse model input can make consensus too close to primary. The engine marks this as `low_data`.
- Post-peak snapshots can leak actual max into consensus through the monotonic floor. Verification prefers latest pre-closeout rows when available.
- Station-specific bias is only lightly applied in v1 to avoid overfitting.
- The engine does not yet learn weights automatically. Weight promotion must wait for verification evidence.
