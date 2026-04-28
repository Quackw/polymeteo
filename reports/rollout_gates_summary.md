# Rollout Gates Summary

## Gate 1: Engineering Readiness

Status: implemented.

Requirements:

- alignment metrics module exists
- decision interface module exists
- snapshot integration is backward-compatible
- tests cover metrics, decision states, and integration safety
- dashboard JSON can be written

## Gate 2: Shadow Verification Readiness

Status: not passed yet.

Requirements:

- 14 days of stable shadow logging
- no repeated `BREAKDOWN_STATE` bugs
- acceptable data completeness
- anomaly alerts are sane and not noisy

## Gate 3: Statistical Evaluation

Status: not passed yet.

Requirements:

- 30-day verification complete
- consensus beats primary or shows a clear station/regime niche
- no major consensus bias blow-up
- winner statistics are auditable

## Gate 4: Production Influence Approval

Status: locked.

Requirements:

- explicit trading/risk owner approval
- rollback tested
- override scope documented
- on-call monitoring ready

## Current Policy

Consensus can be measured and labeled as `CONSENSUS_CANDIDATE`, but it cannot override live trading or primary forecast routing.
