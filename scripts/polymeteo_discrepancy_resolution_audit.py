from __future__ import annotations

import csv
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct, write_csv


DECISION_GRADE_SUMMARY = Path("reports/analysis/polymeteo_city_decision_grade_summary.csv")
CONFLICT_REGISTER = Path("reports/analysis/polymeteo_inconsistency_register.csv")
FLOOR_CASES = Path("reports/analysis/polymeteo_temperature_shadow_forensics_cases.csv")

REPORT_PATH = Path("reports/analysis/polymeteo_discrepancy_resolution_audit.md")
CITY_DISPOSITION_CSV = Path("reports/analysis/polymeteo_city_disposition_table.csv")
CONFLICT_REGISTER_ENHANCED_CSV = Path("reports/analysis/polymeteo_conflict_register_enhanced.csv")
GATE_REFINEMENT_CSV = Path("reports/analysis/polymeteo_gate_refinement_table.csv")
OBSERVED_FLOOR_CASES_CSV = Path("reports/analysis/polymeteo_observed_floor_case_table.csv")
USEFULNESS_RANKING_CSV = Path("reports/analysis/polymeteo_usefulness_ranking_table.csv")


def read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def maybe_float(value: object) -> Optional[float]:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def maybe_int(value: object) -> Optional[int]:
    if value in (None, "", "None"):
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def maybe_bool(value: object) -> bool:
    return str(value).strip().lower() == "true"


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def decision_confidence(row: Dict) -> str:
    trust = row.get("trust_level")
    stats = row.get("statistical_reliability")
    if trust == "high" and stats == "high":
        return "strong"
    if trust in {"high", "medium"} and stats in {"high", "medium"}:
        return "moderate"
    return "weak"


def disposition_from_eligibility(row: Dict) -> str:
    mapping = {
        "ready now": "promote",
        "need more history": "defer",
        "hold": "hold",
        "separate gate required": "gate",
    }
    return mapping.get(str(row.get("promotion_eligibility")), "hold")


def primary_blocking_reason(row: Dict) -> str:
    if row.get("promotion_eligibility") == "need more history":
        return "low sample"
    confidence_action = row.get("confidence_action")
    if confidence_action == "cap":
        return "high-confidence miscalibration"
    if confidence_action in {"rebucket", "shrink"}:
        return "confidence / regime miscalibration"
    if row.get("signal_status") == "last_better":
        return "best_signal issues"
    regime_warning = row.get("regime_change_warning") or ""
    if regime_warning:
        return "late-day fragility"
    hit_rate = maybe_float(row.get("contract_hit_rate"))
    if hit_rate is not None and hit_rate < 0.60:
        return "unstable closeout behavior"
    bias = maybe_float(row.get("bias"))
    over = maybe_float(row.get("overforecast_share"))
    if bias is not None and abs(bias) >= 0.45:
        return "systematic bias"
    if over is not None and over >= 0.70:
        return "systematic overforecast"
    return str(row.get("promotion_reason") or "gating reason not yet explicit")


def usefulness_score(row: Dict) -> float:
    base = maybe_float(row.get("overall_robustness_score")) or 0.0
    if row.get("promotion_eligibility") == "separate gate required":
        base += 8.0
    if row.get("promotion_eligibility") == "need more history":
        base -= 15.0
    if row.get("statistical_reliability") == "low":
        base -= 10.0
    if maybe_bool(row.get("raw_vs_robust_conflict")):
        base -= 10.0
    if decision_confidence(row) == "weak":
        base -= 5.0
    return round(base, 2)


def risk_of_misleading_score(row: Dict) -> float:
    score = 0.0
    if maybe_bool(row.get("raw_vs_robust_conflict")):
        score += 30.0
    if row.get("statistical_reliability") == "low":
        score += 25.0
    if row.get("trust_level") == "low":
        score += 20.0
    quality_rank = maybe_int(row.get("quality_rank")) or 99
    if quality_rank <= 5:
        score += 20.0
    n = maybe_int(row.get("station_day_n")) or 0
    if n < 3:
        score += 15.0
    if row.get("confidence_action") in {"cap", "rebucket", "shrink"}:
        score += 15.0
    if row.get("signal_status") == "last_better":
        score += 10.0
    if row.get("promotion_eligibility") != "ready now":
        score += 5.0
    return score


def add_ranks(rows: Sequence[Dict], score_field: str, rank_field: str, reverse: bool = True) -> None:
    ordered = sorted(rows, key=lambda row: maybe_float(row.get(score_field)) or -999.0, reverse=reverse)
    for idx, row in enumerate(ordered, start=1):
        row[rank_field] = idx


def enhance_disposition_rows(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        item = dict(row)
        item["decision_confidence"] = decision_confidence(item)
        item["disposition"] = disposition_from_eligibility(item)
        item["blocking_reason"] = primary_blocking_reason(item)
        item["usefulness_score"] = usefulness_score(item)
        item["risk_of_misleading_score"] = risk_of_misleading_score(item)
        item["proof_point_allowed"] = False
        result.append(item)
    add_ranks(result, "usefulness_score", "usefulness_rank", reverse=True)
    add_ranks(result, "risk_of_misleading_score", "risk_of_misleading_rank", reverse=True)
    return sorted(result, key=lambda row: (maybe_int(row.get("usefulness_rank")) or 999, row.get("icao", "")))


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


def floor_case_table(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        if not maybe_bool(row.get("floor_override_triggered")):
            continue
        delta = maybe_float(row.get("delta_abs_error")) or 0.0
        suggestion = "isolate"
        if delta <= 0:
            suggestion = "modify"
        result.append(
            {
                "eval_date": row.get("eval_date"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "peak_regime": row.get("peak_regime"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "consensus_status": row.get("consensus_status"),
                "nowcast_status": row.get("nowcast_status"),
                "freshness_bucket": row.get("freshness_bucket"),
                "observed_floor": maybe_float(row.get("observed_floor")),
                "baseline_predictedmax": maybe_float(row.get("baseline_predictedmax")),
                "shadow_predictedmax": maybe_float(row.get("shadow_predictedmax")),
                "baseline_abs_error": maybe_float(row.get("baseline_abs_error")),
                "shadow_abs_error": maybe_float(row.get("shadow_abs_error")),
                "delta_abs_error": delta,
                "prediction_increased": maybe_bool(row.get("prediction_increased")),
                "rule_suggestion": suggestion,
            }
        )
    return sorted(result, key=lambda item: item["delta_abs_error"], reverse=True)


def floor_case_delta_rows(rows: Sequence[Dict]) -> List[Dict]:
    grouped: Dict[Tuple[str, str], List[Dict]] = {}
    for row in rows:
        key = (row["icao"], row["peak_regime"])
        grouped.setdefault(key, []).append(row)
    result = []
    for (icao, peak_regime), scoped_rows in sorted(grouped.items()):
        deltas = [maybe_float(row["delta_abs_error"]) or 0.0 for row in scoped_rows]
        result.append(
            {
                "icao": icao,
                "peak_regime": peak_regime,
                "n": len(scoped_rows),
                "avg_delta_abs_error": sum(deltas) / len(deltas),
                "max_delta_abs_error": max(deltas),
                "worse_cases": len([value for value in deltas if value > 0]),
                "helped_cases": len([value for value in deltas if value < 0]),
            }
        )
    return sorted(result, key=lambda item: item["avg_delta_abs_error"], reverse=True)


def top_late_day_fragility(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        warning = row.get("regime_change_warning") or ""
        if not warning and row.get("worst_peak_regime") != "past_peak_or_locked":
            continue
        systemic = "systemic" if warning or row.get("daily_stability_status") in {"fragile", "mixed"} else "local"
        if "high-confidence only in late-day regime" in warning:
            policy = "confidence gating first"
        elif "late-day / locked regime remains weakest" in warning:
            policy = "late-day gate first"
        else:
            policy = "regime guardrails"
        result.append(
            {
                "city": row.get("city"),
                "icao": row.get("icao"),
                "late_day_signal": warning or "worst regime is past_peak_or_locked",
                "systemic_or_local": systemic,
                "signal_status": row.get("signal_status"),
                "confidence_action": row.get("confidence_action"),
                "decision_confidence": row.get("decision_confidence"),
                "policy_response": policy,
                "stability_score": maybe_float(row.get("stability_score")) or 0.0,
            }
        )
    return sorted(result, key=lambda item: item["stability_score"])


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


def build_report(
    city_rows: Sequence[Dict],
    conflict_rows: Sequence[Dict],
    gate_rows: Sequence[Dict],
    floor_rows: Sequence[Dict],
) -> str:
    use_order = sorted(city_rows, key=lambda row: maybe_int(row.get("usefulness_rank")) or 999)
    misleading_order = sorted(city_rows, key=lambda row: maybe_int(row.get("risk_of_misleading_rank")) or 999)
    no_proof = [row for row in city_rows if not maybe_bool(row.get("proof_point_allowed"))]
    late_day_rows = top_late_day_fragility(city_rows)
    floor_delta_rows = floor_case_delta_rows(floor_rows)
    claims = overconfident_claims()
    underspecified = underspecified_claims()
    priorities = conflict_priority_sets(conflict_rows)
    anti_rules = anti_circumvention_rules()
    replay_rows = replay_design_rows()
    blocked_rows = blocked_if_floor_replay_fails()

    known = [
        "baseline remains the only safe runtime state right now",
        "current calibration candidate failed the formal walk-forward gate",
        "negative bias, overforecast, high-confidence miscalibration and late-day fragility are real, repeated problems",
        "best_signal is weaker than last_signal on station-day closeout evidence",
    ]
    unknown = [
        "whether a conditional floor-policy-only variant can improve late-day behavior without flipping into underforecast",
        "which cities can eventually become real rollout proof points once more validated history exists",
        "whether any confidence intervention can improve honesty without harming hit-rate",
    ]
    must_not = [
        "must not promote any failed candidate into runtime or staging",
        "must not treat repo-prepared staging/prod plans as if live VPS staging already exists",
        "must not treat strong raw city metrics as proof when trust/statistical reliability remain weak",
    ]
    should_next = [
        "run one narrow floor-policy-only walk-forward pass under the hardened gate",
        "keep comparison set fixed and small",
        "if gate fails again, keep baseline and accumulate validated history",
    ]

    lines = [
        "# Polymeteo Deep Discrepancy-Resolution Audit",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Conflict map",
        "",
        render_table(
            ["ID", "Type", "Severity", "Conflicting conclusions", "Likely correct side", "Why dangerous", "Minimum extra evidence"],
            [
                [
                    row["id"],
                    row["type"],
                    row["severity"],
                    row["inconsistency"],
                    row["correct_interpretation"],
                    row["unsafe_action_to_avoid"],
                    row["minimum_extra_evidence_needed"],
                ]
                for row in conflict_rows
            ],
        ),
        "",
        "## Overconfident claims",
        "",
        render_table(
            ["Claim", "Risk", "Safer wording"],
            [[row["claim"], row["risk"], row["safer_wording"]] for row in claims],
        ),
        "",
        "## Under-specified claims",
        "",
        render_table(
            ["Claim", "What is missing", "Needed fields / metrics"],
            [[row["claim"], row["missing"], row["needed_fields"]] for row in underspecified],
        ),
        "",
        "## Trust / readiness framework",
        "",
        "- `trust_level`: combines sample adequacy, statistical reliability, stability, confidence honesty and raw-vs-robust conflict.",
        "- `promotion_eligibility`: source-of-truth release bucket from the city decision-grade layer.",
        "- `decision_confidence`: `strong / moderate / weak` based on how much of the city profile is actually decision-safe rather than merely pretty.",
        "- `ready now` still requires enough sample, stable behavior, honest confidence and no special gate trigger.",
        "",
        "## Usefulness ranking",
        "",
        render_table(
            ["Rank", "City", "ICAO", "Usefulness", "Decision confidence", "Disposition", "Why useful"],
            [
                [
                    row["usefulness_rank"],
                    row["city"],
                    row["icao"],
                    metric_or_blank(maybe_float(row.get("usefulness_score"))),
                    row["decision_confidence"],
                    row["disposition"],
                    row["blocking_reason"] if row["disposition"] == "gate" else row["promotion_eligibility"],
                ]
                for row in use_order
            ],
        ),
        "",
        "## Risk-of-misleading ranking",
        "",
        render_table(
            ["Rank", "City", "ICAO", "Risk", "Why misleading"],
            [
                [
                    row["risk_of_misleading_rank"],
                    row["city"],
                    row["icao"],
                    metric_or_blank(maybe_float(row.get("risk_of_misleading_score"))),
                    row["blocking_reason"] if maybe_bool(row.get("raw_vs_robust_conflict")) else row["sample_note"],
                ]
                for row in misleading_order
            ],
        ),
        "",
        "## Cities that must not be used as proof points",
        "",
        render_table(
            ["City", "ICAO", "Why not"],
            [[row["city"], row["icao"], row["blocking_reason"]] for row in no_proof],
        ),
        "",
        "## City disposition table",
        "",
        render_table(
            ["City", "ICAO", "Disposition", "Trust", "Decision confidence", "Stat reliability", "Blocking reason"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["disposition"],
                    row["trust_level"],
                    row["decision_confidence"],
                    row["statistical_reliability"],
                    row["blocking_reason"],
                ]
                for row in city_rows
            ],
        ),
        "",
        "## Observed-floor override deep dive",
        "",
        f"- Triggered cases: **{len(floor_rows)}**",
        f"- Cases where floor override worsened error: **{len([row for row in floor_rows if maybe_float(row['delta_abs_error']) and maybe_float(row['delta_abs_error']) > 0])}**",
        f"- Cases where it helped: **{len([row for row in floor_rows if maybe_float(row['delta_abs_error']) and maybe_float(row['delta_abs_error']) < 0])}**",
        "- Current safe interpretation: floor override is not safe as a default; it should be isolated and tested as a conditional rule only.",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Floor", "Base pred", "Shadow pred", "Δ|err|", "Rule suggestion"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    metric_or_blank(maybe_float(row["observed_floor"])),
                    metric_or_blank(maybe_float(row["baseline_predictedmax"])),
                    metric_or_blank(maybe_float(row["shadow_predictedmax"])),
                    metric_or_blank(maybe_float(row["delta_abs_error"])),
                    row["rule_suggestion"],
                ]
                for row in floor_rows[:12]
            ],
        ),
        "",
        "## Late-day / locked fragility deep dive",
        "",
        render_table(
            ["City", "ICAO", "Late-day signal", "Systemic/local", "Confidence action", "Signal status", "Policy response"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["late_day_signal"],
                    row["systemic_or_local"],
                    row["confidence_action"],
                    row["signal_status"],
                    row["policy_response"],
                ]
                for row in late_day_rows
            ],
        ),
        "",
        "- The problem is **systemic first, local second**: many cities show late-day / locked weakness, but severity and response differ by city.",
        "- Best-vs-last and confidence problems are often tied into the same late-day surface rather than being independent issues.",
        "",
        "## Gate hardening",
        "",
        render_table(
            ["Rule ID", "Category", "Rule", "Pass condition", "Blocked by", "Soft warning"],
            [
                [
                    row["rule_id"],
                    row["category"],
                    row["rule"],
                    row["pass_condition"],
                    row["blocked_by"],
                    row["soft_warning"],
                ]
                for row in gate_rows
            ],
        ),
        "",
        "### Pass / fail rulebook",
        "",
        "- Candidate can move forward only if every hard-fail rule remains green.",
        "- Any single `blocked_by` condition means immediate fallback to baseline.",
        "- Soft warnings do not automatically fail the candidate, but they prevent confident promotion language and keep decision confidence conservative.",
        "",
        "### Blocked-by list",
        "",
        render_table(
            ["Rule ID", "Blocked by", "What it means operationally"],
            [
                [
                    row["rule_id"],
                    row["blocked_by"] or "n/a",
                    "candidate stays local / baseline only" if row["category"] == "hard_fail" else "candidate may still be blocked by narrative caution",
                ]
                for row in gate_rows
            ],
        ),
        "",
        "### Soft-warning list",
        "",
        render_table(
            ["Rule ID", "Soft warning", "Meaning"],
            [
                [
                    row["rule_id"],
                    row["soft_warning"] or "",
                    row["rationale"],
                ]
                for row in gate_rows
                if row["soft_warning"]
            ],
        ),
        "",
        "### Decision tree",
        "",
        "1. Candidate fails any hard rule -> **baseline stays**.",
        "2. Candidate passes hard rules but soft warnings remain -> **no promotion language; candidate may move only to tightly monitored staging**.",
        "3. Candidate passes hard rules and soft warnings are acceptable -> **staging smoke becomes allowed**.",
        "4. Staging smoke fails -> **rollback / baseline**.",
        "5. Staging smoke passes -> **prod-prep only, not auto-promote**.",
        "",
        "### Anti-circumvention rules",
        "",
        render_table(
            ["Rule", "Prevents", "How to verify"],
            [[row["rule"], row["prevents"], row["check_in_report"]] for row in anti_rules],
        ),
        "",
        "## Floor-policy-only replay design",
        "",
        render_table(
            ["Section", "Item", "Value", "Note"],
            [[row["section"], row["item"], row["value"], row["note"]] for row in replay_rows],
        ),
        "",
        "### If floor-policy-only replay also fails",
        "",
        render_table(
            ["What stays blocked", "Why", "Evidence required to unblock later"],
            [[row["blocked_item"], row["why"], row["evidence_to_unblock"]] for row in blocked_rows],
        ),
        "",
        "- If this replay fails, operational answer remains **HOLD**.",
        "- Baseline stays as the only safe runtime state.",
        "- The next acceptable move is more validated history plus another narrow replay, not a broader retune.",
        "",
        "## Discrepancy resolution priorities",
        "",
        "### Resolve first",
        "",
        render_table(
            ["ID", "Conflict", "Safe action now"],
            [[row["id"], row["inconsistency"], row["safe_action_now"]] for row in priorities["resolve_first"]],
        ),
        "",
        "### Leave as caveat for now",
        "",
        render_table(
            ["ID", "Conflict", "Why caveat is enough for now"],
            [[row["id"], row["inconsistency"], row["minimum_extra_evidence_needed"]] for row in priorities["leave_as_caveat"]],
        ),
        "",
        "### Highest overstating risk",
        "",
        render_table(
            ["ID", "Conflict", "Unsafe action to avoid"],
            [[row["id"], row["inconsistency"], row["unsafe_action_to_avoid"]] for row in priorities["highest_overstating_risk"]],
        ),
        "",
        "## Decision summary",
        "",
        "**What we know**",
        "",
        *[f"- {item}" for item in known],
        "",
        "**What we do not know**",
        "",
        *[f"- {item}" for item in unknown],
        "",
        "**What we must not do**",
        "",
        *[f"- {item}" for item in must_not],
        "",
        "**What we should do next**",
        "",
        *[f"- {item}" for item in should_next],
    ]

    flattened: List[str] = []
    for item in lines:
        if isinstance(item, list):
            flattened.extend(item)
        else:
            flattened.append(item)
    return "\n".join(flattened) + "\n"


def main() -> int:
    city_rows = enhance_disposition_rows(read_csv(REPO_ROOT / DECISION_GRADE_SUMMARY))
    conflict_rows = enhance_conflict_register(read_csv(REPO_ROOT / CONFLICT_REGISTER))
    gate_rows = gate_refinement_rows()
    floor_rows = floor_case_table(read_csv(REPO_ROOT / FLOOR_CASES))
    usefulness_rows = [
        {
            "city": row["city"],
            "icao": row["icao"],
            "usefulness_rank": row["usefulness_rank"],
            "usefulness_score": row["usefulness_score"],
            "robustness_rank": row["overall_robustness_rank"],
            "risk_of_misleading_rank": row["risk_of_misleading_rank"],
            "proof_point_allowed": row["proof_point_allowed"],
            "decision_confidence": row["decision_confidence"],
            "disposition": row["disposition"],
            "blocking_reason": row["blocking_reason"],
        }
        for row in city_rows
    ]

    write_csv(REPO_ROOT / CITY_DISPOSITION_CSV, city_rows)
    write_csv(REPO_ROOT / CONFLICT_REGISTER_ENHANCED_CSV, conflict_rows)
    write_csv(REPO_ROOT / GATE_REFINEMENT_CSV, gate_rows)
    write_csv(REPO_ROOT / OBSERVED_FLOOR_CASES_CSV, floor_rows)
    write_csv(REPO_ROOT / USEFULNESS_RANKING_CSV, usefulness_rows)

    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(city_rows, conflict_rows, gate_rows, floor_rows), encoding="utf-8")

    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CITY_DISPOSITION_CSV}")
    print(f"Wrote {CONFLICT_REGISTER_ENHANCED_CSV}")
    print(f"Wrote {GATE_REFINEMENT_CSV}")
    print(f"Wrote {OBSERVED_FLOOR_CASES_CSV}")
    print(f"Wrote {USEFULNESS_RANKING_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
