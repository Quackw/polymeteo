from __future__ import annotations

from collections import Counter
from typing import Dict, List, Sequence


P0_CITIES = ["RJTT", "ZSPD", "UUWW", "EFHK", "LTFM", "EGLC", "LTAC", "LLBG"]
KEY_SUPPORT_FIELDS = [
    "taf_support_flag",
    "wu_supported_flag",
    "pws_supported_flag",
    "nearby_supported_flag",
    "peak_timing_error",
]


ACTIVATION_THRESHOLDS = {
    "preview": {
        "minimum_live_sample_overall": 0,
        "minimum_live_sample_by_city": 0,
        "minimum_live_sample_by_regime": 0,
        "max_sparse_field_tolerance": 1.0,
        "max_instability_tolerance": 1.0,
        "minimum_positive_support_evidence": 0,
    },
    "shadow": {
        "minimum_live_sample_overall": 8,
        "minimum_live_sample_by_city": 1,
        "minimum_live_sample_by_regime": 2,
        "max_sparse_field_tolerance": 0.85,
        "max_instability_tolerance": 0.35,
        "minimum_positive_support_evidence": 2,
    },
    "guarded_live": {
        "minimum_live_sample_overall": 20,
        "minimum_live_sample_by_city": 2,
        "minimum_live_sample_by_regime": 3,
        "max_sparse_field_tolerance": 0.55,
        "max_instability_tolerance": 0.22,
        "minimum_positive_support_evidence": 6,
    },
    "broader_live": {
        "minimum_live_sample_overall": 40,
        "minimum_live_sample_by_city": 3,
        "minimum_live_sample_by_regime": 5,
        "max_sparse_field_tolerance": 0.30,
        "max_instability_tolerance": 0.15,
        "minimum_positive_support_evidence": 14,
    },
}


def _rate(num: int, den: int):
    if den <= 0:
        return None
    return round(num / den, 3)


def _sample_caution(sample_size: int) -> str:
    if sample_size >= 12:
        return "strong"
    if sample_size >= 6:
        return "limited"
    if sample_size >= 1:
        return "weak"
    return "none"


def _live_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [row for row in rows if not str(row.get("row_id") or "").startswith("backfill:")]


def _usable_live_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [
        row for row in _live_rows(rows)
        if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
    ]


def _positive_support_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [
        row for row in rows
        if any(
            row.get(flag) is True
            for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag", "nearby_supported_flag")
        )
    ]


def _max_sparse_ratio(rows: Sequence[Dict]) -> float:
    if not rows:
        return 1.0
    ratios = []
    for field in KEY_SUPPORT_FIELDS:
        missing = sum(1 for row in rows if row.get(field) is None)
        ratios.append(missing / len(rows))
    return round(max(ratios), 3) if ratios else 1.0


def _instability_rate(rows: Sequence[Dict], calibration_result: Dict[str, object]) -> float:
    if not rows:
        return 1.0
    rates = []
    overall = calibration_result.get("overall") or {}
    for key in ("overconfidence_rate_after", "underconfidence_rate_after"):
        value = overall.get(key)
        if value is not None:
            rates.append(float(value))
    false_upside = _rate(sum(1 for row in rows if row.get("false_upside_after_closeout_flag")), len(rows))
    if false_upside is not None:
        rates.append(float(false_upside))
    return round(max(rates), 3) if rates else 1.0


def build_confidence_activation_readiness(
    *,
    verification_rows: Sequence[Dict],
    calibration_result: Dict[str, object],
    city_reliability_rows: Sequence[Dict],
) -> Dict[str, object]:
    live_rows = _live_rows(verification_rows)
    usable_live_rows = _usable_live_rows(verification_rows)
    positive_support_rows = _positive_support_rows(usable_live_rows)
    live_by_city = Counter(str(row.get("icao") or "") for row in usable_live_rows)
    live_by_regime = Counter(str(row.get("issued_phase") or "unknown") for row in usable_live_rows)
    p0_live_city_counts = {city: live_by_city.get(city, 0) for city in P0_CITIES}

    minimum_live_sample_by_city = min(p0_live_city_counts.values()) if p0_live_city_counts else 0
    minimum_live_sample_by_regime = min(live_by_regime.values()) if live_by_regime else 0
    max_sparse_field_tolerance = _max_sparse_ratio(live_rows)
    instability_tolerance = _instability_rate(usable_live_rows, calibration_result)
    positive_support_count = len(positive_support_rows)
    positive_support_cities = sorted({str(row.get("icao") or "") for row in positive_support_rows})

    current_metrics = {
        "minimum_live_sample_overall": len(usable_live_rows),
        "minimum_live_sample_by_city": minimum_live_sample_by_city,
        "minimum_live_sample_by_regime": minimum_live_sample_by_regime,
        "max_sparse_field_tolerance": max_sparse_field_tolerance,
        "max_instability_tolerance": instability_tolerance,
        "minimum_positive_support_evidence": positive_support_count,
    }

    readiness_rows = []
    for stage, thresholds in ACTIVATION_THRESHOLDS.items():
        all_pass = True
        for metric_name, threshold in thresholds.items():
            current_value = current_metrics.get(metric_name)
            if metric_name.startswith("max_"):
                passed = current_value is not None and float(current_value) <= float(threshold)
            else:
                passed = current_value is not None and float(current_value) >= float(threshold)
            all_pass = all_pass and passed
            readiness_rows.append(
                {
                    "rollout_stage": stage,
                    "metric_name": metric_name,
                    "current_value": current_value,
                    "threshold_value": threshold,
                    "passes": passed,
                    "status": "ready" if passed else "blocked",
                }
            )
        readiness_rows.append(
            {
                "rollout_stage": stage,
                "metric_name": "stage_verdict",
                "current_value": "ready" if all_pass else "blocked",
                "threshold_value": "all criteria must pass",
                "passes": all_pass,
                "status": "ready" if all_pass else "blocked",
            }
        )

    city_reliability_by_icao = {row["icao"]: row for row in city_reliability_rows}
    city_rows = []
    for icao in P0_CITIES:
        city_rel = city_reliability_by_icao.get(icao, {})
        city_rows.append(
            {
                "icao": icao,
                "live_sample": live_by_city.get(icao, 0),
                "positive_support_live_rows": sum(1 for row in positive_support_rows if str(row.get("icao") or "") == icao),
                "reliability_bucket": city_rel.get("reliability_bucket"),
                "sample_caution": _sample_caution(int(live_by_city.get(icao, 0) or 0)),
            }
        )

    stage_ready = {
        row["rollout_stage"]: bool(row["passes"])
        for row in readiness_rows
        if row["metric_name"] == "stage_verdict"
    }
    if stage_ready.get("broader_live"):
        overall_verdict = "broader_live_candidate"
    elif stage_ready.get("guarded_live"):
        overall_verdict = "guarded_live_candidate"
    elif stage_ready.get("shadow"):
        overall_verdict = "shadow_ready"
    else:
        overall_verdict = "preview_only"

    return {
        "current_metrics": current_metrics,
        "positive_support_cities": positive_support_cities,
        "readiness_rows": readiness_rows,
        "city_rows": city_rows,
        "overall_verdict": overall_verdict,
    }

