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

from scripts.polymeteo_backtest_post_analysis import write_csv
from scripts.polymeteo_hardened_floor_policy_outputs import build_report
from scripts.polymeteo_hardened_floor_policy_tables import (
    anti_circumvention_rows,
    decision_state_rows,
    failure_state_rows,
    failure_taxonomy_rows,
    gate_rows,
    risk_hierarchy_rows,
    unblock_criteria_rows,
)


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


def floor_positive_case_count(floor_rows: Sequence[Dict]) -> int:
    return sum(1 for row in floor_rows if (maybe_float(row.get("delta_abs_error")) or 0.0) < 0)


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
            floor_positive_case_count=floor_positive_case_count(floor_rows),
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
