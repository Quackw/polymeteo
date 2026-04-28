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
CITY_SEGMENTS = Path("reports/analysis/polymeteo_city_quality_segments.csv")
TARGETED_INTERVENTIONS = Path("reports/analysis/polymeteo_temperature_targeted_interventions.csv")
FLOOR_FORENSICS_CASES = Path("reports/analysis/polymeteo_temperature_shadow_forensics_cases.csv")

REPORT_PATH = Path("reports/analysis/polymeteo_hardened_floor_policy_resolution.md")
UNBLOCK_CRITERIA_CSV = Path("reports/analysis/polymeteo_floor_unblock_criteria_table.csv")
FAILURE_TAXONOMY_CSV = Path("reports/analysis/polymeteo_floor_failure_taxonomy_table.csv")
FAILURE_STATE_TABLE_CSV = Path("reports/analysis/polymeteo_floor_failure_state_table.csv")
HOTSPOT_CASE_TABLE_CSV = Path("reports/analysis/polymeteo_floor_hotspot_case_table.csv")
HOTSPOT_DELTA_TABLE_CSV = Path("reports/analysis/polymeteo_floor_hotspot_delta_table.csv")
SIGNAL_POLICY_PROOF_CSV = Path("reports/analysis/polymeteo_signal_policy_proof_table.csv")
STATION_CORRECTION_ELIGIBILITY_CSV = Path("reports/analysis/polymeteo_station_correction_eligibility_table.csv")
DECISION_STATE_TABLE_CSV = Path("reports/analysis/polymeteo_floor_decision_state_table.csv")

CRITICAL_GATE_CITIES = {"EFHK", "LLBG", "LTFM", "UUWW", "RJTT", "ZSPD", "EGLC", "LTAC"}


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


def load_city_rows() -> List[Dict]:
    return read_csv(REPO_ROOT / DECISION_GRADE_SUMMARY)


def signal_segment_pairs() -> Dict[str, Dict[str, Dict]]:
    rows = read_csv(REPO_ROOT / CITY_SEGMENTS)
    result: Dict[str, Dict[str, Dict]] = {}
    for row in rows:
        if row.get("scope") != "station_day" or row.get("segment") != "signal_policy":
            continue
        icao = row.get("icao") or ""
        segment_value = row.get("segment_value") or ""
        result.setdefault(icao, {})[segment_value] = row
    return result


def targeted_variant_rows() -> Dict[str, Dict]:
    rows = read_csv(REPO_ROOT / TARGETED_INTERVENTIONS)
    return {row.get("variant") or "": row for row in rows if row.get("table") == "acceptance_gate"}


def floor_hotspot_cases() -> List[Dict]:
    raw_rows = read_csv(REPO_ROOT / FLOOR_FORENSICS_CASES)
    result = []
    for row in raw_rows:
        if not maybe_bool(row.get("floor_override_triggered")):
            continue
        base_abs = maybe_float(row.get("baseline_abs_error")) or 0.0
        shadow_abs = maybe_float(row.get("shadow_abs_error")) or 0.0
        delta = maybe_float(row.get("delta_abs_error")) or 0.0
        if delta > 0:
            recommendation = "isolate"
        elif delta < 0:
            recommendation = "modify"
        else:
            recommendation = "watch"
        result.append(
            {
                "eval_date": row.get("eval_date"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "peak_regime": row.get("peak_regime") or "unknown",
                "freshness_bucket": row.get("freshness_bucket") or "unknown",
                "consensus_status": row.get("consensus_status") or "unknown",
                "nowcast_status": row.get("nowcast_status") or "unknown",
                "boundary_risk_status": row.get("boundary_risk_status") or "unknown",
                "observed_floor": maybe_float(row.get("observed_floor")),
                "realmax": maybe_float(row.get("realmax")),
                "baseline_predictedmax": maybe_float(row.get("baseline_predictedmax")),
                "shadow_predictedmax": maybe_float(row.get("shadow_predictedmax")),
                "baseline_abs_error": base_abs,
                "shadow_abs_error": shadow_abs,
                "delta_abs_error": delta,
                "prediction_increased": maybe_bool(row.get("prediction_increased")),
                "signal_base": row.get("selected_signal_base") or "unknown",
                "signal_shadow": row.get("selected_signal_shadow") or "unknown",
                "recommendation": recommendation,
                "trigger_signature": f"{row.get('peak_regime') or 'unknown'} / {row.get('freshness_bucket') or 'unknown'} / {row.get('nowcast_status') or 'unknown'}",
            }
        )
    return sorted(result, key=lambda item: item["delta_abs_error"], reverse=True)


def floor_delta_table(rows: Sequence[Dict]) -> List[Dict]:
    grouped: Dict[Tuple[str, str], List[Dict]] = {}
    for row in rows:
        key = (row["icao"], row["peak_regime"])
        grouped.setdefault(key, []).append(row)

    result = []
    for (icao, regime), scoped_rows in sorted(grouped.items()):
        deltas = [maybe_float(row["delta_abs_error"]) or 0.0 for row in scoped_rows]
        increased = sum(1 for row in scoped_rows if maybe_bool(row["prediction_increased"]))
        result.append(
            {
                "icao": icao,
                "peak_regime": regime,
                "cases": len(scoped_rows),
                "avg_delta_abs_error": round(sum(deltas) / len(deltas), 3),
                "max_delta_abs_error": round(max(deltas), 3),
                "worse_cases": sum(1 for value in deltas if value > 0),
                "helped_cases": sum(1 for value in deltas if value < 0),
                "prediction_increase_share": round(increased / len(scoped_rows), 3),
                "cluster_recommendation": "isolate" if all(value > 0 for value in deltas) else "watch",
            }
        )
    return sorted(result, key=lambda item: (item["avg_delta_abs_error"], item["cases"]), reverse=True)


def late_day_fragility_rows(city_rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in city_rows:
        icao = row.get("icao") or ""
        warning = row.get("regime_change_warning") or ""
        worst_regime = row.get("worst_peak_regime") or ""
        if warning or worst_regime == "past_peak_or_locked":
            if "high-confidence only in late-day regime" in warning:
                cluster = "confidence-linked late-day"
                response = "separate gate: confidence-first"
            elif "late-day / locked regime remains weakest" in warning:
                cluster = "late-day locked weakness"
                response = "separate gate: late-day first"
            elif "quality drift suggests regime sensitivity" in warning:
                cluster = "regime drift"
                response = "separate gate: regime guardrails"
            else:
                cluster = "local late-day hotspot"
                response = "watch"
            if icao in CRITICAL_GATE_CITIES:
                rollout_safety = "blocked_for_rollout"
            else:
                rollout_safety = "defer"
            result.append(
                {
                    "city": row.get("city"),
                    "icao": icao,
                    "cluster": cluster,
                    "late_day_signal": warning or "worst regime is past_peak_or_locked",
                    "confidence_action": row.get("confidence_action") or "keep",
                    "signal_status": row.get("signal_status") or "insufficient_data",
                    "worst_hour": row.get("worst_hour") or "unknown",
                    "worst_hours_to_peak_bucket": row.get("worst_hours_to_peak_bucket") or "unknown",
                    "stability_status": row.get("stability_status") or "unknown",
                    "rollout_safety": rollout_safety,
                    "policy_response": response,
                }
            )
    order = {
        "confidence-linked late-day": 0,
        "late-day locked weakness": 1,
        "regime drift": 2,
        "local late-day hotspot": 3,
    }
    return sorted(result, key=lambda row: (order.get(row["cluster"], 9), row["icao"]))


def overall_signal_evidence(segment_pairs: Dict[str, Dict[str, Dict]]) -> Dict:
    total_n = 0
    best_hits = 0.0
    last_hits = 0.0
    best_edge_weighted = 0.0
    last_edge_weighted = 0.0
    city_wins = Counter()
    comparable_cities = 0
    for signals in segment_pairs.values():
        best = signals.get("best_signal")
        last = signals.get("last_signal")
        if not best or not last:
            continue
        n_best = maybe_int(best.get("n")) or 0
        n_last = maybe_int(last.get("n")) or 0
        if n_best == 0 or n_last == 0 or n_best != n_last:
            continue
        comparable_cities += 1
        total_n += n_best
        best_hit = maybe_float(best.get("signal_hit_rate")) or 0.0
        last_hit = maybe_float(last.get("signal_hit_rate")) or 0.0
        best_edge = maybe_float(best.get("signal_edge_avg")) or 0.0
        last_edge = maybe_float(last.get("signal_edge_avg")) or 0.0
        best_hits += n_best * best_hit
        last_hits += n_last * last_hit
        best_edge_weighted += n_best * best_edge
        last_edge_weighted += n_last * last_edge
        if best_hit > last_hit:
            city_wins["best"] += 1
        elif last_hit > best_hit:
            city_wins["last"] += 1
        else:
            city_wins["tie"] += 1

    if total_n == 0:
        return {
            "comparable_cities": 0,
            "n": 0,
            "best_hit_rate": None,
            "last_hit_rate": None,
            "best_edge_avg": None,
            "last_edge_avg": None,
            "winner": "insufficient_data",
            "city_wins": city_wins,
        }

    best_hit_rate = best_hits / total_n
    last_hit_rate = last_hits / total_n
    best_edge_avg = best_edge_weighted / total_n
    last_edge_avg = last_edge_weighted / total_n
    if best_hit_rate > last_hit_rate + 0.05:
        winner = "best"
    elif last_hit_rate > best_hit_rate + 0.05:
        winner = "last"
    else:
        winner = "tie"
    return {
        "comparable_cities": comparable_cities,
        "n": total_n,
        "best_hit_rate": best_hit_rate,
        "last_hit_rate": last_hit_rate,
        "best_edge_avg": best_edge_avg,
        "last_edge_avg": last_edge_avg,
        "winner": winner,
        "city_wins": city_wins,
    }


def signal_policy_rows(city_rows: Sequence[Dict], segment_pairs: Dict[str, Dict[str, Dict]]) -> List[Dict]:
    overall = overall_signal_evidence(segment_pairs)
    rows = [
        {
            "scope": "overall_closeout",
            "city": "ALL",
            "icao": "ALL",
            "comparable_n": overall["n"],
            "best_hit_rate": overall["best_hit_rate"],
            "last_hit_rate": overall["last_hit_rate"],
            "hit_rate_delta_best_minus_last": (
                None
                if overall["best_hit_rate"] is None or overall["last_hit_rate"] is None
                else overall["best_hit_rate"] - overall["last_hit_rate"]
            ),
            "best_edge_avg": overall["best_edge_avg"],
            "last_edge_avg": overall["last_edge_avg"],
            "proof_status": "blocked_best_not_proven" if overall["winner"] != "best" else "watch",
            "reconsider_only_if": "best wins on closeout hit-rate by >=5pp and does not lose in medium-sample gate cities",
            "current_read": "closeout-first evidence still favors last_signal",
        }
    ]

    for row in city_rows:
        icao = row.get("icao") or ""
        best_hit = maybe_float(row.get("best_signal_hit_rate"))
        last_hit = maybe_float(row.get("last_signal_hit_rate"))
        signal_n = maybe_int(row.get("signal_n")) or 0
        delta = None if best_hit is None or last_hit is None else best_hit - last_hit
        if signal_n < 3:
            proof_status = "insufficient_closeout_signal_data"
        elif delta is not None and delta >= 0.05:
            proof_status = "watch_best_candidate"
        elif delta is not None and delta <= -0.05:
            proof_status = "blocked_last_better"
        else:
            proof_status = "tie_or_weak_difference"
        rows.append(
            {
                "scope": "city_closeout",
                "city": row.get("city"),
                "icao": icao,
                "comparable_n": signal_n,
                "best_hit_rate": best_hit,
                "last_hit_rate": last_hit,
                "hit_rate_delta_best_minus_last": delta,
                "best_edge_avg": maybe_float(row.get("best_signal_edge_avg")),
                "last_edge_avg": maybe_float(row.get("last_signal_edge_avg")),
                "proof_status": proof_status,
                "reconsider_only_if": "need city-aware closeout win with n>=5 and no global contradiction",
                "current_read": row.get("signal_status") or "insufficient_data",
            }
        )
    return rows


def station_correction_rows(city_rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in city_rows:
        icao = row.get("icao") or ""
        n = maybe_int(row.get("station_day_n")) or 0
        bias = maybe_float(row.get("bias")) or 0.0
        overforecast = maybe_float(row.get("overforecast_share")) or 0.0
        hit_rate = maybe_float(row.get("contract_hit_rate")) or 0.0
        signal_status = row.get("signal_status") or "insufficient_data"
        confidence_action = row.get("confidence_action") or "keep"

        persistent_residual = n >= 5 and abs(bias) >= 0.35 and (overforecast >= 0.60 or hit_rate <= 0.50)
        not_primary_confidence_problem = confidence_action not in {"cap", "rebucket", "shrink"}
        qualifies = persistent_residual and not_primary_confidence_problem

        if qualifies:
            status = "eligible_for_inspection_only"
            current_evidence = "diagnostic hotspot exists, but rollout still blocked until station-only gate passes"
        elif n < 5:
            status = "insufficient_sample"
            current_evidence = "not enough closeout rows for station-only correction evidence"
        elif confidence_action in {"cap", "rebucket", "shrink"}:
            status = "wrong_primary_mechanism"
            current_evidence = "city is dominated by confidence/regime issues, not a clean residual-bias story"
        else:
            status = "no_material_station_residual"
            current_evidence = "station residual is not persistent/material enough yet"

        result.append(
            {
                "city": row.get("city"),
                "icao": icao,
                "station_day_n": n,
                "bias": bias,
                "overforecast_share": overforecast,
                "contract_hit_rate": hit_rate,
                "confidence_action": confidence_action,
                "signal_status": signal_status,
                "inspection_eligible": qualifies,
                "status": status,
                "success_definition": "bias improves by >=0.15 on that station with no hit-rate loss >5pp and no critical-city regression elsewhere",
                "current_evidence_gap": current_evidence,
            }
        )
    return sorted(result, key=lambda item: (not bool(item["inspection_eligible"]), -(item["station_day_n"]), item["icao"]))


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


def floor_positive_case_count(floor_rows: Sequence[Dict]) -> int:
    return sum(1 for row in floor_rows if (maybe_float(row.get("delta_abs_error")) or 0.0) < 0)


def build_report(
    city_rows: Sequence[Dict],
    floor_rows: Sequence[Dict],
    floor_delta_rows: Sequence[Dict],
    signal_rows: Sequence[Dict],
    station_rows: Sequence[Dict],
    unblock_rows: Sequence[Dict],
    failure_rows: Sequence[Dict],
    failure_state_rows_data: Sequence[Dict],
    gate_rows_data: Sequence[Dict],
    anti_rows: Sequence[Dict],
    decision_rows: Sequence[Dict],
    risk_rows: Sequence[Dict],
    late_rows: Sequence[Dict],
) -> str:
    overall_signal = next(row for row in signal_rows if row["scope"] == "overall_closeout")
    triggered_count = len(floor_rows)
    harmful_count = sum(1 for row in floor_rows if (maybe_float(row["delta_abs_error"]) or 0.0) > 0)
    positive_count = floor_positive_case_count(floor_rows)
    cluster_counts = Counter(row["cluster"] for row in late_rows)
    gate_cities = [row for row in city_rows if row.get("promotion_eligibility") == "separate gate required"]
    defer_cities = [row for row in city_rows if row.get("promotion_eligibility") == "need more history"]

    lines = [
        "# Polymeteo Hardened Floor-Policy Resolution",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Unblock conditions",
        "",
        render_table(
            ["ID", "Path", "Criterion", "Mandatory", "Applies to", "Current status", "Missing evidence"],
            [
                [
                    row["criterion_id"],
                    row["path"],
                    row["criterion"],
                    row["mandatory_status"],
                    row["applies_to"],
                    row["current_status"],
                    row["missing_evidence"],
                ]
                for row in unblock_rows
            ],
        ),
        "",
        "- Today only the **narrow floor-policy-only replay** is eligible to move; everything else is still downstream of missing evidence.",
        "- Signal-policy and station-correction work remain path-specific and cannot be piggybacked onto floor-policy evidence.",
        "",
        "## Failure policy",
        "",
        "### Failure-state policy",
        "",
        "- If the next narrow replay fails, **baseline stays**.",
        "- No runtime change.",
        "- No threshold change.",
        "- No staging promotion.",
        "- No station-correction promotion.",
        "- No best-signal policy upgrade.",
        "- No observed-floor defaulting.",
        "- No confidence-based rollout authorization.",
        "",
        render_table(
            ["What stays blocked", "Baseline stays", "Cannot change now", "Evidence to retry", "Inspect-only status"],
            [
                [
                    row["blocked_item"],
                    "yes" if maybe_bool(row["baseline_stays"]) else "no",
                    row["cannot_change_now"],
                    row["evidence_to_retry"],
                    row["inspect_only_status"],
                ]
                for row in failure_state_rows_data
            ],
        ),
        "",
        "### Fail taxonomy",
        "",
        render_table(
            ["ID", "Fail type", "What it means", "Blocked state", "Next analysis"],
            [
                [
                    row["fail_id"],
                    row["fail_type"],
                    row["what_it_means"],
                    row["blocked_state"],
                    row["next_analysis"],
                ]
                for row in failure_rows
            ],
        ),
        "",
        "## Observed-floor hotspot",
        "",
        f"- Triggered cases in current forensic set: **{triggered_count}**",
        f"- Harmful triggered cases: **{harmful_count} / {triggered_count}**",
        f"- Helpful triggered cases: **{positive_count}**",
        "- Current recommendation: **isolate**, not keep and not default.",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Freshness", "Nowcast", "Floor", "Base pred", "Shadow pred", "Δ|err|", "Recommendation"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    row["freshness_bucket"],
                    row["nowcast_status"],
                    metric_or_blank(maybe_float(row["observed_floor"])),
                    metric_or_blank(maybe_float(row["baseline_predictedmax"])),
                    metric_or_blank(maybe_float(row["shadow_predictedmax"])),
                    metric_or_blank(maybe_float(row["delta_abs_error"])),
                    row["recommendation"],
                ]
                for row in floor_rows
            ],
        ),
        "",
        "### Delta table",
        "",
        render_table(
            ["ICAO", "Peak regime", "Cases", "Avg Δ|err|", "Max Δ|err|", "Worse", "Helped", "Recommendation"],
            [
                [
                    row["icao"],
                    row["peak_regime"],
                    row["cases"],
                    metric_or_blank(maybe_float(row["avg_delta_abs_error"])),
                    metric_or_blank(maybe_float(row["max_delta_abs_error"])),
                    row["worse_cases"],
                    row["helped_cases"],
                    row["cluster_recommendation"],
                ]
                for row in floor_delta_rows
            ],
        ),
        "",
        "- Trigger conditions are currently tightly clustered: `past_peak_or_locked`, prediction increase, and mostly `boundary risk = high`.",
        "- There is still **no convincing positive case** for keeping observed-floor override as default behavior.",
        "",
        "## Late-day fragility",
        "",
        render_table(
            ["City", "ICAO", "Cluster", "Late-day signal", "Confidence", "Signal status", "Policy response"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["cluster"],
                    row["late_day_signal"],
                    row["confidence_action"],
                    row["signal_status"],
                    row["policy_response"],
                ]
                for row in late_rows
            ],
        ),
        "",
        f"- Cluster counts: `{dict(cluster_counts)}`",
        "- The pattern is still **systemic first, local second**: multiple cities degrade late or in locked state, but they do it through different mechanisms.",
        "- Cities with confidence-linked late-day fragility should remain behind a **separate gate** until confidence honesty improves.",
        "",
        "## Dangerous decisions",
        "",
        render_table(
            ["Rank", "Dangerous mistake", "Why dangerous", "Why tempting", "How to detect drift"],
            [
                [row["rank"], row["decision"], row["harm"], row["why_tempting"], row["drift_signal"]]
                for row in risk_rows
            ],
        ),
        "",
        "## Signal policy proof",
        "",
        f"- Overall closeout evidence: `best = {pct(maybe_float(overall_signal['best_hit_rate']))}` vs `last = {pct(maybe_float(overall_signal['last_hit_rate']))}` over `{overall_signal['comparable_n']}` comparable rows.",
        "- Current rule: **best_signal is not an automatic upgrade**.",
        "",
        render_table(
            ["Scope", "City", "ICAO", "Comparable n", "Best hit-rate", "Last hit-rate", "Δ best-last", "Proof status"],
            [
                [
                    row["scope"],
                    row["city"],
                    row["icao"],
                    row["comparable_n"],
                    pct(maybe_float(row["best_hit_rate"])),
                    pct(maybe_float(row["last_hit_rate"])),
                    pct(maybe_float(row["hit_rate_delta_best_minus_last"])),
                    row["proof_status"],
                ]
                for row in signal_rows
            ],
        ),
        "",
        "### Reconsideration rule",
        "",
        "- `best_signal` can be reconsidered only after a closeout-first pass where:",
        "  1. overall closeout hit-rate for best beats last by at least `5pp`;",
        "  2. no medium-sample gate city shows `best` underperforming `last` by more than `10pp`;",
        "  3. the evidence is city-aware, not just one global average;",
        "  4. the change is still non-worse under the hardened gate.",
        "",
        "### Explicit prohibition rule",
        "",
        "- `high confidence != rollout authorization`",
        "- `best_signal != rollout authorization`",
        "- `raw score != rollout authorization`",
        "- Safe alternative pathway: `baseline -> narrow replay -> hardened gate -> only then staging consideration`.",
        "",
        "## Station correction discipline",
        "",
        render_table(
            ["City", "ICAO", "n", "Bias", "Overforecast", "Hit-rate", "Inspect?", "Status", "Gap"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    metric_or_blank(maybe_float(row["bias"])),
                    pct(maybe_float(row["overforecast_share"])),
                    pct(maybe_float(row["contract_hit_rate"])),
                    "yes" if maybe_bool(row["inspection_eligible"]) else "no",
                    row["status"],
                    row["current_evidence_gap"],
                ]
                for row in station_rows
            ],
        ),
        "",
        "- Station correction is still **watch**, not rollout-ready.",
        "- The current evidence is insufficient because the broad `station_correction` intervention already failed and several hotspot cities still have tiny samples or confidence-dominated failure modes.",
        "",
        "## Gate hardening",
        "",
        render_table(
            ["Rule ID", "Type", "Rule", "Pass condition", "Blocked by", "Soft warning"],
            [
                [
                    row["rule_id"],
                    row["type"],
                    row["rule"],
                    row["pass_condition"],
                    row["blocked_by"] or "n/a",
                    row["soft_warning"] or "",
                ]
                for row in gate_rows_data
            ],
        ),
        "",
        "### Pass / fail rulebook",
        "",
        "- Any hard-fail hit means **baseline stays**.",
        "- Soft warnings do not allow rollout; they only define whether a clean pass can be narrated safely.",
        "- Improvement limited to one lucky city, one fold, or one regime family still counts as a failure.",
        "",
        "### Blocked-by list",
        "",
        render_table(
            ["Rule ID", "Blocked by", "Operational meaning"],
            [
                [
                    row["rule_id"],
                    row["blocked_by"] or "n/a",
                    "candidate remains local / baseline only" if row["type"] == "hard_fail" else "candidate still cannot be narrated as proven",
                ]
                for row in gate_rows_data
            ],
        ),
        "",
        "### Soft-warning list",
        "",
        render_table(
            ["Rule ID", "Soft warning", "Why it matters"],
            [
                [row["rule_id"], row["soft_warning"], row["rule"]]
                for row in gate_rows_data
                if row["soft_warning"]
            ],
        ),
        "",
        "### Decision tree",
        "",
        "1. Hard fail anywhere -> **baseline / hold**.",
        "2. Hard rules pass but soft warnings remain strong -> **replay or defer, not stage**.",
        "3. Hard rules pass and soft warnings are bounded -> **staging becomes eligible**, not automatic.",
        "4. Staging is never considered before the narrow replay passes.",
        "5. Prod review stays blocked until replay and future staging both succeed.",
        "",
        "## Anti-circumvention rules",
        "",
        render_table(
            ["Rule", "Prevents", "How to verify"],
            [
                [row["rule"], row["prevents"], row["verify_in_report"]]
                for row in anti_rows
            ],
        ),
        "",
        "## Trust / readiness framework",
        "",
        "- `trust_level` stays constrained by sample size, statistical reliability, stability, and confidence honesty.",
        "- `promotion_eligibility` remains the city-level source of truth.",
        "- `decision_confidence` is still weak for most gate cities because the current evidence is not decision-safe yet.",
        "",
        "### Current city buckets",
        "",
        f"- `separate gate required`: `{', '.join(row['icao'] for row in gate_cities)}`",
        f"- `need more history`: `{', '.join(row['icao'] for row in defer_cities)}`",
        "- `ready now`: none",
        "",
        "## Usefulness ranking",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Main blocker"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["promotability_reason"],
                ]
                for row in sorted(city_rows, key=lambda item: maybe_int(item.get("overall_robustness_rank")) or 999)
            ],
        ),
        "",
        "- No city is currently safe to use as a standalone proof point.",
        "",
        "## Decision state table",
        "",
        render_table(
            ["Direction", "State", "Owner rationale", "What must change"],
            [
                [row["direction"], row["state"], row["owner_rationale"], row["what_must_change"]]
                for row in decision_rows
            ],
        ),
        "",
        "## Risk hierarchy",
        "",
        render_table(
            ["Rank", "Risky false decision", "Potential harm", "Why tempting", "How to detect drift"],
            [
                [row["rank"], row["decision"], row["harm"], row["why_tempting"], row["drift_signal"]]
                for row in risk_rows
            ],
        ),
        "",
        "## Final recommendation",
        "",
        "- Keep the global answer at **HOLD** until a narrow floor-policy-only replay clears the hardened gate.",
        "- Treat observed-floor override as **isolated and unsafe by default**.",
        "- Keep best-signal policy and station correction blocked from rollout paths.",
        "- The next safest analysis is still a single-purpose floor-policy-only replay, not a broader retune.",
        "- " + smallest_additional_evidence_set(),
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    city_rows = load_city_rows()
    floor_rows = floor_hotspot_cases()
    floor_deltas = floor_delta_table(floor_rows)
    signal_rows = signal_policy_rows(city_rows, signal_segment_pairs())
    station_rows = station_correction_rows(city_rows)
    unblock_rows = unblock_criteria_rows()
    failure_rows = failure_taxonomy_rows()
    failure_state_rows_data = failure_state_rows()
    gate_rows_data = gate_rows()
    anti_rows = anti_circumvention_rows()
    decision_rows = decision_state_rows()
    risk_rows = risk_hierarchy_rows()
    late_rows = late_day_fragility_rows(city_rows)

    write_csv(REPO_ROOT / UNBLOCK_CRITERIA_CSV, unblock_rows)
    write_csv(REPO_ROOT / FAILURE_TAXONOMY_CSV, failure_rows)
    write_csv(REPO_ROOT / FAILURE_STATE_TABLE_CSV, failure_state_rows_data)
    write_csv(REPO_ROOT / HOTSPOT_CASE_TABLE_CSV, floor_rows)
    write_csv(REPO_ROOT / HOTSPOT_DELTA_TABLE_CSV, floor_deltas)
    write_csv(REPO_ROOT / SIGNAL_POLICY_PROOF_CSV, signal_rows)
    write_csv(REPO_ROOT / STATION_CORRECTION_ELIGIBILITY_CSV, station_rows)
    write_csv(REPO_ROOT / DECISION_STATE_TABLE_CSV, decision_rows)

    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        build_report(
            city_rows=city_rows,
            floor_rows=floor_rows,
            floor_delta_rows=floor_deltas,
            signal_rows=signal_rows,
            station_rows=station_rows,
            unblock_rows=unblock_rows,
            failure_rows=failure_rows,
            failure_state_rows_data=failure_state_rows_data,
            gate_rows_data=gate_rows_data,
            anti_rows=anti_rows,
            decision_rows=decision_rows,
            risk_rows=risk_rows,
            late_rows=late_rows,
        ),
        encoding="utf-8",
    )

    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {UNBLOCK_CRITERIA_CSV}")
    print(f"Wrote {FAILURE_TAXONOMY_CSV}")
    print(f"Wrote {FAILURE_STATE_TABLE_CSV}")
    print(f"Wrote {HOTSPOT_CASE_TABLE_CSV}")
    print(f"Wrote {HOTSPOT_DELTA_TABLE_CSV}")
    print(f"Wrote {SIGNAL_POLICY_PROOF_CSV}")
    print(f"Wrote {STATION_CORRECTION_ELIGIBILITY_CSV}")
    print(f"Wrote {DECISION_STATE_TABLE_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
