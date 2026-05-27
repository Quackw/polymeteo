# City B Promotion Review 2026-05-27

## Scope

Read-only review of current B-to-A city candidates after merging the Goroda product tooling.

Candidates:

- `HKO` Hong Kong
- `KLAX` Los Angeles / LAX
- `KLGA` NYC / LaGuardia
- `KSEA` Seattle / Sea-Tac
- `RKPK` Busan

Commands run:

- `python3.13 scripts/build_city_promotion_review.py`
- `python3.13 scripts/build_city_manual_promotion_review.py`

Safety:

- No live gates changed.
- No alert allowlists changed.
- No sizing, execution, or risk policy changed.
- Output reports are ignored runtime analysis artifacts under `reports/analysis/`.

## Summary

The generic promotion review marks all five B candidates as `PROMOTION_REVIEW`, but the manual review keeps all five shadow-only for now.

Manual outcomes:

- `keep_shadow_more_evidence`: `HKO`, `KSEA`
- `keep_shadow_source_risk`: `KLAX`, `KLGA`, `RKPK`
- `ready_for_operator_micro_live_review`: none

## City Decisions

| ICAO | City | Current Rating Path | Manual Outcome | Evidence | Blocker | Next Action |
| --- | --- | --- | --- | --- | --- | --- |
| `HKO` | Hong Kong | `B_TO_A_NOW` | `keep_shadow_more_evidence` | Forward `14`; NO `2/2`; active-window audit present | Closed strategy sample is still small | Collect more closed outcomes and rerun manual promotion review. |
| `KSEA` | Seattle / Sea-Tac | `B_TO_A_NOW` | `keep_shadow_more_evidence` | Forward `14`; NO `2/2`; active-window audit present | Closed strategy sample is still small | Collect more closed outcomes and rerun manual promotion review. |
| `KLAX` | Los Angeles / LAX | `B_TO_A_NOW` | `keep_shadow_source_risk` | Forward `14`; NO `2/2`; active-window audit present | Source history warns about closeout false upside; sample is still small | Keep shadow-only and review false-upside closeout cases before any micro-live permission. |
| `KLGA` | NYC / LaGuardia | `B_TO_A_NOW` | `keep_shadow_source_risk` | Forward `14`; NO `1/1`; avoid `9/9`; active-window audit present | Source history warns about closeout false upside | Keep shadow-only and review false-upside closeout cases before any micro-live permission. |
| `RKPK` | Busan | `B_TO_A_NOW` | `keep_shadow_source_risk` | Forward `15`; NO `3/4`; active-window audit present | Source history warns about closeout false upside | Keep shadow-only and review false-upside closeout cases before any micro-live permission. |

## Recommended Next Step

Do not promote any B city to A automatically.

The safest next workstream is:

1. For `HKO` and `KSEA`, collect more closed outcomes while staying shadow-only.
2. For `KLAX`, `KLGA`, and `RKPK`, build a false-upside closeout review before any micro-live permission.
3. Rerun `build_city_manual_promotion_review.py` after those inputs improve.

Priority order:

1. `HKO` and `KSEA`: easiest path because they are blocked by sample size, not source-risk.
2. `RKPK`: best source-risk candidate to investigate first because it has the largest NO sample among the source-risk group.
3. `KLAX` and `KLGA`: keep shadow-only until false-upside history is reviewed.
