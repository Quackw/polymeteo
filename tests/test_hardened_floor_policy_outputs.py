from __future__ import annotations

from scripts.polymeteo_hardened_floor_policy_outputs import build_report, render_table


def test_render_table_handles_empty_rows() -> None:
    assert render_table(["A", "B"], []) == "_нет данных_"


def test_build_report_includes_final_recommendation_and_signal_section() -> None:
    report = build_report(
        city_rows=[
            {
                "city": "Tokyo",
                "icao": "RJTT",
                "promotion_eligibility": "separate gate required",
                "trust_level": "watch",
                "promotability_reason": "late-day fragility",
                "overall_robustness_rank": "1",
            },
            {
                "city": "Madrid",
                "icao": "LEMD",
                "promotion_eligibility": "need more history",
                "trust_level": "watch",
                "promotability_reason": "sample thin",
                "overall_robustness_rank": "2",
            },
        ],
        floor_rows=[
            {
                "eval_date": "2026-06-01",
                "city": "Tokyo",
                "icao": "RJTT",
                "peak_regime": "past_peak_or_locked",
                "freshness_bucket": "fresh",
                "nowcast_status": "high",
                "observed_floor": 30.0,
                "baseline_predictedmax": 31.0,
                "shadow_predictedmax": 32.0,
                "delta_abs_error": 1.0,
                "recommendation": "isolate",
            }
        ],
        floor_delta_rows=[
            {
                "icao": "RJTT",
                "peak_regime": "past_peak_or_locked",
                "cases": 1,
                "avg_delta_abs_error": 1.0,
                "max_delta_abs_error": 1.0,
                "worse_cases": 1,
                "helped_cases": 0,
                "cluster_recommendation": "isolate",
            }
        ],
        signal_rows=[
            {
                "scope": "overall_closeout",
                "city": "ALL",
                "icao": "ALL",
                "comparable_n": 30,
                "best_hit_rate": 0.4,
                "last_hit_rate": 0.5,
                "hit_rate_delta_best_minus_last": -0.1,
                "proof_status": "blocked_best_not_proven",
            }
        ],
        station_rows=[
            {
                "city": "Tokyo",
                "icao": "RJTT",
                "station_day_n": 6,
                "bias": 0.5,
                "overforecast_share": 0.7,
                "contract_hit_rate": 0.4,
                "inspection_eligible": True,
                "status": "eligible_for_inspection_only",
                "current_evidence_gap": "needs replay",
            }
        ],
        unblock_rows=[
            {
                "criterion_id": "UBL-001",
                "path": "floor_policy",
                "criterion": "pass narrow replay",
                "mandatory_status": "mandatory",
                "applies_to": "all",
                "current_status": "blocked",
                "missing_evidence": "replay",
            }
        ],
        failure_rows=[
            {
                "fail_id": "FAIL-1",
                "fail_type": "regression",
                "what_it_means": "got worse",
                "blocked_state": "hold",
                "next_analysis": "inspect",
            }
        ],
        failure_state_rows_data=[
            {
                "blocked_item": "runtime calibration changes",
                "baseline_stays": True,
                "cannot_change_now": "runtime",
                "evidence_to_retry": "replay",
                "inspect_only_status": "blocked",
            }
        ],
        gate_rows_data=[
            {
                "rule_id": "G-1",
                "type": "hard_fail",
                "rule": "no regressions",
                "pass_condition": "0 worse cases",
                "blocked_by": "RJTT",
                "soft_warning": "",
            }
        ],
        anti_rows=[{"rule": "no bypass", "prevents": "shortcut", "verify_in_report": "gate"}],
        decision_rows=[{"direction": "current_calibration_candidate", "state": "blocked", "owner_rationale": "unsafe", "what_must_change": "replay pass"}],
        risk_rows=[{"rank": 1, "decision": "ship too early", "harm": "loss", "why_tempting": "looks good", "drift_signal": "regression"}],
        late_rows=[
            {
                "city": "Tokyo",
                "icao": "RJTT",
                "cluster": "confidence-linked late-day",
                "late_day_signal": "late drift",
                "confidence_action": "cap",
                "signal_status": "insufficient_data",
                "policy_response": "separate gate: confidence-first",
            }
        ],
        floor_positive_case_count=0,
    )

    assert "## Signal policy proof" in report
    assert "## Final recommendation" in report
    assert "blocked_best_not_proven" in report
