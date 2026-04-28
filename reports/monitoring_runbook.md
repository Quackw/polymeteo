# Monitoring Runbook: Consensus Trading Integration

## Daily Checks

1. Inspect `data/trading_consensus_dashboard.json`.
2. Confirm `shadow_mode` is `true`.
3. Check `alignment_rate_24h` and `alignment_rate_7d`.
4. Review `monitoring_alerts`.
5. Check counts of `DIVERGENCE_MONITOR`, `CONSENSUS_CANDIDATE`, and `BREAKDOWN_STATE`.

## Key Files

- `data/alignment_metrics_hourly.jsonl`
- `data/alignment_metrics_daily.jsonl`
- `data/trading_decisions_log.jsonl`
- `data/consensus_shadow_verification.jsonl`
- `data/trading_consensus_dashboard.json`

## Alert Interpretation

- `alignment_rate_below_70pct`: primary and consensus are disagreeing too often.
- `repeated_breakdown_states`: one forecast path may be missing or malformed.
- `missing_consensus_data_on_active_station`: consensus is not available where expected.

## Operator Actions

- For one-off divergence: do nothing; keep observing.
- For repeated divergence on a city: open city-level investigation.
- For repeated breakdown: inspect input availability and serialization fields.
- For `CONSENSUS_CANDIDATE`: do not trade differently until Gate 3 and Gate 4 pass.

## Rollback

Remove or disable the single call path in `refresh_trade_snapshot()` that computes alignment/decision state. Because this layer is shadow-only, rollback does not require settlement, alert, or trading-rule migration.
