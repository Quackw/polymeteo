# Parallel Consensus Engine Rollout Notes

## Phase 1: Shadow Mode

Status: implemented as the initial rollout mode.

Behavior:

- compute consensus in parallel with primary
- write consensus fields into station state and trade snapshots
- append shadow history rows
- do not alter Telegram main forecast
- do not alter alert logic
- do not alter settlement truth
- do not alter trading decisions

Operator rule: treat consensus as a diagnostic signal only.

## Phase 2: Monitored Comparison

After enough station-days accumulate, run:

```bash
python3 project_parallel_consensus.py
```

This produces a verification report and matched rows from the consensus history and source verification truth rows.

Minimum evidence before any promotion discussion:

- 30 calendar days of shadow rows
- at least 30 matched station-days
- city-level split for core trading cities
- regime split for high-spread and local-limitation days

## Phase 3: Optional Partial Promotion

Only consider partial promotion if verification shows a clear benefit. Acceptable promotion shapes:

- backup only for primary sanity-checks
- confidence dampener when consensus strongly disagrees with primary
- regime-specific override candidate for known weak regimes
- full primary replacement only after a separate formal review

No automatic promotion is included in this rollout.

## Rollback Plan

Rollback is simple because the engine is shadow-only:

1. Stop writing/reading `last_parallel_consensus_info`.
2. Remove the consensus import and call from `refresh_trade_snapshot()`.
3. Leave history/report artifacts intact for postmortem.

If the module raises unexpectedly, the runtime call already catches shadow history write failures. If consensus construction itself becomes noisy, remove the single call site without touching primary forecast logic.

## Non-Goals

- no silent replacement of primary forecast
- no threshold changes
- no settlement changes
- no auto-trading changes
- no user-facing card changes until the 30-day evaluation says the signal is worth exposing
