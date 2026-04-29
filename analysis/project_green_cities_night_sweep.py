from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: shadow-only nightly sweep for the green control subset to quantify freshness, drift, timing, and support readiness.
"""

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR


GREEN_CONTROL_ICAOS = ("LLBG", "LTFM", "UUWW")

SOURCE_VERIFICATION_JSONL_PATH = Path("data/source_verification.jsonl")
ACTIVE_TRADING_ALIGNMENT_PATH = Path("reports/analysis/active_trading_truth_alignment.csv")
NIGHTLY_CASES_PATH = Path("reports/analysis/nightly_cases.csv")
SETTLEMENT_ALIGNMENT_PATH = Path("reports/analysis/settlement_alignment.csv")
SOURCE_CITY_RELIABILITY_PATH = Path("reports/analysis/source_city_reliability.csv")
CITY_STATUS_MATRIX_PATH = Path("reports/analysis/city_status_matrix.csv")
BACKTEST_CITY_DASHBOARD_PATH = Path("reports/analysis/backtest_city_dashboard.csv")

GREEN_CITIES_STATUS_MD_PATH = Path("reports/nightly/green_cities_status.md")
GREEN_CITIES_STATUS_CSV_PATH = Path("reports/nightly/green_cities_status.csv")
GREEN_CITIES_DRIFT_CSV_PATH = Path("reports/nightly/green_cities_drift.csv")
GREEN_CITIES_SUPPORT_READINESS_PATH = Path("reports/nightly/green_cities_support_readiness.md")
GREEN_CITIES_EXCEPTIONS_PATH = Path("reports/nightly/green_cities_exceptions.md")


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _lower(value: Any) -> str:
    return _clean(value).lower()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _round(value: Optional[float], digits: int = 3) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _index_by_icao(rows: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    indexed: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = _clean(row.get("icao")).upper()
        if icao:
            indexed[icao] = dict(row)
    return indexed


def _parse_utc(value: Any) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc)
    except ValueError:
        return None


def _minutes_since(value: Optional[datetime], *, now: datetime) -> Optional[float]:
    if value is None:
        return None
    return round((now - value).total_seconds() / 60.0, 1)


def _obs_temp_from_key(value: Any) -> Optional[float]:
    text = _clean(value)
    if "|" not in text:
        return None
    _, _, maybe_temp = text.rpartition("|")
    return _safe_float(maybe_temp)


def _load_live_verification_rows(repo_root: Path) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {icao: [] for icao in GREEN_CONTROL_ICAOS}
    path = repo_root / SOURCE_VERIFICATION_JSONL_PATH
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                try:
                    row = json.loads(text)
                except json.JSONDecodeError:
                    continue
                icao = _clean(row.get("icao")).upper()
                row_id = _clean(row.get("row_id"))
                if icao in grouped and row_id.startswith("live:"):
                    grouped[icao].append(row)
    except OSError:
        return grouped

    for icao in grouped:
        grouped[icao].sort(key=lambda row: _clean(row.get("issued_at_utc")))
    return grouped


def _source_signature(row: Dict[str, Any]) -> Tuple[str, str, bool, bool, bool]:
    snap = row.get("source_qc_snapshot") or {}
    return (
        _clean(snap.get("metar_source")) or "unknown",
        _clean(snap.get("observation_preference")) or "unknown",
        bool(snap.get("pws_present")),
        bool(snap.get("wu_present")),
        bool((_safe_float(snap.get("nearby_count")) or 0.0) > 0.0),
    )


def _source_switch_rate(rows: Sequence[Dict[str, Any]]) -> float:
    signatures = [_source_signature(row) for row in rows if row]
    if len(signatures) <= 1:
        return 0.0
    switches = 0
    previous = signatures[0]
    for current in signatures[1:]:
        if current != previous:
            switches += 1
        previous = current
    return round(switches / max(1, len(signatures) - 1), 3)


def _conflict_count(row: Dict[str, Any]) -> int:
    snap = row.get("source_qc_snapshot") or {}
    flags = snap.get("source_conflict_flags") or row.get("source_conflict_flags_at_issue") or []
    if isinstance(flags, list):
        return len(flags)
    if isinstance(flags, str):
        parts = [part.strip() for part in flags.split(",") if part.strip()]
        return len(parts)
    return 0


def _recent_conflict_rate(rows: Sequence[Dict[str, Any]]) -> float:
    if not rows:
        return 0.0
    material = sum(1 for row in rows if _conflict_count(row) >= 3)
    return round(material / len(rows), 3)


def _recent_conflict_density(rows: Sequence[Dict[str, Any]]) -> float:
    if not rows:
        return 0.0
    avg_flags = sum(_conflict_count(row) for row in rows) / len(rows)
    return round(min(1.0, avg_flags / 6.0), 3)


def _grade_rank(value: Any) -> int:
    grade = _lower(value)
    return {"a": 5, "b": 4, "c": 3, "d": 2, "e": 1, "f": 0}.get(grade, -1)


def _status_rank(value: str) -> int:
    return {"GREEN-STABLE": 0, "GREEN-WATCH": 1, "GREEN-CAUTION": 2}.get(value, 9)


def _settlement_agreement_rate(settlement: Dict[str, Any], active: Dict[str, Any]) -> float:
    divergence = _lower(active.get("divergence_status") or settlement.get("source_divergence_status"))
    settlement_state = _lower(active.get("settlement_verification_state") or settlement.get("settlement_source_status"))
    truth_status = _lower(active.get("current_truth_status") or settlement.get("truth_status"))

    if divergence == "aligned" and settlement_state in {"verified_direct", "observed_day_max"} and truth_status == "market_confirmed":
        return 1.0
    if divergence == "aligned" and settlement_state in {"verified_open_day", "current_temp_fallback", "not_applicable"}:
        return 0.5
    if divergence in {"not_applicable", ""} and truth_status in {"market_confirmed", "direct_observation"}:
        return 0.75
    return 0.0


def _support_readiness(status: str) -> Dict[str, str]:
    if status == "GREEN-STABLE":
        return {
            "market_support": "enabled",
            "telegram_reasoning": "enabled",
            "nightly_audit": "enabled",
            "consensus_benchmark": "enabled",
        }
    if status == "GREEN-WATCH":
        return {
            "market_support": "limited",
            "telegram_reasoning": "cautious",
            "nightly_audit": "enabled",
            "consensus_benchmark": "enabled_with_caution",
        }
    return {
        "market_support": "shadow_only",
        "telegram_reasoning": "shadow_only",
        "nightly_audit": "enabled",
        "consensus_benchmark": "shadow_only",
    }


def classify_green_city_status(metrics: Dict[str, Any]) -> Tuple[str, str]:
    settlement_rate = _safe_float(metrics.get("settlement_agreement_rate")) or 0.0
    source_consistency = _safe_float(metrics.get("source_continuity_score")) or 0.0
    quality_grade = _lower(metrics.get("source_quality_grade"))
    recent_conflict_density = _safe_float(metrics.get("recent_conflict_density")) or 0.0
    support_noise = _safe_float(metrics.get("support_noise_score")) or 0.0
    alert_severity = _lower(metrics.get("alert_timing_severity"))
    alert_lag = abs(_safe_float(metrics.get("alert_lag_min")) or 0.0)
    detection_lag = abs(_safe_float(metrics.get("max_detection_lag_min")) or 0.0)
    false_upside = _lower(metrics.get("false_upside_after_closeout_flag")) == "true"
    divergence = _lower(metrics.get("divergence_status"))

    reasons: List[str] = []

    if divergence not in {"aligned", "not_applicable", ""} or settlement_rate < 0.5:
        reasons.append("settlement mismatch or weak agreement")
        return "GREEN-CAUTION", "; ".join(reasons)

    if quality_grade in {"d", "e", "f"} or source_consistency < 0.5:
        reasons.append("source quality degraded or continuity too weak")
        return "GREEN-CAUTION", "; ".join(reasons)

    if recent_conflict_density >= 0.8:
        reasons.append("conflict density is too high for active support")
        return "GREEN-CAUTION", "; ".join(reasons)

    if alert_severity in {"high", "critical"}:
        reasons.append(f"alert timing needs repair ({alert_severity})")
    if alert_lag > 20:
        reasons.append(f"alert lag is {alert_lag:.1f}m")
    if detection_lag > 30:
        reasons.append(f"max detection lag is {detection_lag:.1f}m")
    if false_upside:
        reasons.append("closeout false-upside guard fired")
    if support_noise >= 4:
        reasons.append(f"support noise score is {support_noise:.1f}")
    if recent_conflict_density >= 0.35:
        reasons.append(f"recent conflict density is {recent_conflict_density:.3f}")
    if quality_grade == "c":
        reasons.append("source quality is usable but not clean")

    if reasons:
        return "GREEN-WATCH", "; ".join(reasons)

    return "GREEN-STABLE", "fresh observations, aligned settlement truth, and no material drift"


def classify_drift(current: Dict[str, Any], previous: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    if not previous:
        return "new_city_or_no_baseline", "no previous live verification row is available"

    quality_now = _clean(current.get("source_quality_grade"))
    quality_prev = _clean(previous.get("source_quality_grade"))
    quality_delta = _grade_rank(quality_now) - _grade_rank(quality_prev)
    consistency_now = _safe_float(current.get("source_continuity_score")) or 0.0
    consistency_prev = _safe_float(previous.get("source_continuity_score")) or 0.0
    conflict_now = _safe_float(current.get("conflict_count")) or 0.0
    conflict_prev = _safe_float(previous.get("conflict_count")) or 0.0
    peak_now = _safe_float(current.get("peak_timing_error_min")) or 0.0
    peak_prev = _safe_float(previous.get("peak_timing_error_min")) or 0.0

    reasons: List[str] = []
    if quality_delta <= -2 or consistency_now - consistency_prev <= -0.2 or conflict_now - conflict_prev >= 2:
        if quality_delta <= -2:
            reasons.append("quality grade worsened materially")
        if consistency_now - consistency_prev <= -0.2:
            reasons.append("source consistency dropped materially")
        if conflict_now - conflict_prev >= 2:
            reasons.append("conflict count increased materially")
        return "material_drift", "; ".join(reasons)

    if quality_delta > 0 or consistency_now - consistency_prev >= 0.1 or peak_prev - peak_now >= 2:
        if quality_delta > 0:
            reasons.append("quality grade improved")
        if consistency_now - consistency_prev >= 0.1:
            reasons.append("source consistency improved")
        if peak_prev - peak_now >= 2:
            reasons.append("peak timing error improved")
        return "improving", "; ".join(reasons)

    if quality_delta < 0 or consistency_now != consistency_prev or conflict_now != conflict_prev or peak_now != peak_prev:
        if quality_delta < 0:
            reasons.append("quality grade softened")
        if consistency_now != consistency_prev:
            reasons.append("source consistency shifted slightly")
        if conflict_now != conflict_prev:
            reasons.append("conflict count shifted slightly")
        if peak_now != peak_prev:
            reasons.append("peak timing error moved")
        return "minor_drift", "; ".join(reasons)

    return "stable", "night-over-night metrics are flat"


def build_green_cities_rows(repo_root: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    now = datetime.now(timezone.utc)
    live_rows = _load_live_verification_rows(repo_root)
    active_index = _index_by_icao(_read_csv_rows(repo_root / ACTIVE_TRADING_ALIGNMENT_PATH))
    nightly_index = _index_by_icao(_read_csv_rows(repo_root / NIGHTLY_CASES_PATH))
    settlement_index = _index_by_icao(_read_csv_rows(repo_root / SETTLEMENT_ALIGNMENT_PATH))
    source_index = _index_by_icao(_read_csv_rows(repo_root / SOURCE_CITY_RELIABILITY_PATH))
    city_index = _index_by_icao(_read_csv_rows(repo_root / CITY_STATUS_MATRIX_PATH))
    backtest_index = _index_by_icao(_read_csv_rows(repo_root / BACKTEST_CITY_DASHBOARD_PATH))

    status_rows: List[Dict[str, Any]] = []
    drift_rows: List[Dict[str, Any]] = []

    for icao in GREEN_CONTROL_ICAOS:
        rows = live_rows.get(icao) or []
        current_live = rows[-1] if rows else {}
        previous_live = rows[-2] if len(rows) >= 2 else None
        recent_live = rows[-7:] if rows else []

        active = active_index.get(icao, {})
        nightly = nightly_index.get(icao, {})
        settlement = settlement_index.get(icao, {})
        source = source_index.get(icao, {})
        city = city_index.get(icao, {})
        backtest = backtest_index.get(icao, {})

        snap = current_live.get("source_qc_snapshot") or {}
        current_temp = (
            _safe_float(active.get("current_temp_c"))
            or _safe_float(settlement.get("current_temp_c"))
            or _obs_temp_from_key(snap.get("metar_observation_key"))
        )
        display_max = (
            _safe_float(settlement.get("canonical_max_c"))
            or _safe_float(active.get("day_max_c"))
            or _safe_float(current_live.get("actual_daymax"))
        )
        source_quality_grade = _clean(snap.get("source_quality_grade"))
        source_continuity_score = _safe_float(snap.get("source_consistency_score"))
        observation_trust_score = _safe_float(snap.get("observation_trust_score"))
        snapshot_age_min = _minutes_since(_parse_utc(current_live.get("issued_at_utc")), now=now)
        observation_freshness_min = _safe_float(current_live.get("metar_age_at_issue") or snap.get("metar_age_min"))
        recent_conflict_rate = _recent_conflict_rate(recent_live)
        recent_conflict_density = _recent_conflict_density(recent_live)
        source_switch_rate = _source_switch_rate(recent_live)
        settlement_agreement_rate = _settlement_agreement_rate(settlement, active)
        alert_lag_min = _safe_float(active.get("lag_to_alert_min"))
        max_detection_lag_min = _safe_float(active.get("lag_to_detection_min"))
        peak_timing_error_min = _safe_float(current_live.get("peak_timing_error") or city.get("latest_peak_timing_error"))
        support_noise_score = _safe_float(active.get("support_noise_score") or nightly.get("support_noise_score"))
        support_noise_score = support_noise_score if support_noise_score is not None else 0.0

        metrics = {
            "divergence_status": active.get("divergence_status") or settlement.get("source_divergence_status"),
            "settlement_agreement_rate": settlement_agreement_rate,
            "source_quality_grade": source_quality_grade,
            "source_continuity_score": source_continuity_score,
            "recent_conflict_density": recent_conflict_density,
            "support_noise_score": support_noise_score,
            "alert_timing_severity": active.get("alert_timing_severity") or nightly.get("alert_timing_severity"),
            "alert_lag_min": alert_lag_min,
            "max_detection_lag_min": max_detection_lag_min,
            "false_upside_after_closeout_flag": current_live.get("false_upside_after_closeout_flag"),
        }
        status, reason = classify_green_city_status(metrics)
        support_readiness = _support_readiness(status)

        previous_projection = {}
        if previous_live:
            previous_snap = previous_live.get("source_qc_snapshot") or {}
            previous_projection = {
                "source_quality_grade": _clean(previous_snap.get("source_quality_grade")),
                "source_continuity_score": _safe_float(previous_snap.get("source_consistency_score")),
                "conflict_count": _conflict_count(previous_live),
                "peak_timing_error_min": _safe_float(previous_live.get("peak_timing_error")),
            }
        drift_level, drift_reason = classify_drift(
            {
                "source_quality_grade": source_quality_grade,
                "source_continuity_score": source_continuity_score,
                "conflict_count": _conflict_count(current_live),
                "peak_timing_error_min": peak_timing_error_min,
            },
            previous_projection or None,
        )

        fallback_bits: List[str] = []
        if bool(snap.get("pws_present")):
            fallback_bits.append("PWS")
        if bool(snap.get("taf_present")):
            fallback_bits.append("TAF")
        if bool((_safe_float(snap.get("nearby_count")) or 0.0) > 0.0):
            fallback_bits.append(f"nearby:{int(_safe_float(snap.get('nearby_count')) or 0)}")
        if bool(snap.get("wu_present")):
            fallback_bits.append("WU")
        fallback_status = ", ".join(fallback_bits) or "METAR-only"

        city_name = _clean(active.get("city") or settlement.get("city") or city.get("city") or source.get("city") or icao)
        current_truth_status = _clean(active.get("current_truth_status") or settlement.get("truth_status"))
        current_max_state = (
            f"{_round(display_max, 1)}C / {current_truth_status or 'unknown'}"
            if display_max is not None
            else current_truth_status or "unknown"
        )
        source_backbone_status = (
            f"{_clean(snap.get('metar_source')) or 'unknown'} / grade {source_quality_grade or 'n/a'} / consistency {_round(source_continuity_score, 3) or 'n/a'}"
        )
        timing_health = _clean(active.get("alert_timing_verdict") or nightly.get("alert_timing_verdict") or "unknown")

        row = {
            "generated_at_utc": now.replace(microsecond=0).isoformat(),
            "icao": icao,
            "city": city_name,
            "green_status": status,
            "status_reason": reason,
            "current_temp_c": _round(current_temp, 1),
            "current_max_state": current_max_state,
            "current_truth_status": current_truth_status,
            "observation_freshness_min": _round(observation_freshness_min, 1),
            "snapshot_age_min": _round(snapshot_age_min, 1),
            "source_backbone_status": source_backbone_status,
            "fallback_source_status": fallback_status,
            "source_quality_grade": source_quality_grade,
            "source_continuity_score": _round(source_continuity_score, 3),
            "observation_trust_score": _round(observation_trust_score, 3),
            "recent_conflict_rate": _round(recent_conflict_rate, 3),
            "recent_conflict_density": _round(recent_conflict_density, 3),
            "source_switch_rate": _round(source_switch_rate, 3),
            "max_detection_lag_min": _round(max_detection_lag_min, 1),
            "alert_lag_min": _round(alert_lag_min, 1),
            "peak_timing_error_min": _round(peak_timing_error_min, 2),
            "timing_health": timing_health,
            "support_noise_score": _round(support_noise_score, 1),
            "support_noise_verdict": _clean(active.get("support_noise_verdict") or nightly.get("support_verdict")),
            "settlement_agreement_rate": _round(settlement_agreement_rate, 3),
            "settlement_state": _clean(active.get("settlement_verification_state") or settlement.get("settlement_source_status")),
            "divergence_status": _clean(active.get("divergence_status") or settlement.get("source_divergence_status")),
            "backtest_guard_status": _clean(backtest.get("backtest_guard_status")),
            "night_over_night_drift": drift_level,
            "drift_reason": drift_reason,
            "market_support_use": support_readiness["market_support"],
            "telegram_reasoning_use": support_readiness["telegram_reasoning"],
            "nightly_audit_use": support_readiness["nightly_audit"],
            "consensus_benchmark_use": support_readiness["consensus_benchmark"],
            "support_rotation_recommendation": "normal_support_rotation" if status == "GREEN-STABLE" else ("keep_support_but_watch" if status == "GREEN-WATCH" else "hold_out_of_active_support"),
            "most_reliable_hint": _clean(source.get("quality_note") or snap.get("quality_summary")),
        }
        status_rows.append(row)

        drift_rows.append(
            {
                "generated_at_utc": row["generated_at_utc"],
                "icao": icao,
                "city": city_name,
                "previous_row_id": _clean(previous_live.get("row_id") if previous_live else ""),
                "current_row_id": _clean(current_live.get("row_id")),
                "previous_quality_grade": previous_projection.get("source_quality_grade", ""),
                "current_quality_grade": source_quality_grade,
                "previous_source_continuity_score": _round(previous_projection.get("source_continuity_score"), 3),
                "current_source_continuity_score": _round(source_continuity_score, 3),
                "source_continuity_delta": _round(
                    (source_continuity_score - (previous_projection.get("source_continuity_score") or 0.0))
                    if previous_projection
                    else None,
                    3,
                ),
                "previous_conflict_count": previous_projection.get("conflict_count", ""),
                "current_conflict_count": _conflict_count(current_live),
                "conflict_delta": _round(
                    (_conflict_count(current_live) - (previous_projection.get("conflict_count") or 0.0))
                    if previous_projection
                    else None,
                    1,
                ),
                "previous_peak_timing_error_min": _round(previous_projection.get("peak_timing_error_min"), 2),
                "current_peak_timing_error_min": _round(peak_timing_error_min, 2),
                "peak_timing_delta_min": _round(
                    (peak_timing_error_min - (previous_projection.get("peak_timing_error_min") or 0.0))
                    if previous_projection and peak_timing_error_min is not None
                    else None,
                    2,
                ),
                "drift_level": drift_level,
                "drift_reason": drift_reason,
            }
        )

    status_rows.sort(key=lambda row: (_status_rank(_clean(row.get("green_status"))), _clean(row.get("icao"))))
    drift_rows.sort(key=lambda row: (_status_rank(_clean(next((status["green_status"] for status in status_rows if status["icao"] == row["icao"]), "GREEN-CAUTION"))), _clean(row.get("icao"))))
    return status_rows, drift_rows


def render_green_cities_status(rows: Sequence[Dict[str, Any]], *, generated_at: datetime) -> str:
    lines = [
        "# Green Cities Status",
        "",
        f"_Generated at {generated_at.isoformat()} UTC_",
        "",
        "- Scope: operational green control subset only (`LLBG`, `LTFM`, `UUWW`).",
        "- Meaning here: these are the canary/live-monitor cities we keep under extra nightly control, not formal `ready` promotion labels.",
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"## {row['icao']} {row['city']}",
                f"- Status: `{row['green_status']}` — {row['status_reason']}",
                f"- Current state: `{row['current_temp_c'] or 'n/a'}C` / max `{row['current_max_state']}`",
                f"- Freshness: obs `{row['observation_freshness_min'] or 'n/a'} min`, snapshot `{row['snapshot_age_min'] or 'n/a'} min`",
                f"- Source backbone: `{row['source_backbone_status']}`",
                f"- Fallbacks: `{row['fallback_source_status']}`",
                f"- Timing: detect `{row['max_detection_lag_min'] or 'n/a'} min`, alert `{row['alert_lag_min'] or 'n/a'} min`, peak error `{row['peak_timing_error_min'] or 'n/a'} min`, verdict `{row['timing_health']}`",
                f"- Stability: conflict rate `{row['recent_conflict_rate']}`, conflict density `{row['recent_conflict_density']}`, switch rate `{row['source_switch_rate']}`, drift `{row['night_over_night_drift']}`",
                f"- Settlement/support: agreement `{row['settlement_agreement_rate']}`, state `{row['settlement_state']}`, support noise `{row['support_noise_score']}` / `{row['support_noise_verdict']}`",
                "",
            ]
        )
    return "\n".join(lines)


def render_green_cities_support_readiness(rows: Sequence[Dict[str, Any]], *, generated_at: datetime) -> str:
    lines = [
        "# Green Cities Support Readiness",
        "",
        f"_Generated at {generated_at.isoformat()} UTC_",
        "",
        "| ICAO | Status | Market support | Telegram reasoning | Nightly audit | Consensus benchmark |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['icao']} | {row['green_status']} | {row['market_support_use']} | {row['telegram_reasoning_use']} | {row['nightly_audit_use']} | {row['consensus_benchmark_use']} |"
        )
    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- `GREEN-STABLE`: keep the city in normal support rotation.",
            "- `GREEN-WATCH`: keep support enabled, but treat timing/noise drift as a caution signal.",
            "- `GREEN-CAUTION`: do not let the city push active support conclusions until the source issue is cleared.",
            "",
        ]
    )
    return "\n".join(lines)


def render_green_cities_exceptions(rows: Sequence[Dict[str, Any]], *, generated_at: datetime) -> str:
    exceptions = [row for row in rows if _clean(row.get("green_status")) != "GREEN-STABLE"]
    lines = [
        "# Green Cities Exceptions",
        "",
        f"_Generated at {generated_at.isoformat()} UTC_",
        "",
    ]
    if not exceptions:
        lines.append("- No exceptions; every green city remained stable tonight.")
        lines.append("")
        return "\n".join(lines)

    for row in exceptions:
        lines.extend(
            [
                f"## {row['icao']} {row['city']}",
                f"- Status: `{row['green_status']}`",
                f"- Why: {row['status_reason']}",
                f"- Drift: `{row['night_over_night_drift']}` — {row['drift_reason']}",
                f"- Support action: `{row['support_rotation_recommendation']}`",
                "",
            ]
        )
    return "\n".join(lines)


def build_green_cities_night_sweep_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    generated_at = datetime.now(timezone.utc).replace(microsecond=0)

    status_rows, drift_rows = build_green_cities_rows(root)

    _write_csv_rows(root / GREEN_CITIES_STATUS_CSV_PATH, status_rows)
    _write_csv_rows(root / GREEN_CITIES_DRIFT_CSV_PATH, drift_rows)
    _write_text(root / GREEN_CITIES_STATUS_MD_PATH, render_green_cities_status(status_rows, generated_at=generated_at))
    _write_text(
        root / GREEN_CITIES_SUPPORT_READINESS_PATH,
        render_green_cities_support_readiness(status_rows, generated_at=generated_at),
    )
    _write_text(root / GREEN_CITIES_EXCEPTIONS_PATH, render_green_cities_exceptions(status_rows, generated_at=generated_at))

    biggest_drift = max(
        drift_rows,
        key=lambda row: ({"material_drift": 3, "minor_drift": 2, "stable": 1, "improving": 0, "new_city_or_no_baseline": 0}.get(_clean(row.get("drift_level")), 0), _safe_float(row.get("current_conflict_count")) or 0.0),
        default={},
    )
    biggest_timing = max(
        status_rows,
        key=lambda row: max(abs(_safe_float(row.get("alert_lag_min")) or 0.0), abs(_safe_float(row.get("max_detection_lag_min")) or 0.0)),
        default={},
    )
    most_reliable = max(
        status_rows,
        key=lambda row: (
            _safe_float(row.get("source_continuity_score")) or 0.0,
            _grade_rank(row.get("source_quality_grade")),
            -(_safe_float(row.get("recent_conflict_density")) or 0.0),
        ),
        default={},
    )

    return {
        "status_md_path": str(root / GREEN_CITIES_STATUS_MD_PATH),
        "status_csv_path": str(root / GREEN_CITIES_STATUS_CSV_PATH),
        "drift_csv_path": str(root / GREEN_CITIES_DRIFT_CSV_PATH),
        "support_readiness_path": str(root / GREEN_CITIES_SUPPORT_READINESS_PATH),
        "exceptions_path": str(root / GREEN_CITIES_EXCEPTIONS_PATH),
        "checked_icaos": list(GREEN_CONTROL_ICAOS),
        "biggest_drift_risk": _clean(biggest_drift.get("icao")),
        "biggest_timing_lag": _clean(biggest_timing.get("icao")),
        "most_reliable_city": _clean(most_reliable.get("icao")),
    }


__all__ = [
    "GREEN_CONTROL_ICAOS",
    "GREEN_CITIES_STATUS_MD_PATH",
    "GREEN_CITIES_STATUS_CSV_PATH",
    "GREEN_CITIES_DRIFT_CSV_PATH",
    "GREEN_CITIES_SUPPORT_READINESS_PATH",
    "GREEN_CITIES_EXCEPTIONS_PATH",
    "build_green_cities_night_sweep_outputs",
    "build_green_cities_rows",
    "classify_green_city_status",
    "classify_drift",
    "render_green_cities_exceptions",
    "render_green_cities_status",
    "render_green_cities_support_readiness",
]
