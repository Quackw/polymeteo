# Preview Gate Analysis - 2026-04-28

## Summary

Current operator surface shows `allow=0`, `review=0`, `blocked=13`. The audit request mentioned 12 blocked items, but the current local evidence contains 13 blocked preview candidates.

Verdict: the preview gate is not broken in a way that would allow unsafe trading. It is conservative and currently blocks every candidate. The main product issue was observability: the report used one `confidence` column even though the gate decision can depend on policy confidence from `current_positioning_matrix.csv`, while the operator sees live signal confidence from runtime state.

Fix applied in code: `runtime_preview_gate.py` now separates `signal_confidence` from `gate_confidence`, computes `confidence_margin` from the gate confidence, and migrates `preview_gate_history.csv` safely when the CSV schema changes.

## Blocked Candidates

| ICAO | Class | Signal conf | Gate conf | Threshold | Main gates | Read |
| --- | --- | ---: | ---: | ---: | --- | --- |
| RJTT | late_day_regime_lock | 70.0 | 88.0 | 68.0 | lead_lag_gate, regime_gate | Legitimate late/regime block. |
| ZSPD | shadow_only_policy | 85.0 | 72.0 | 0.0 | shadow_only_policy | Intentional shadow-only city. |
| LLBG | market_structural | 65.0 | 56.0 | 68.0 | lead_lag_gate, confidence_gate, market_sanity_gate | Gate confidence is below threshold. |
| EHAM | market_structural | 69.0 | 56.0 | 68.0 | lead_lag_gate, confidence_gate, market_sanity_gate | Gate confidence is below threshold despite live signal looking acceptable. |
| EPWA | shadow_only_policy | 79.0 | 56.0 | 0.0 | shadow_only_policy | Intentional shadow-only city. |
| UUWW | late_day_regime_lock | 90.0 | 82.0 | 68.0 | lead_lag_gate, regime_gate, market_sanity_gate | Confidence OK, but timing/market gates block. |
| LTFM | shadow_only_policy | 89.0 | 56.0 | 0.0 | shadow_only_policy | Intentional shadow-only city. |
| EFHK | market_structural | 89.0 | 56.0 | 68.0 | lead_lag_gate, confidence_gate, market_sanity_gate | Gate confidence is below threshold. |
| LEMD | late_day_regime_lock | 83.0 | 56.0 | 68.0 | lead_lag_gate, regime_gate, confidence_gate, market_sanity_gate, peak_timing_gate | Multiple legitimate late/timing blocks. |
| LFPG | late_day_regime_lock | 77.0 | 56.0 | 68.0 | lead_lag_gate, regime_gate, confidence_gate, market_sanity_gate, peak_timing_gate | Multiple legitimate late/timing blocks. |
| EDDM | market_structural | 55.0 | 56.0 | 68.0 | lead_lag_gate, confidence_gate, market_sanity_gate | Legitimate confidence and market-sanity block. |
| EGLC | promotion_or_evidence | 73.0 | 56.0 | 80.0 | promotion_ceiling, lead_lag_gate, regime_gate, confidence_gate, market_sanity_gate | Correctly blocked by guarded-live promotion ceiling. |
| LTAC | market_structural | 84.0 | 56.0 | 68.0 | lead_lag_gate, confidence_gate | Live signal is high, but gate confidence is still conservative. |

## Category Breakdown

| Category | Count | Meaning | Action |
| --- | ---: | --- | --- |
| shadow_only_policy | 3 | City is intentionally not eligible for preview/live path. | Keep block. |
| late_day_regime_lock | 4 | Timing/regime says the signal is too late or blind for safe preview. | Keep block. |
| market_structural | 5 | Lead-lag, market sanity, or policy confidence does not support preview. | Keep block; improve evidence freshness. |
| promotion_or_evidence | 1 | Promotion ceiling prevents a higher-risk city from entering guarded/live mode. | Keep block. |

## False Positive Review

No block was removed by loosening trading rules. The cleanup is transparency-focused:

- Before: the report could show `confidence=84` and still say confidence gate failed, which looked like a false block.
- Cause: gate logic was evaluating policy confidence from `current_positioning_matrix.csv`, while the report displayed live signal confidence.
- After: both values are visible as `signal_confidence` and `gate_confidence`; `confidence_margin` is computed from `gate_confidence`.
- Result: the operator can see whether the block is caused by the live signal, the policy matrix, promotion ceiling, timing, or market sanity.

## Gate Logic

The gate is currently strict by design:

- `shadow_only_policy` blocks cities that are not approved for preview.
- `promotion_ceiling` blocks cities from moving past their current evidence tier.
- `lead_lag_gate` blocks cases where market/action timing is ahead of our signal.
- `regime_gate` blocks late-day, closeout, or blind timing regimes.
- `market_sanity_gate` blocks cases where the market context is not reliable enough.
- `confidence_gate` now explicitly uses `gate_confidence`, not the visually displayed live signal confidence.

## Remaining Work

Next concrete action: refresh or inspect the producer of `current_positioning_matrix.csv`. Several cities show live signal confidence above threshold but gate confidence fixed at `56.0`, which may be a stale/conservative policy input. That is not a preview gate bug, but it can make the product feel too frozen if the matrix is not refreshed with current evidence.

Operational verdict: preview gate is safe to keep enabled. It is not ready to promote signals because all 13 candidates remain blocked, but the reason for each block is now visible.
