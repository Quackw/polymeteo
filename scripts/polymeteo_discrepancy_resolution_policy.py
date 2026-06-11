from __future__ import annotations

from typing import Dict, List, Sequence


CONFLICT_META = {
    "city_rollout": {
        "id": "CF-001",
        "type": "stale_priority_layer",
        "severity": "high",
        "confidence_in_conflict": "high",
        "who_should_review": "calibration reviewer + release owner",
        "minimum_extra_evidence_needed": "fresh decision-grade city pass after next gated candidate",
        "safe_action_now": "treat decision-grade eligibility as source of truth",
        "unsafe_action_to_avoid": "using older caution bucket as rollout permission",
    },
    "station_fixes": {
        "id": "CF-002",
        "type": "hotspot_vs_intervention",
        "severity": "high",
        "confidence_in_conflict": "high",
        "who_should_review": "calibration owner",
        "minimum_extra_evidence_needed": "new gated station-only counterfactual with stable critical-city performance",
        "safe_action_now": "leave station correction as hypothesis only",
        "unsafe_action_to_avoid": "rolling out station correction from hotspot evidence alone",
    },
    "confidence_interpretation": {
        "id": "CF-003",
        "type": "label_overread",
        "severity": "medium",
        "confidence_in_conflict": "high",
        "who_should_review": "calibration reviewer",
        "minimum_extra_evidence_needed": "city confidence pass with stronger sample and monotonicity evidence",
        "safe_action_now": "read confidence keep as non-blocker only",
        "unsafe_action_to_avoid": "treating confidence keep as city readiness",
    },
    "robustness_usage": {
        "id": "CF-004",
        "type": "ranking_misuse",
        "severity": "high",
        "confidence_in_conflict": "high",
        "who_should_review": "decision owner",
        "minimum_extra_evidence_needed": "none; this is an interpretation fix",
        "safe_action_now": "use robustness only for review ordering",
        "unsafe_action_to_avoid": "promoting from robustness rank alone",
    },
    "signal_logic": {
        "id": "CF-005",
        "type": "closeout_vs_intraday_signal",
        "severity": "high",
        "confidence_in_conflict": "high",
        "who_should_review": "signal policy reviewer",
        "minimum_extra_evidence_needed": "closeout-first signal audit on more history",
        "safe_action_now": "prefer closeout evidence over intraday edge",
        "unsafe_action_to_avoid": "claiming best_signal superiority from intraday data",
    },
    "deployment_readiness": {
        "id": "CF-006",
        "type": "repo_prep_vs_live_validation",
        "severity": "medium",
        "confidence_in_conflict": "high",
        "who_should_review": "release owner / platform owner",
        "minimum_extra_evidence_needed": "real staging service running on VPS",
        "safe_action_now": "treat repo prep as preparation only",
        "unsafe_action_to_avoid": "describing staging as already deployed",
    },
}


def enhance_conflict_register(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        meta = CONFLICT_META[row["area"]]
        item = dict(row)
        item.update(meta)
        result.append(item)
    return result


def gate_refinement_rows() -> List[Dict]:
    return [
        {
            "rule_id": "GATE-001",
            "category": "hard_fail",
            "rule": "bias must improve vs baseline",
            "pass_condition": "abs(variant_bias) < abs(baseline_bias)",
            "blocked_by": "bias_not_improved",
            "soft_warning": "",
            "rationale": "do not accept cosmetic wins that keep the same directional miss",
        },
        {
            "rule_id": "GATE-002",
            "category": "hard_fail",
            "rule": "overforecast must go below baseline",
            "pass_condition": "variant_overforecast_share < baseline_overforecast_share",
            "blocked_by": "overforecast_not_reduced",
            "soft_warning": "",
            "rationale": "temperature calibration must reduce the known one-sided miss",
        },
        {
            "rule_id": "GATE-003",
            "category": "hard_fail",
            "rule": "no harmful underforecast flip",
            "pass_condition": "variant_underforecast_share <= baseline + 10pp and <= 15%",
            "blocked_by": "underforecast_flip",
            "soft_warning": "",
            "rationale": "cannot repair overforecast by creating a new systematic underforecast regime",
        },
        {
            "rule_id": "GATE-004",
            "category": "hard_fail",
            "rule": "contract hit-rate must not degrade materially",
            "pass_condition": "variant_hit_rate >= baseline_hit_rate - 2pp",
            "blocked_by": "contract_hit_guard_failed",
            "soft_warning": "",
            "rationale": "temperature calibration cannot be accepted if contract accuracy falls noticeably",
        },
        {
            "rule_id": "GATE-005",
            "category": "hard_fail",
            "rule": "critical cities must not regress",
            "pass_condition": "critical city MAE delta <= +0.10 and hit-rate delta >= -0.10 when enough rows exist",
            "blocked_by": "critical_station_regression",
            "soft_warning": "",
            "rationale": "do not hide serious local damage behind overall averages",
        },
        {
            "rule_id": "GATE-006",
            "category": "hard_fail",
            "rule": "high-confidence must not become worse than mid-confidence",
            "pass_condition": "75+ MAE <= 55-64 MAE + 0.05 and 75+ hit-rate >= 55-64 hit-rate - 0.05",
            "blocked_by": "high_confidence_deterioration",
            "soft_warning": "medium warning if bucket sample < 2",
            "rationale": "confidence cannot be allowed to overclaim quality",
        },
        {
            "rule_id": "GATE-007",
            "category": "hard_fail",
            "rule": "no late-day regime fragility",
            "pass_condition": "past_peak_or_locked MAE does not worsen by > 0.10 and hit-rate does not drop by > 5pp",
            "blocked_by": "late_day_fragility",
            "soft_warning": "warning if late-day is still the weakest regime even without regression",
            "rationale": "known late-day weakness must not be allowed to slip through",
        },
        {
            "rule_id": "GATE-008",
            "category": "hard_fail",
            "rule": "no floor-override fragility",
            "pass_condition": "floor override must not worsen >50% of triggered rows and avg delta abs error must stay <= 0.30",
            "blocked_by": "floor_override_fragility",
            "soft_warning": "warning if floor logic still clusters in past_peak_or_locked",
            "rationale": "forensics already identified floor override as the current dominant failure mechanism",
        },
        {
            "rule_id": "GATE-009",
            "category": "hard_fail",
            "rule": "no lucky-slice dependency",
            "pass_condition": ">=60% of folds non-worse by MAE OR >=2 of 3 regime families non-worse",
            "blocked_by": "single_slice_win",
            "soft_warning": "",
            "rationale": "prevents overfitting to one date or one regime",
        },
        {
            "rule_id": "GATE-010",
            "category": "soft_warning",
            "rule": "decision evidence remains fragile if proof cities are statistically weak",
            "pass_condition": "at least one city used in narrative evidence has medium-or-better statistical reliability",
            "blocked_by": "",
            "soft_warning": "weak_city_proof",
            "rationale": "prevents storytelling around tiny or fragile city slices",
        },
    ]


def anti_circumvention_rules() -> List[Dict]:
    return [
        {
            "rule": "no one-city proof",
            "prevents": "mistaking one lucky city for general improvement",
            "check_in_report": "proof_point_allowed stays false and weak_city_proof soft warning remains visible",
        },
        {
            "rule": "no tiny-sample promotion",
            "prevents": "promoting low-sample cities like EHAM/EPWA/LEMD from cosmetic results",
            "check_in_report": "city disposition = defer and statistical_reliability = low",
        },
        {
            "rule": "no best_signal reflex",
            "prevents": "assuming best_signal superiority from intraday fragments",
            "check_in_report": "closeout_vs_intraday_signal conflict and best_signal issues blocker remain visible",
        },
        {
            "rule": "no high-confidence = safe assumption",
            "prevents": "treating 75+ as a green light when monotonicity is broken",
            "check_in_report": "high_confidence_deterioration gate rule plus city confidence action",
        },
        {
            "rule": "no floor override = safe default assumption",
            "prevents": "rolling out a late-day floor mechanism that repeatedly worsens error",
            "check_in_report": "observed-floor case table and floor_override_fragility gate rule",
        },
        {
            "rule": "no station hotspot = general solution",
            "prevents": "using hotspot evidence as proof that station correction is validated",
            "check_in_report": "CF-002 conflict and station_correction gate failure remain explicit",
        },
        {
            "rule": "no raw-score-only promotion",
            "prevents": "promoting LLBG-like raw winners despite trust/confidence conflicts",
            "check_in_report": "raw_vs_robust_conflict and risk-of-misleading ranking",
        },
    ]


def replay_design_rows() -> List[Dict]:
    return [
        {
            "section": "design",
            "item": "comparison",
            "value": "baseline vs floor-policy-only candidate only",
            "note": "no broad tuning, no station correction, no threshold changes",
        },
        {
            "section": "design",
            "item": "protocol",
            "value": "strict temporal walk-forward",
            "note": "train dates strictly earlier than eval date; no leakage",
        },
        {
            "section": "design",
            "item": "focus",
            "value": "late-day / floor-override hotspot only",
            "note": "candidate touches only floor-policy behavior",
        },
        {
            "section": "pass_criteria",
            "item": "meaningful_improvement",
            "value": "bias improves and overforecast falls while hit-rate stays within guard",
            "note": "must also pass critical city, late-day and floor-fragility guards",
        },
        {
            "section": "pass_criteria",
            "item": "disqualifying_regression",
            "value": "hit-rate drop, critical city regression, late-day fragility, floor fragility, or underforecast flip",
            "note": "any one of these keeps baseline in place",
        },
        {
            "section": "fail_consequence",
            "item": "what_stays_blocked",
            "value": "runtime calibration changes, staging candidate promotion, threshold tuning, station correction, best-signal policy changes",
            "note": "baseline remains; only history accumulation and future analysis continue",
        },
        {
            "section": "unblock_evidence",
            "item": "required_later",
            "value": "new gated replay pass with stronger late-day/floor evidence and broader city support",
            "note": "needs more validated station-day history plus a clean pass on hardened gate",
        },
    ]


def blocked_if_floor_replay_fails() -> List[Dict]:
    return [
        {
            "blocked_item": "temperature calibration changes in runtime",
            "why": "candidate still not proven safer than baseline",
            "evidence_to_unblock": "new floor-policy-only replay that passes all hard gate checks",
        },
        {
            "blocked_item": "promotion to staging for calibration candidate",
            "why": "failed candidate cannot move past local validation",
            "evidence_to_unblock": "clean local pass plus explicit pass on late-day and floor-fragility guards",
        },
        {
            "blocked_item": "trading-threshold tuning",
            "why": "temperature layer remains unresolved and must not be hidden behind trading tweaks",
            "evidence_to_unblock": "stable temperature-layer pass on hardened gate first",
        },
        {
            "blocked_item": "station-specific correction rollout",
            "why": "hotspot evidence exists, but station correction is still ungated",
            "evidence_to_unblock": "separate station-only gated pass with no critical-city regression",
        },
        {
            "blocked_item": "best-signal-first policy",
            "why": "closeout evidence still favors last_signal",
            "evidence_to_unblock": "closeout-first signal audit on larger history showing best beats last",
        },
        {
            "blocked_item": "using any city as rollout proof point",
            "why": "no city is ready now and proof-point evidence is still fragile",
            "evidence_to_unblock": "city-level decision-grade refresh with medium-or-better statistical reliability on candidate-supporting cities",
        },
    ]


def overconfident_claims() -> List[Dict]:
    return [
        {
            "claim": "caution cities can already be used for shadow/staging progression",
            "risk": "high",
            "safer_wording": "older caution buckets are only triage; current decision-grade status is still gate required",
        },
        {
            "claim": "LLBG is close to being a rollout proof point because raw quality is strong",
            "risk": "high",
            "safer_wording": "LLBG has strong raw metrics but remains blocked by confidence overclaim and late-day conflict",
        },
        {
            "claim": "station-specific correction is justified on weak stations",
            "risk": "high",
            "safer_wording": "station hotspots are real, but station correction remains an unvalidated hypothesis until a gated pass succeeds",
        },
        {
            "claim": "confidence keep means the city is mostly fine",
            "risk": "medium",
            "safer_wording": "confidence keep only means confidence is not the primary blocker in current evidence",
        },
        {
            "claim": "late-day floor override may already be safe with minor tuning",
            "risk": "high",
            "safer_wording": "floor override is currently a dominant forensic hotspot and must be treated as unsafe by default",
        },
    ]


def underspecified_claims() -> List[Dict]:
    return [
        {
            "claim": "separate gate required",
            "missing": "what type of gate is required",
            "needed_fields": "gate family: confidence / late-day / floor / critical-city",
        },
        {
            "claim": "need more history",
            "missing": "numerical threshold for enough history",
            "needed_fields": "minimum closeout rows and minimum daily points",
        },
        {
            "claim": "unstable profile",
            "missing": "which regime/time drives instability",
            "needed_fields": "worst_hour, worst_peak_regime, daily/rolling spread",
        },
        {
            "claim": "hold on baseline",
            "missing": "primary blocking reason",
            "needed_fields": "bias / confidence / late-day / sample / hit-rate blocker",
        },
        {
            "claim": "confidence can be kept",
            "missing": "whether this means trustworthy or merely non-blocking",
            "needed_fields": "confidence recommendation semantics",
        },
    ]


def conflict_priority_sets(conflicts: Sequence[Dict]) -> Dict[str, List[Dict]]:
    priority = {row["id"]: row for row in conflicts}
    return {
        "resolve_first": [priority["CF-001"], priority["CF-002"], priority["CF-005"]],
        "leave_as_caveat": [priority["CF-003"], priority["CF-004"], priority["CF-006"]],
        "highest_overstating_risk": [priority["CF-001"], priority["CF-002"], priority["CF-004"]],
    }
