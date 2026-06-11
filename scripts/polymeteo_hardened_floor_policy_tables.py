from __future__ import annotations

from typing import Dict, List


def unblock_criteria_rows() -> List[Dict]:
    return [
        {
            "criterion_id": "UBL-001",
            "path": "floor_candidate",
            "criterion": "new floor-policy-only walk-forward pass clears every hard gate rule",
            "mandatory_status": "mandatory",
            "applies_to": "replay -> staging",
            "current_status": "missing",
            "missing_evidence": "candidate still has no clean pass under the hardened gate",
        },
        {
            "criterion_id": "UBL-002",
            "path": "floor_candidate",
            "criterion": "late-day and floor-trigger slices stay non-worse, with no critical-city regressions",
            "mandatory_status": "mandatory",
            "applies_to": "replay -> staging",
            "current_status": "missing",
            "missing_evidence": "observed-floor hotspot still worsens every triggered case in current forensics",
        },
        {
            "criterion_id": "UBL-003",
            "path": "floor_candidate",
            "criterion": "critical gate cities stay within MAE/hit-rate guardrails on the replay",
            "mandatory_status": "mandatory",
            "applies_to": "replay -> staging",
            "current_status": "missing",
            "missing_evidence": "current candidate already showed critical-station regression",
        },
        {
            "criterion_id": "UBL-004",
            "path": "floor_candidate",
            "criterion": "validated station-day history expands enough that at least two supporting cities are medium-or-better reliability",
            "mandatory_status": "mandatory_for_staging_story",
            "applies_to": "staging -> prod review",
            "current_status": "missing",
            "missing_evidence": "no city is ready now and proof-point support remains fragile",
        },
        {
            "criterion_id": "UBL-005",
            "path": "signal_policy",
            "criterion": "closeout-first proof shows best_signal beats last_signal overall and in medium-sample cities",
            "mandatory_status": "path-specific mandatory",
            "applies_to": "signal-policy upgrade only",
            "current_status": "missing",
            "missing_evidence": "current closeout evidence still favors last_signal",
        },
        {
            "criterion_id": "UBL-006",
            "path": "station_correction",
            "criterion": "separate station-only gated pass shows persistent station residual can be improved safely",
            "mandatory_status": "path-specific mandatory",
            "applies_to": "station-correction path only",
            "current_status": "missing",
            "missing_evidence": "existing station_correction intervention already failed the gate",
        },
    ]


def failure_taxonomy_rows() -> List[Dict]:
    return [
        {
            "fail_id": "FAIL-001",
            "fail_type": "late_day_floor_fragility",
            "what_it_means": "candidate still breaks in past_peak_or_locked or on floor-trigger rows",
            "blocked_state": "baseline stays; floor candidate cannot move to staging",
            "next_analysis": "tight floor-policy-only replay with late-day slice tables and trigger-only deltas",
        },
        {
            "fail_id": "FAIL-002",
            "fail_type": "critical_city_regression",
            "what_it_means": "overall metrics may look nicer but fragile cities got worse",
            "blocked_state": "candidate remains blocked; no city-level proof claims allowed",
            "next_analysis": "city-level residual and regime audit for the regressed cities before any replay expansion",
        },
        {
            "fail_id": "FAIL-003",
            "fail_type": "insufficient_validation_history",
            "what_it_means": "sample is too small or proof cities are still weak even if candidate looks promising",
            "blocked_state": "no promotion language; at most accumulate more validated history",
            "next_analysis": "history accumulation plus refreshed decision-grade city pass",
        },
        {
            "fail_id": "FAIL-004",
            "fail_type": "confidence_miscalibration",
            "what_it_means": "75+ remains worse than mid-confidence or only works in late-day slices",
            "blocked_state": "no confidence-based authorization and no rollout narrative from high-confidence slices",
            "next_analysis": "confidence-only audit or rebucketing pass, still under walk-forward rules",
        },
        {
            "fail_id": "FAIL-005",
            "fail_type": "signal_policy_weakness",
            "what_it_means": "best_signal still underperforms or lacks enough closeout evidence",
            "blocked_state": "best-signal-first policy remains blocked",
            "next_analysis": "closeout-first signal audit with larger comparable sample",
        },
    ]


def failure_state_rows() -> List[Dict]:
    return [
        {
            "blocked_item": "runtime calibration changes",
            "baseline_stays": True,
            "cannot_change_now": "runtime temperature logic",
            "evidence_to_retry": "new floor-policy-only replay passes hardened gate",
            "inspect_only_status": "floor hotspot remains analysis-only",
        },
        {
            "blocked_item": "threshold changes",
            "baseline_stays": True,
            "cannot_change_now": "trading thresholds / gating thresholds",
            "evidence_to_retry": "temperature-layer evidence is clean first",
            "inspect_only_status": "threshold tuning remains out of scope",
        },
        {
            "blocked_item": "staging promotion",
            "baseline_stays": True,
            "cannot_change_now": "candidate move to staging",
            "evidence_to_retry": "clean narrow replay plus no critical-city regression",
            "inspect_only_status": "staging remains unavailable for failed candidate",
        },
        {
            "blocked_item": "station correction promotion",
            "baseline_stays": True,
            "cannot_change_now": "station-specific intervention rollout",
            "evidence_to_retry": "separate station-only gated pass succeeds",
            "inspect_only_status": "station correction remains inspection-only",
        },
        {
            "blocked_item": "best-signal policy upgrade",
            "baseline_stays": True,
            "cannot_change_now": "best-signal-first rollout policy",
            "evidence_to_retry": "closeout-first proof shows best > last",
            "inspect_only_status": "signal path remains analysis-only",
        },
        {
            "blocked_item": "observed-floor defaulting",
            "baseline_stays": True,
            "cannot_change_now": "observed-floor as default late-day behavior",
            "evidence_to_retry": "non-harmful triggered-case evidence under hardened gate",
            "inspect_only_status": "floor behavior remains isolated",
        },
        {
            "blocked_item": "confidence-based rollout authorization",
            "baseline_stays": True,
            "cannot_change_now": "using high confidence as rollout permission",
            "evidence_to_retry": "confidence monotonicity and honesty improve on replay",
            "inspect_only_status": "confidence remains descriptive, not authorizing",
        },
    ]


def gate_rows() -> List[Dict]:
    return [
        {
            "rule_id": "HF-001",
            "type": "hard_fail",
            "rule": "candidate must already pass formal walk-forward gate",
            "pass_condition": "all hard gate rules green",
            "blocked_by": "walk_forward_fail",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-002",
            "type": "hard_fail",
            "rule": "bias must improve vs baseline",
            "pass_condition": "abs(candidate_bias) < abs(baseline_bias)",
            "blocked_by": "bias_not_improved",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-003",
            "type": "hard_fail",
            "rule": "overforecast must improve vs baseline",
            "pass_condition": "candidate_overforecast_share < baseline_overforecast_share",
            "blocked_by": "overforecast_not_improved",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-004",
            "type": "hard_fail",
            "rule": "no material hit-rate degradation",
            "pass_condition": "candidate_hit_rate >= baseline_hit_rate - 2pp",
            "blocked_by": "material_hit_rate_loss",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-005",
            "type": "hard_fail",
            "rule": "critical cities must not regress",
            "pass_condition": "critical city MAE delta <= +0.10 and hit-rate delta >= -0.10",
            "blocked_by": "critical_city_regression",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-006",
            "type": "hard_fail",
            "rule": "no harmful underforecast flip",
            "pass_condition": "candidate_underforecast_share <= baseline + 10pp and <= 15%",
            "blocked_by": "underforecast_flip",
            "soft_warning": "",
        },
        {
            "rule_id": "HF-007",
            "type": "hard_fail",
            "rule": "high-confidence must not remain worse than mid-confidence",
            "pass_condition": "75+ MAE <= 55-64 MAE + 0.05 and 75+ hit-rate >= 55-64 hit-rate - 0.05",
            "blocked_by": "high_confidence_miscalibration",
            "soft_warning": "warning if 75+ sample < 2",
        },
        {
            "rule_id": "HF-008",
            "type": "hard_fail",
            "rule": "no late-day or floor fragility remains",
            "pass_condition": "past_peak_or_locked slice non-worse and floor-trigger rows do not worsen on average",
            "blocked_by": "late_day_or_floor_fragility",
            "soft_warning": "warning if late-day remains weakest regime",
        },
        {
            "rule_id": "HF-009",
            "type": "hard_fail",
            "rule": "no narrow lucky-slice win",
            "pass_condition": "improvement is not confined to one city, one fold, or one regime family",
            "blocked_by": "narrow_slice_win",
            "soft_warning": "",
        },
        {
            "rule_id": "SW-001",
            "type": "soft_warning",
            "rule": "proof support remains weak if supporting cities still have low reliability",
            "pass_condition": "at least one supporting city reaches medium-or-better reliability",
            "blocked_by": "",
            "soft_warning": "weak_city_support",
        },
    ]


def anti_circumvention_rows() -> List[Dict]:
    return [
        {
            "rule": "no one-city proof",
            "prevents": "mistaking a single city win for general rollout evidence",
            "verify_in_report": "proof-point eligibility remains false for every city",
        },
        {
            "rule": "no tiny-sample promotion",
            "prevents": "using EHAM/EDDM/EPWA/LEMD/LFPG style small samples as proof",
            "verify_in_report": "defer cities remain tagged as need more history",
        },
        {
            "rule": "no best_signal reflex",
            "prevents": "assuming higher edge means better closeout outcome",
            "verify_in_report": "signal policy proof table still compares closeout hit-rate first",
        },
        {
            "rule": "no high-confidence = safe assumption",
            "prevents": "treating 75+ as authorization despite broken monotonicity",
            "verify_in_report": "high-confidence rows remain a hard gate input",
        },
        {
            "rule": "no floor override = safe default assumption",
            "prevents": "re-introducing a mechanism that already worsened all triggered cases",
            "verify_in_report": "hotspot case table and delta table remain visible",
        },
        {
            "rule": "no station hotspot = general solution",
            "prevents": "claiming station correction is validated from one hotspot",
            "verify_in_report": "station correction table separates inspection eligibility from rollout permission",
        },
        {
            "rule": "no raw-score-only promotion",
            "prevents": "treating attractive raw MAE or hit-rate as rollout-ready proof",
            "verify_in_report": "usefulness and disposition still outrank raw score beauty",
        },
    ]


def decision_state_rows() -> List[Dict]:
    return [
        {
            "direction": "current_calibration_candidate",
            "state": "blocked",
            "owner_rationale": "formal walk-forward gate already failed",
            "what_must_change": "new floor-policy-only candidate must clear the hardened gate",
        },
        {
            "direction": "narrow_floor_policy_replay",
            "state": "eligible_for_replay",
            "owner_rationale": "this is the smallest still-valuable next analysis path",
            "what_must_change": "comparison must remain baseline vs floor-policy-only only",
        },
        {
            "direction": "observed_floor_default_behavior",
            "state": "blocked",
            "owner_rationale": "current triggered cases are all harmful",
            "what_must_change": "need non-harmful trigger evidence under hardened gate before any rethink",
        },
        {
            "direction": "best_signal_rollout_policy",
            "state": "blocked",
            "owner_rationale": "closeout evidence still favors last_signal",
            "what_must_change": "need closeout-first best > last proof with larger sample",
        },
        {
            "direction": "station_correction_path",
            "state": "watch",
            "owner_rationale": "a few stations are eligible for inspection, but no rollout-ready evidence exists",
            "what_must_change": "need separate station-only gated pass",
        },
        {
            "direction": "candidate_staging_promotion",
            "state": "blocked",
            "owner_rationale": "no clean replay pass exists yet and staging is not the place to validate a failed candidate",
            "what_must_change": "hardened replay must pass first",
        },
        {
            "direction": "candidate_prod_review",
            "state": "blocked",
            "owner_rationale": "no city is ready now and no staging validation exists",
            "what_must_change": "clean local pass plus future staging smoke plus stronger city evidence",
        },
    ]


def risk_hierarchy_rows() -> List[Dict]:
    return [
        {
            "rank": 1,
            "decision": "roll out a candidate that already failed formal gate",
            "harm": "pushes a known-fragile temperature layer into broader decision surfaces",
            "why_tempting": "some slices still look better and can create a false sense of progress",
            "drift_signal": "people start citing one improved metric while ignoring blocked_by conditions",
        },
        {
            "rank": 2,
            "decision": "treat observed-floor override as safe default behavior",
            "harm": "reintroduces the exact late-day mechanism currently linked to the worst regressions",
            "why_tempting": "it feels intuitively protective after peak because observed floor sounds conservative",
            "drift_signal": "language shifts from 'hotspot' to 'probably safe with tweaks' without new trigger evidence",
        },
        {
            "rank": 3,
            "decision": "use high confidence or best_signal as automatic green light",
            "harm": "turns miscalibrated confidence and stale signal ranking into rollout authorization",
            "why_tempting": "confidence labels and higher edge values are emotionally persuasive",
            "drift_signal": "people reference 75+ or best edge without closeout-first checks",
        },
    ]


def smallest_additional_evidence_set() -> str:
    return (
        "The smallest high-value evidence set is 6-8 additional validated station-day closeouts where floor override would trigger, "
        "all in past_peak_or_locked, spread across at least 3 cities, with at least 2 of those cities coming from the current gate list "
        "(for example EFHK, LTAC, LTFM, or UUWW), plus 1 matched non-trigger late-day control row per city. "
        "That is the tightest set that would materially increase confidence either in killing observed-floor override outright or keeping it isolated."
    )

