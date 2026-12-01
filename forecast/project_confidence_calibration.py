from __future__ import annotations

from collections import defaultdict
from typing import Dict, Iterable, List, Optional

from evidence.project_backtest_verification import run_source_verification_backtest
from forecast.project_confidence import apply_source_quality_confidence_adjustment
from evidence.project_source_verification import verification_row_usable_for_calibration


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _rate(num: int, den: int) -> Optional[float]:
    if den <= 0:
        return None
    return round(num / den, 3)


def _mean(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return round(sum(values) / len(values), 3)


def _sample_meta(sample_size: int) -> Dict[str, object]:
    weak_sample_flag = sample_size < 5
    if sample_size >= 12:
        caution = "strong"
    elif sample_size >= 6:
        caution = "limited"
    elif sample_size >= 1:
        caution = "weak"
    else:
        caution = "none"
    approx_rate_band_95 = None if sample_size <= 0 else round(0.98 / (sample_size ** 0.5), 3)
    return {
        "sample_size": sample_size,
        "weak_sample_flag": weak_sample_flag,
        "reliability_caution": caution,
        "approx_rate_band_95": approx_rate_band_95,
    }


def _error_bucket(error_value: Optional[float]) -> str:
    if error_value is None:
        return "unknown"
    error_value = abs(float(error_value))
    if error_value <= 0.5:
        return "err_le_0.5"
    if error_value <= 1.0:
        return "err_0.5_1.0"
    if error_value <= 2.0:
        return "err_1.0_2.0"
    return "err_gt_2.0"


def _confidence_bucket(conf_value: Optional[float]) -> str:
    if conf_value is None:
        return "unknown"
    conf_value = float(conf_value)
    if conf_value < 45:
        return "conf_lt_45"
    if conf_value < 60:
        return "conf_45_60"
    if conf_value < 75:
        return "conf_60_75"
    return "conf_ge_75"


def _is_overconfident(confidence: Optional[float], error_value: Optional[float]) -> bool:
    return confidence is not None and error_value is not None and float(confidence) >= 75 and abs(float(error_value)) >= 1.0


def _is_underconfident(confidence: Optional[float], error_value: Optional[float]) -> bool:
    return confidence is not None and error_value is not None and float(confidence) <= 55 and abs(float(error_value)) <= 0.5


def run_confidence_calibration_diagnostics(rows: Iterable[Dict], *, warmup_rows: int = 3) -> Dict[str, object]:
    replay = run_source_verification_backtest(rows, warmup_rows=warmup_rows)
    replay_rows = replay.get("rows") or []
    evaluated_rows: List[Dict] = []
    excluded_rows: List[Dict] = []
    for row in replay_rows:
        item = dict(row)
        base_conf = _safe_float(item.get("confidence_at_issue"))
        usable = verification_row_usable_for_calibration(item)
        eligible = bool(item.get("eligible_for_scored_eval"))
        if base_conf is None or not usable or not eligible:
            item["calibration_excluded_reason"] = (
                "missing_confidence" if base_conf is None else
                "weak_verification_grade" if not usable else
                "warmup_history_insufficient"
            )
            excluded_rows.append(item)
            continue
        adjusted = apply_source_quality_confidence_adjustment(
            int(round(base_conf)),
            source_qc=item.get("source_qc_snapshot") or {},
            source_reliability={
                "reliability_score": item.get("reliability_score_before"),
                "reliability_bucket": item.get("reliability_bucket_before"),
                "weak_sample_flag": item.get("weak_sample_flag_before"),
                "usable_verified_sample_size": item.get("usable_verified_sample_size_before"),
                "taf_support_rate": item.get("taf_support_rate_before"),
                "wu_support_rate": item.get("wu_support_rate_before"),
                "pws_support_rate": item.get("pws_support_rate_before"),
                "nearby_support_rate": item.get("nearby_support_rate_before"),
                "nowcast_hit_rate": item.get("nowcast_hit_rate_before"),
            },
            city_code=item.get("icao"),
            regime=item.get("issued_phase"),
            verified_support={
                "taf_support_flag": item.get("taf_support_flag"),
                "wu_supported_flag": item.get("wu_supported_flag"),
                "pws_supported_flag": item.get("pws_supported_flag"),
                "nearby_supported_flag": item.get("nearby_supported_flag"),
            },
        )
        item["confidence_before"] = int(round(base_conf))
        item["confidence_after"] = adjusted
        item["confidence_delta"] = adjusted - int(round(base_conf))
        item["error_bucket"] = _error_bucket(item.get("tmax_absolute_error"))
        item["confidence_bucket_before"] = _confidence_bucket(item["confidence_before"])
        item["confidence_bucket_after"] = _confidence_bucket(item["confidence_after"])
        evaluated_rows.append(item)

    overall = {
        **_sample_meta(len(evaluated_rows)),
        "row_count": len(evaluated_rows),
        "excluded_row_count": len(excluded_rows),
        "avg_confidence_shift": _mean([float(row["confidence_delta"]) for row in evaluated_rows]),
        "overconfidence_rate_before": _rate(sum(1 for row in evaluated_rows if _is_overconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(evaluated_rows)),
        "overconfidence_rate_after": _rate(sum(1 for row in evaluated_rows if _is_overconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(evaluated_rows)),
        "underconfidence_rate_before": _rate(sum(1 for row in evaluated_rows if _is_underconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(evaluated_rows)),
        "underconfidence_rate_after": _rate(sum(1 for row in evaluated_rows if _is_underconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(evaluated_rows)),
    }

    mean_conf_by_error_rows = []
    error_groups: Dict[str, List[Dict]] = defaultdict(list)
    for row in evaluated_rows:
        error_groups[row["error_bucket"]].append(row)
    for bucket, bucket_rows in sorted(error_groups.items()):
        meta = _sample_meta(len(bucket_rows))
        mean_conf_by_error_rows.append(
            {
                "table": "mean_confidence_by_error_bucket",
                "segment": "error_bucket",
                "segment_value": bucket,
                **meta,
                "mean_confidence_before": _mean([float(row["confidence_before"]) for row in bucket_rows]),
                "mean_confidence_after": _mean([float(row["confidence_after"]) for row in bucket_rows]),
                "mean_realized_error": _mean([abs(float(row["tmax_absolute_error"])) for row in bucket_rows if _safe_float(row.get("tmax_absolute_error")) is not None]),
            }
        )

    conf_vs_error_rows = []
    confidence_groups: Dict[str, List[Dict]] = defaultdict(list)
    for row in evaluated_rows:
        confidence_groups[row["confidence_bucket_before"]].append(row)
    for bucket, bucket_rows in sorted(confidence_groups.items()):
        meta = _sample_meta(len(bucket_rows))
        conf_vs_error_rows.append(
            {
                "table": "confidence_vs_realized_error",
                "segment": "confidence_bucket_before",
                "segment_value": bucket,
                **meta,
                "mean_realized_error": _mean([abs(float(row["tmax_absolute_error"])) for row in bucket_rows if _safe_float(row.get("tmax_absolute_error")) is not None]),
                "overconfidence_rate": _rate(sum(1 for row in bucket_rows if _is_overconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(bucket_rows)),
                "underconfidence_rate": _rate(sum(1 for row in bucket_rows if _is_underconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(bucket_rows)),
            }
        )

    city_drift_rows = []
    per_city: Dict[str, List[Dict]] = defaultdict(list)
    for row in evaluated_rows:
        per_city[str(row.get("icao") or "")].append(row)
    for icao, city_rows in sorted(per_city.items()):
        meta = _sample_meta(len(city_rows))
        city_drift_rows.append(
            {
                "table": "city_level_confidence_drift",
                "segment": "icao",
                "segment_value": icao,
                **meta,
                "avg_confidence_before": _mean([float(row["confidence_before"]) for row in city_rows]),
                "avg_confidence_after": _mean([float(row["confidence_after"]) for row in city_rows]),
                "avg_confidence_shift": _mean([float(row["confidence_delta"]) for row in city_rows]),
                "overconfidence_rate_before": _rate(sum(1 for row in city_rows if _is_overconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(city_rows)),
                "overconfidence_rate_after": _rate(sum(1 for row in city_rows if _is_overconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(city_rows)),
                "underconfidence_rate_before": _rate(sum(1 for row in city_rows if _is_underconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(city_rows)),
                "underconfidence_rate_after": _rate(sum(1 for row in city_rows if _is_underconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(city_rows)),
            }
        )

    regime_drift_rows = []
    per_regime: Dict[str, List[Dict]] = defaultdict(list)
    for row in evaluated_rows:
        per_regime[str(row.get("issued_phase") or "unknown")].append(row)
    for regime, regime_rows in sorted(per_regime.items()):
        meta = _sample_meta(len(regime_rows))
        regime_drift_rows.append(
            {
                "table": "regime_level_confidence_drift",
                "segment": "issued_phase",
                "segment_value": regime,
                **meta,
                "avg_confidence_before": _mean([float(row["confidence_before"]) for row in regime_rows]),
                "avg_confidence_after": _mean([float(row["confidence_after"]) for row in regime_rows]),
                "avg_confidence_shift": _mean([float(row["confidence_delta"]) for row in regime_rows]),
                "overconfidence_rate_before": _rate(sum(1 for row in regime_rows if _is_overconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(regime_rows)),
                "overconfidence_rate_after": _rate(sum(1 for row in regime_rows if _is_overconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(regime_rows)),
                "underconfidence_rate_before": _rate(sum(1 for row in regime_rows if _is_underconfident(row.get("confidence_before"), row.get("tmax_absolute_error"))), len(regime_rows)),
                "underconfidence_rate_after": _rate(sum(1 for row in regime_rows if _is_underconfident(row.get("confidence_after"), row.get("tmax_absolute_error"))), len(regime_rows)),
            }
        )

    summary_rows = [
        {
            "table": "overall",
            "segment": "all",
            "segment_value": "all",
            **overall,
        },
        *mean_conf_by_error_rows,
        *conf_vs_error_rows,
        *city_drift_rows,
        *regime_drift_rows,
    ]

    return {
        "overall": overall,
        "summary_rows": summary_rows,
        "evaluated_rows": evaluated_rows,
        "excluded_rows": excluded_rows,
        "mean_confidence_by_error_bucket": mean_conf_by_error_rows,
        "confidence_vs_realized_error": conf_vs_error_rows,
        "city_level_confidence_drift": city_drift_rows,
        "regime_level_confidence_drift": regime_drift_rows,
    }


def build_confidence_calibration_v3_preview(rows: Iterable[Dict], *, warmup_rows: int = 3) -> Dict[str, object]:
    replay = run_source_verification_backtest(rows, warmup_rows=warmup_rows)
    replay_rows = replay.get("rows") or []
    grouped: Dict[tuple, List[Dict]] = defaultdict(list)
    for row in replay_rows:
        grouped[(str(row.get("icao") or ""), str(row.get("issued_phase") or "unknown"))].append(dict(row))

    preview_rows: List[Dict] = []
    for (icao, regime), scoped in sorted(grouped.items()):
        sample_size = len(scoped)
        usable_rows = [row for row in scoped if verification_row_usable_for_calibration(row)]
        weak_sample_rows = [
            row for row in scoped
            if bool(row.get("weak_sample_flag_before"))
            or (row.get("usable_verified_sample_size_before") is not None and int(row.get("usable_verified_sample_size_before")) < 5)
        ]
        support_ready_rows = [
            row for row in usable_rows
            if any(
                row.get(flag) is True
                for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag", "nearby_supported_flag")
            )
        ]
        sparse_support_rows = [
            row for row in usable_rows
            if all(row.get(flag) is None for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag"))
        ]
        positive_candidate_rows = [
            row for row in support_ready_rows
            if not bool(row.get("weak_sample_flag_before"))
            and (row.get("usable_verified_sample_size_before") is None or int(row.get("usable_verified_sample_size_before")) >= 5)
        ]
        if positive_candidate_rows:
            status = "candidate"
        elif support_ready_rows:
            status = "watch"
        else:
            status = "not_ready"

        preview_rows.append(
            {
                "icao": icao,
                "regime": regime,
                "sample_size": sample_size,
                "usable_row_count": len(usable_rows),
                "weak_sample_row_count": len(weak_sample_rows),
                "support_ready_row_count": len(support_ready_rows),
                "positive_candidate_row_count": len(positive_candidate_rows),
                "sparse_support_row_count": len(sparse_support_rows),
                "support_ready_rate": _rate(len(support_ready_rows), len(usable_rows)),
                "positive_candidate_rate": _rate(len(positive_candidate_rows), len(usable_rows)),
                "status": status,
                "recommended_next_step": (
                    "collect more live rows before any positive confidence uplift"
                    if status == "not_ready"
                    else "keep bounded uplift disabled until support repeats on more live rows"
                    if status == "watch"
                    else "candidate for bounded v3 uplift once live support repeats and stays explainable"
                ),
            }
        )

    overall = {
        "row_count": len(replay_rows),
        "segment_count": len(preview_rows),
        "candidate_segments": sum(1 for row in preview_rows if row["status"] == "candidate"),
        "watch_segments": sum(1 for row in preview_rows if row["status"] == "watch"),
        "not_ready_segments": sum(1 for row in preview_rows if row["status"] == "not_ready"),
    }
    return {
        "overall": overall,
        "preview_rows": preview_rows,
    }


def render_confidence_calibration_v3_preview(preview: Dict[str, object]) -> str:
    overall = preview.get("overall") or {}
    rows = preview.get("preview_rows") or []
    lines = [
        "# Confidence calibration v3 preview",
        "",
        "## Executive summary",
        f"- Replay rows seen: **{overall.get('row_count', 0)}**.",
        f"- Candidate segments for future bounded uplift: **{overall.get('candidate_segments', 0)}**.",
        f"- Watch segments: **{overall.get('watch_segments', 0)}**.",
        f"- Not-ready segments: **{overall.get('not_ready_segments', 0)}**.",
        "- This is a preparation layer only. It does **not** change the live confidence engine.",
        "",
        "## Segment readiness",
        "| ICAO | Regime | Sample | Usable | Weak-sample rows | Support-ready | Positive-candidate | Status | Next step |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {regime} | {sample} | {usable} | {weak} | {support} | {candidate} | {status} | {next_step} |".format(
                icao=row["icao"],
                regime=row["regime"],
                sample=row["sample_size"],
                usable=row["usable_row_count"],
                weak=row["weak_sample_row_count"],
                support=row["support_ready_row_count"],
                candidate=row["positive_candidate_row_count"],
                status=row["status"],
                next_step=row["recommended_next_step"],
            )
        )
    return "\n".join(lines) + "\n"
