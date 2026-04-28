# Parallel Consensus Engine Verification Plan

## Observation Window

Run the consensus engine in shadow mode for 30 calendar days. During this period every station forecast stores a primary forecast, consensus forecast, confidence, spread, regime, reason codes, and later a matched truth value from settlement/source verification.

## Metrics

Overall metrics:

- Primary MAE
- Consensus MAE
- Primary median absolute error
- Consensus median absolute error
- Primary bias
- Consensus bias
- Consensus win rate
- Primary win rate
- Tie rate

Minimum split dimensions:

- station
- consensus regime
- model spread bucket
- quality flag
- reason-code family

## Matching Truth

The verification framework joins consensus history with `data/source_verification.jsonl` by `(station, local_date)`. Runtime rows may include `truth_max` only when the settlement source is finalized. Otherwise truth is resolved later from verification rows.

To reduce leakage, the verifier prefers the latest non-closeout row for each station-day. If no pre-closeout row exists, it uses the best available row but keeps the row metadata visible.

## Decision Criteria

Promote candidate:

- consensus MAE is at least 0.2C better than primary overall
- no core trading city degrades by more than 0.2C
- reason-code coverage is sufficient to explain wins and losses
- at least 30 matched station-days exist

Backup/sanity-check candidate:

- consensus MAE is within +/-0.2C of primary
- consensus wins specifically on high-spread, cloud-limited, sea-breeze, or post-peak regimes
- consensus catches primary outliers without causing frequent false corrections

Reject or iterate:

- consensus MAE is worse by 0.2C or more
- it only wins after closeout leakage
- it lacks enough independent model inputs
- confidence is not calibrated to actual error

## Reporting

The module can write:

- `reports/analysis/parallel_consensus_verification_summary.md`
- `reports/analysis/parallel_consensus_verification_rows.csv`

These reports are analysis-only and do not affect production routing.
