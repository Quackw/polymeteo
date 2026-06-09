#!/usr/bin/env python3
"""Unified calibration + source scoring layer for the weather brain.

Read-only evidence board. It measures forecast calibration and source
reliability from existing project artefacts, then proposes confidence/TG safety
rules without changing core forecast logic, trading logic, live flags, risk
limits, or Telegram sends.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"

TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SOURCE_TRUTH_JSON = ANALYSIS_DIR / "source_truth_scoreboard.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
WEATHER_VARIABLE_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
PROBABILITY_CALIBRATION_JSON = ANALYSIS_DIR / "probability_calibration_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.csv"
OUTPUT_CITY_CSV = ANALYSIS_DIR / "weather_brain_city_trust_matrix.csv"
OUTPUT_SOURCE_CSV = ANALYSIS_DIR / "weather_brain_source_scoring_table.csv"

SCORED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}
USABLE_HIT_VERDICTS = {"exact_hit", "runner_up_hit"}
MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
MIN_CITY_CALIBRATION_ROWS = 5
MIN_SOURCE_TRUTH_ROWS = 10


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def confidence_bin(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "unknown"
    lower = int(max(0, min(99, parsed)) // 10 * 10)
    return f"{lower:02d}-{lower + 9:02d}"


def horizon_bin(row: Mapping[str, Any]) -> str:
    dt = parse_dt(row.get("snapshot_hour_utc") or row.get("detected_at_utc"))
    if dt is None:
        return "unknown_horizon"
    hour = dt.hour
    if 0 <= hour < 6:
        return "utc_00_05"
    if 6 <= hour < 10:
        return "utc_06_09"
    if 10 <= hour < 14:
        return "utc_10_13"
    if 14 <= hour < 18:
        return "utc_14_17"
    return "utc_18_23"


def calibration_quality(n: int, mae: float | None, bias: float | None, usable_hit_rate: float | None) -> str:
    if n <= 0:
        return "no_verified_rows"
    if n < MIN_CITY_CALIBRATION_ROWS:
        return "bootstrap_only"
    if mae is None or bias is None or usable_hit_rate is None:
        return "insufficient_metrics"
    if mae <= 1.0 and abs(bias) <= 0.5 and usable_hit_rate >= 0.65:
        return "calibration_safe"
    if mae <= 1.75 and abs(bias) <= 1.0 and usable_hit_rate >= 0.50:
        return "needs_light_penalty"
    return "needs_penalty_or_review"


def score_operational_status(
    score: int,
    *,
    scored_rows: int,
    conflict_rate: float,
    grade: str,
    conflict_class: str,
) -> str:
    conflict_class = str(conflict_class or "")
    if conflict_class == "hard_source_conflict" or grade == "F":
        return "blocked"
    if grade == "D":
        return "noisy"
    if conflict_class in {
        "advisory_nowcast_conflict",
        "advisory_taf_mapping_conflict",
        "late_context_conflict_watch",
        "candidate_for_advisory_downgrade",
        "grade_only_watch",
    }:
        return "conditional" if score >= 55 else "experimental"
    if scored_rows < MIN_SOURCE_TRUTH_ROWS:
        if score >= 70:
            return "conditional"
        return "experimental"
    if score >= 80:
        return "trusted"
    if score >= 60:
        return "conditional"
    if score >= 40:
        return "noisy"
    return "blocked"


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def scored_truth_rows(truth_payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [row for row in rows(truth_payload) if str(row.get("audit_verdict") or "") in SCORED_VERDICTS]


def row_error(row: Mapping[str, Any]) -> float | None:
    parsed = safe_float(row.get("bucket_error"))
    if parsed is not None:
        return parsed
    primary = bucket_int(row.get("primary_bucket"))
    truth = bucket_int(row.get("truth_bucket"))
    if primary is None or truth is None:
        return None
    return float(primary - truth)


def metric_block(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    errors = [err for row in items if (err := row_error(row)) is not None]
    abs_errors = [abs(err) for err in errors]
    squared = [err * err for err in errors]
    exact = sum(1 for row in items if str(row.get("audit_verdict") or "") == "exact_hit")
    usable = sum(1 for row in items if str(row.get("audit_verdict") or "") in USABLE_HIT_VERDICTS)
    wrong = sum(1 for row in items if str(row.get("audit_verdict") or "") in MISS_VERDICTS)
    over = sum(1 for err in errors if err > 0)
    under = sum(1 for err in errors if err < 0)
    n = len(items)
    mae = round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None
    rmse = round(math.sqrt(sum(squared) / len(squared)), 4) if squared else None
    bias = round(sum(errors) / len(errors), 4) if errors else None
    median_abs = round(statistics.median(abs_errors), 4) if abs_errors else None
    return {
        "rows": n,
        "mae": mae,
        "rmse": rmse,
        "bias": bias,
        "median_abs_error": median_abs,
        "overforecast_share": ratio(over, len(errors)),
        "underforecast_share": ratio(under, len(errors)),
        "exact_hit_rate": ratio(exact, n),
        "usable_hit_rate": ratio(usable, n),
        "wrong_rate": ratio(wrong, n),
        "quality": calibration_quality(n, mae, bias, ratio(usable, n)),
    }


def group_metrics(scored: Sequence[Mapping[str, Any]], key_fields: Sequence[str], *, limit: int | None = None) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        key = tuple(str(row.get(field) or "unknown") for field in key_fields)
        grouped[key].append(row)
    out: list[dict[str, Any]] = []
    for key, items in grouped.items():
        metric = metric_block(items)
        out.append({key_fields[idx]: key[idx] for idx in range(len(key_fields))} | metric)
    out.sort(key=lambda row: (-int(row.get("rows") or 0), str(row)))
    return out[:limit] if limit else out


def best_vs_last(scored: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        key = (str(row.get("icao") or ""), str(row.get("local_date") or ""))
        if key[0] and key[1]:
            grouped[key].append(row)
    best_rows: list[Mapping[str, Any]] = []
    last_rows: list[Mapping[str, Any]] = []
    for items in grouped.values():
        best_rows.append(max(items, key=lambda row: safe_float(row.get("confidence"), -1.0) or -1.0))
        last_rows.append(
            max(
                items,
                key=lambda row: parse_dt(row.get("snapshot_hour_utc") or row.get("detected_at_utc")) or datetime.min.replace(tzinfo=timezone.utc),
            )
        )
    return {
        "best_signal": metric_block(best_rows),
        "last_signal": metric_block(last_rows),
        "city_days": len(grouped),
    }


def source_name_for_city(row: Mapping[str, Any], source_by_icao: Mapping[str, Mapping[str, Any]]) -> str:
    icao = str(row.get("icao") or "").strip().upper()
    source_row = source_by_icao.get(icao, {})
    return str(source_row.get("primary_observed_source") or source_row.get("configured_source_family") or "unknown")


def build_forecast_calibration_report(
    truth_payload: Mapping[str, Any],
    source_by_icao: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    scored = scored_truth_rows(truth_payload)
    enriched: list[dict[str, Any]] = []
    for row in scored:
        out = dict(row)
        out["confidence_bin"] = confidence_bin(row.get("confidence"))
        out["horizon_bin"] = horizon_bin(row)
        out["source_name"] = source_name_for_city(row, source_by_icao)
        enriched.append(out)
    return {
        "overall": metric_block(enriched),
        "by_city": group_metrics(enriched, ["icao"], limit=100),
        "by_regime": group_metrics(enriched, ["heating_path", "brain_verdict"], limit=80),
        "by_horizon": group_metrics(enriched, ["horizon_bin"], limit=20),
        "by_confidence_bin": group_metrics(enriched, ["confidence_bin"], limit=20),
        "by_source": group_metrics(enriched, ["source_name"], limit=20),
        "best_signal_vs_last_signal": best_vs_last(enriched),
        "scored_rows": len(enriched),
        "bootstrap_only": len(enriched) < 100,
    }


def source_score(row: Mapping[str, Any], source_truth: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    grade = str(row.get("effective_brain_grade") or row.get("source_grade") or "C").upper()
    grade_points = {"A": 30, "B": 24, "C": 17, "D": 8, "F": 0}.get(grade, 14)
    fastest_age = safe_float(row.get("fastest_obs_age_min"))
    metar_age = safe_float(row.get("metar_age_min"))
    freshness_age = fastest_age if fastest_age is not None else metar_age
    if freshness_age is None:
        freshness_points = 8
    elif freshness_age <= 20:
        freshness_points = 20
    elif freshness_age <= 45:
        freshness_points = 14
    elif freshness_age <= 90:
        freshness_points = 8
    else:
        freshness_points = 2

    conflict_class = str(row.get("conflict_class") or row.get("source_conflict_class") or "unknown")
    issues = listify(row.get("issues")) + listify(row.get("source_flags"))
    hard_conflict = conflict_class == "hard_source_conflict" or "source_conflict" in issues
    conflict_count = sum(1 for issue in issues if "conflict" in issue)
    conflict_rate = min(1.0, conflict_count / 4.0)
    conflict_points = 0 if hard_conflict else max(0, 15 - conflict_count * 4)

    truth_scored = safe_int(source_truth.get("scored_rows"), 0)
    usable_hit_rate = safe_float(source_truth.get("usable_hit_rate"))
    mean_abs_error = safe_float(source_truth.get("mean_abs_bucket_error"))
    if truth_scored <= 0:
        truth_points = 8
        truth_note = "no_scored_source_truth_yet"
    elif truth_scored < MIN_SOURCE_TRUTH_ROWS:
        truth_points = 10
        truth_note = "bootstrap_source_truth"
    else:
        truth_points = int(round(20 * (usable_hit_rate or 0.0)))
        if mean_abs_error is not None:
            truth_points -= min(8, int(round(mean_abs_error * 2)))
        truth_note = "scored_source_truth"

    settlement_match = safe_float(row.get("current_settlement_match_rate"))
    if settlement_match is None:
        settlement_match = 1.0 if str(row.get("source_match_status") or "") == "match" else None
    settlement_points = 10 if settlement_match == 1.0 else 5 if settlement_match is not None else 4

    coverage_points = 10 if bool(row.get("canonical_present", True)) else 4
    fallback_frequency = 1.0 if "fallback" in "|".join(issues).lower() else 0.0
    fallback_points = 5 if fallback_frequency == 0 else 2
    operational_points = 10 if str(row.get("runtime_cycle_status") or "running") == "running" else 3

    score = max(
        0,
        min(
            100,
            grade_points
            + freshness_points
            + conflict_points
            + truth_points
            + settlement_points
            + coverage_points
            + fallback_points
            + operational_points,
        ),
    )
    return int(score), {
        "grade_points": grade_points,
        "freshness_points": freshness_points,
        "conflict_points": conflict_points,
        "truth_points": truth_points,
        "settlement_points": settlement_points,
        "coverage_points": coverage_points,
        "fallback_points": fallback_points,
        "operational_points": operational_points,
        "truth_note": truth_note,
        "conflict_rate": round(conflict_rate, 4),
        "freshness_age_min": freshness_age,
        "fallback_frequency": fallback_frequency,
        "source_truth_scored_rows": truth_scored,
        "source_truth_usable_hit_rate": usable_hit_rate,
        "source_truth_mean_abs_error": mean_abs_error,
    }


def build_source_scoring_table(
    source_response_payload: Mapping[str, Any],
    source_conflict_payload: Mapping[str, Any],
    source_truth_payload: Mapping[str, Any],
    settlement_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    conflict_by_icao = by_icao(source_conflict_payload)
    settlement_by_icao = by_icao(settlement_payload)
    source_truth_by_name = {str(row.get("source_name") or ""): row for row in rows(source_truth_payload)}
    out: list[dict[str, Any]] = []
    for row in rows(source_response_payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        conflict = conflict_by_icao.get(icao, {})
        settlement = settlement_by_icao.get(icao, {})
        merged = dict(row)
        merged.update({f"conflict_{k}": v for k, v in conflict.items()})
        source_name = str(conflict.get("primary_observed_source") or row.get("primary_observed_source") or "unknown")
        truth = source_truth_by_name.get(source_name, {})
        merged["source_match_status"] = settlement.get("source_match_status")
        score, components = source_score(merged, truth)
        grade = str(row.get("effective_brain_grade") or row.get("source_grade") or "C").upper()
        status = score_operational_status(
            score,
            scored_rows=int(components.get("source_truth_scored_rows") or 0),
            conflict_rate=float(components.get("conflict_rate") or 0.0),
            grade=grade,
            conflict_class=str(conflict.get("conflict_class") or row.get("source_conflict_class") or ""),
        )
        out.append(
            {
                "icao": icao,
                "city": row.get("city") or conflict.get("city"),
                "source_name": source_name,
                "source_role": conflict.get("source_role") or row.get("source_role"),
                "primary_source": source_name,
                "supporting_sources": conflict.get("backup_observed_sources") or row.get("backup_observed_sources") or [],
                "noisy_or_conflicting_sources": noisy_sources(row, conflict),
                "settlement_source": settlement.get("polymarket_resolution_family") or conflict.get("settlement_reference_source"),
                "effective_grade": grade,
                "source_conflict_class": conflict.get("conflict_class") or row.get("source_conflict_class"),
                "brain_gate_recommendation": conflict.get("brain_gate_recommendation") or row.get("brain_gate_recommendation"),
                "brain_gate_confidence_cap": conflict.get("brain_gate_confidence_cap") or row.get("brain_gate_confidence_cap"),
                "source_flags": row.get("source_flags"),
                "issues": row.get("issues"),
                "freshest_source": row.get("fastest_obs_source"),
                "freshest_age_min": components.get("freshness_age_min"),
                "metar_age_min": row.get("metar_age_min"),
                "wu_age_min": row.get("wu_age_min"),
                "reliability_score": score,
                "score_components": components,
                "operational_status": status,
                "bootstrap_only": int(components.get("source_truth_scored_rows") or 0) < MIN_SOURCE_TRUTH_ROWS,
                "read_only": True,
            }
        )
    out.sort(key=lambda item: (str(item.get("operational_status")), -int(item.get("reliability_score") or 0), str(item.get("icao"))))
    return out


def noisy_sources(source_row: Mapping[str, Any], conflict_row: Mapping[str, Any]) -> list[str]:
    flags = "|".join(listify(source_row.get("source_flags")) + listify(conflict_row.get("source_flags"))).lower()
    out: list[str] = []
    if "metar" in flags and ("stale_metar" in flags or "metar_duplicate" in flags):
        out.append("metar")
    if "wu" in flags and "conflict" in flags:
        out.append("wu")
    if "pws" in flags and ("stale" in flags or "conflict" in flags):
        out.append("pws")
    if "nowcast_conflict" in flags:
        out.append("nowcast")
    if "taf_conflict" in flags:
        out.append("taf")
    return sorted(set(out))


def tg_risk_for_city(
    icao: str,
    source_row: Mapping[str, Any],
    preflip_row: Mapping[str, Any],
    tg_row: Mapping[str, Any],
    calibration_row: Mapping[str, Any],
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    status = str(source_row.get("operational_status") or "")
    quality = str(calibration_row.get("quality") or "no_verified_rows")
    if status in {"blocked", "noisy", "experimental"}:
        reasons.append(f"source_status:{status}")
    if quality in {"needs_penalty_or_review", "bootstrap_only", "no_verified_rows"}:
        reasons.append(f"calibration:{quality}")
    if tg_row and str(tg_row.get("row_state") or "") != "telegram_ready":
        reasons.append(f"telegram_blocked:{tg_row.get('row_state')}")
    if preflip_row and str(preflip_row.get("entry_timing_state") or "") not in {"entry_window", ""}:
        reasons.append(f"timing:{preflip_row.get('entry_timing_state')}")
    if not reasons:
        return "low", []
    if any(reason.startswith(("source_status:blocked", "calibration:needs_penalty")) for reason in reasons):
        return "high", reasons
    if len(reasons) >= 2:
        return "medium", reasons
    return "watch", reasons


def build_city_trust_matrix(
    source_rows: Sequence[Mapping[str, Any]],
    calibration_by_icao: Mapping[str, Mapping[str, Any]],
    preflip_payload: Mapping[str, Any],
    tg_payload: Mapping[str, Any],
    weather_payload: Mapping[str, Any],
    heating_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    preflip_by_icao = by_icao(preflip_payload)
    tg_by_icao = by_icao(tg_payload)
    weather_by_icao = by_icao(weather_payload)
    heating_by_icao = by_icao(heating_payload)
    out: list[dict[str, Any]] = []
    for source in source_rows:
        icao = str(source.get("icao") or "").strip().upper()
        calibration = calibration_by_icao.get(icao, {})
        preflip = preflip_by_icao.get(icao, {})
        tg = tg_by_icao.get(icao, {})
        weather = weather_by_icao.get(icao, {})
        heating = heating_by_icao.get(icao, {})
        risk, risk_reasons = tg_risk_for_city(icao, source, preflip, tg, calibration)
        source_status = str(source.get("operational_status") or "experimental")
        calibration_quality_value = str(calibration.get("quality") or "no_verified_rows")
        if source_status == "trusted" and calibration_quality_value in {"calibration_safe", "needs_light_penalty"}:
            trust_level = "high"
        elif source_status in {"trusted", "conditional"} and calibration_quality_value != "needs_penalty_or_review":
            trust_level = "medium"
        elif source_status == "blocked":
            trust_level = "blocked"
        else:
            trust_level = "low_or_watch"
        out.append(
            {
                "icao": icao,
                "city": source.get("city"),
                "primary_source": source.get("primary_source"),
                "strong_supporting_sources": source.get("supporting_sources"),
                "noisy_conflicting_sources": source.get("noisy_or_conflicting_sources"),
                "current_trust_level": trust_level,
                "source_operational_status": source_status,
                "source_reliability_score": source.get("reliability_score"),
                "calibration_quality": calibration_quality_value,
                "calibration_rows": calibration.get("rows", 0),
                "mae": calibration.get("mae"),
                "bias": calibration.get("bias"),
                "usable_hit_rate": calibration.get("usable_hit_rate"),
                "telegram_candidate_risk": risk,
                "telegram_risk_reasons": risk_reasons,
                "main_issue": main_issue(source, calibration, tg, weather, heating),
                "confidence_policy": confidence_policy(source, calibration),
                "candidate_safety_rule": candidate_safety_rule(source, calibration, tg, preflip),
                "read_only": True,
            }
        )
    out.sort(key=lambda row: (str(row.get("telegram_candidate_risk")), str(row.get("icao"))))
    return out


def main_issue(
    source: Mapping[str, Any],
    calibration: Mapping[str, Any],
    tg: Mapping[str, Any],
    weather: Mapping[str, Any],
    heating: Mapping[str, Any],
) -> str:
    if source.get("operational_status") == "blocked":
        return f"source blocked/noisy: {source.get('source_conflict_class')}"
    if calibration.get("quality") == "needs_penalty_or_review":
        return f"calibration error: mae={calibration.get('mae')} bias={calibration.get('bias')}"
    if tg and tg.get("row_state") not in {None, "", "telegram_ready"}:
        return f"telegram gate: {tg.get('row_state')}"
    weather_verdict = str(weather.get("weather_trust_verdict") or "")
    if weather_verdict in {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}:
        return f"weather variables: {weather_verdict}"
    if heating and str(heating.get("early_signal_verdict") or "") in {"early_watch", "weather_core_watch"}:
        return f"heating path watch: {heating.get('early_signal_verdict')}"
    if calibration.get("quality") in {"bootstrap_only", "no_verified_rows"}:
        return "not enough verified calibration rows"
    return "no major issue in current evidence"


def confidence_policy(source: Mapping[str, Any], calibration: Mapping[str, Any]) -> str:
    status = str(source.get("operational_status") or "")
    quality = str(calibration.get("quality") or "no_verified_rows")
    cap = source.get("brain_gate_confidence_cap")
    if status == "blocked":
        return "cap confidence <=35 and force review/block until source repair closes"
    if quality == "needs_penalty_or_review":
        return "apply city/regime penalty and require multi-source confirmation before strong confidence"
    if status in {"noisy", "experimental"}:
        return f"cap confidence <= {cap or 50}; require confirmation and keep TG review-only"
    if quality in {"bootstrap_only", "no_verified_rows"}:
        return "cap strong confidence until verified city/regime sample grows"
    if quality == "needs_light_penalty":
        return "apply light city/regime penalty; no direct TG promotion from confidence alone"
    return "no extra penalty beyond existing weather-brain gates"


def candidate_safety_rule(
    source: Mapping[str, Any],
    calibration: Mapping[str, Any],
    tg: Mapping[str, Any],
    preflip: Mapping[str, Any],
) -> str:
    status = str(source.get("operational_status") or "")
    quality = str(calibration.get("quality") or "")
    if status == "blocked":
        return "block candidate"
    if status in {"noisy", "experimental"}:
        return "downgrade to review; require source confirmation"
    if quality == "needs_penalty_or_review":
        return "suppress TG unless calibration penalty still leaves strategy_core_ready"
    if tg and str(tg.get("row_state") or "") != "telegram_ready":
        return "keep review/blocked according to Telegram blocker board"
    if preflip and str(preflip.get("entry_timing_state") or "") != "entry_window":
        return "suppress TG outside useful entry window"
    return "candidate may pass only through existing strict TG gate"


def source_map_rows() -> list[dict[str, Any]]:
    return [
        {
            "source": "Weather Underground / WU daily history",
            "parser_or_adapter": "project_wu_history_confirm + city-specific probe/refresh scripts",
            "state_or_artifact": "thermal_core_paper_order_closeout, settlement/source audit rows",
            "forecast_truth_role": "settlement truth / official market resolution support",
            "downstream_outputs": "truth audit, paper simulator, supported closeout diagnostic, settlement verification",
        },
        {
            "source": "METAR airport observations",
            "parser_or_adapter": "forecast.project_airport_live / project_source_qc",
            "state_or_artifact": "runtime state, source_response_integrity_audit, weather_variable_impact_board",
            "forecast_truth_role": "live observational state and weather-variable conditioning",
            "downstream_outputs": "weather brain, source conflict board, Telegram candidate risk",
        },
        {
            "source": "PWS / nearby observations",
            "parser_or_adapter": "project_source_qc nearby/consensus handling",
            "state_or_artifact": "source QC state, source flags",
            "forecast_truth_role": "supporting or conflicting observation layer",
            "downstream_outputs": "source grade, conflict class, confidence cap",
        },
        {
            "source": "Forecast model / ensemble maxes",
            "parser_or_adapter": "forecast ensemble registry, build_data_snapshot, weather brain probability surface",
            "state_or_artifact": "weather_brain_decision_board, bucket_probability_core_board",
            "forecast_truth_role": "forecast target / probability surface",
            "downstream_outputs": "weather brain decision, pre-flip alert board, paper simulator",
        },
        {
            "source": "Nowcast / day_state / thermal movement",
            "parser_or_adapter": "thermal core boards and weather_core_watch_evidence_queue",
            "state_or_artifact": "heating_path_quality_board, source_response_integrity_audit",
            "forecast_truth_role": "intraday path and source conflict detection",
            "downstream_outputs": "early signal timing, P2 repairs, Telegram review blockers",
        },
        {
            "source": "Polymarket topology / settlement rules",
            "parser_or_adapter": "polymarket_settlement_source_audit, market scanners",
            "state_or_artifact": "polymarket_settlement_source_audit, settlement_adapter_board",
            "forecast_truth_role": "official market truth contract",
            "downstream_outputs": "paper simulator, closeout diagnostic, city settlement risk",
        },
    ]


def build_rules(calibration_report: Mapping[str, Any], source_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    blocked = [row.get("icao") for row in source_rows if row.get("operational_status") == "blocked"]
    noisy = [row.get("icao") for row in source_rows if row.get("operational_status") == "noisy"]
    experimental = [row.get("icao") for row in source_rows if row.get("operational_status") == "experimental"]
    city_penalty = [
        row.get("icao")
        for row in calibration_report.get("by_city", [])
        if isinstance(row, Mapping) and row.get("quality") == "needs_penalty_or_review"
    ]
    return {
        "confidence_correction_rules": [
            "Do not change core forecast logic in this phase; use rules as shadow/decision-support annotations only.",
            "If source operational_status=blocked: cap confidence <=35 and block TG candidate.",
            "If source operational_status=noisy/experimental: cap confidence to source gate cap or 50; require multi-source confirmation.",
            "If city/regime calibration quality=needs_penalty_or_review: apply review-only posture until verified sample improves.",
            "If confidence bin shows overconfidence wrong pattern: require runner-up distance and source confirmation before strong candidate.",
            "Freshness is not reliability: fresh source can still be noisy if conflict/bias history is bad.",
        ],
        "candidate_safety_rules": [
            "Suppress Telegram when source status is blocked, settlement mismatch exists, or market already moved.",
            "Downgrade to review when source is noisy/experimental, city calibration is bootstrap-only, or weather variables are fragile.",
            "Require confirmation when nowcast conflicts with forecast, TAF conflicts with observed state, or runner-up is too close.",
            "Block after-fact bucket-hold signals even if core probability is high.",
            "Never promote candidate solely because source score is high; strategy_core_ready and fresh entry window are still required.",
        ],
        "affected_icaos": {
            "source_blocked": sorted(str(item) for item in blocked if item),
            "source_noisy": sorted(str(item) for item in noisy if item),
            "source_experimental": sorted(str(item) for item in experimental if item),
            "city_penalty_candidates": sorted(str(item) for item in city_penalty if item),
        },
    }


def build_payload(
    *,
    truth_json: Path = TRUTH_AUDIT_JSON,
    decision_json: Path = DECISION_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    source_truth_json: Path = SOURCE_TRUTH_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    preflip_json: Path = PREFLIP_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    weather_variable_json: Path = WEATHER_VARIABLE_JSON,
    heating_json: Path = HEATING_JSON,
    probability_calibration_json: Path = PROBABILITY_CALIBRATION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_json)
    source_response_payload = read_json(source_response_json)
    source_conflict_payload = read_json(source_conflict_json)
    source_truth_payload = read_json(source_truth_json)
    settlement_payload = read_json(settlement_json)
    preflip_payload = read_json(preflip_json)
    tg_payload = read_json(tg_blocker_json)
    weather_payload = read_json(weather_variable_json)
    heating_payload = read_json(heating_json)
    probability_payload = read_json(probability_calibration_json)

    source_conflict_by_icao = by_icao(source_conflict_payload)
    calibration_report = build_forecast_calibration_report(truth_payload, source_conflict_by_icao)
    source_rows = build_source_scoring_table(
        source_response_payload,
        source_conflict_payload,
        source_truth_payload,
        settlement_payload,
    )
    calibration_by_icao = {str(row.get("icao") or ""): row for row in calibration_report.get("by_city", []) if isinstance(row, Mapping)}
    city_matrix = build_city_trust_matrix(
        source_rows,
        calibration_by_icao,
        preflip_payload,
        tg_payload,
        weather_payload,
        heating_payload,
    )
    rules = build_rules(calibration_report, source_rows)
    by_source_status = Counter(str(row.get("operational_status")) for row in source_rows)
    by_city_trust = Counter(str(row.get("current_trust_level")) for row in city_matrix)
    by_tg_risk = Counter(str(row.get("telegram_candidate_risk")) for row in city_matrix)
    prob_summary = summary(probability_payload)
    missing = []
    if calibration_report["scored_rows"] < 100:
        missing.append("forecast calibration is bootstrap-only: fewer than 100 scored weather-brain rows")
    if safe_int(prob_summary.get("scored_observations"), 0) <= 0:
        missing.append("probability calibration has no scored observations yet")
    if safe_int(summary(source_truth_payload).get("scored_rows"), 0) <= 0:
        missing.append("source truth scoreboard has no scored per-source history yet")

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_calibration_source_scoring_board",
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "executive_summary": {
            "forecast_scored_rows": calibration_report["scored_rows"],
            "forecast_bootstrap_only": calibration_report["bootstrap_only"],
            "overall_calibration_quality": calibration_report["overall"].get("quality"),
            "source_rows": len(source_rows),
            "by_source_operational_status": dict(by_source_status),
            "by_city_trust_level": dict(by_city_trust),
            "by_telegram_candidate_risk": dict(by_tg_risk),
            "probability_scored_observations": prob_summary.get("scored_observations"),
            "source_truth_scored_rows": summary(source_truth_payload).get("scored_rows"),
            "missing_data_or_uncertainty": missing,
        },
        "system_source_map": source_map_rows(),
        "forecast_calibration_report": calibration_report,
        "source_scoring_table": source_rows,
        "city_trust_matrix": city_matrix,
        "rules": rules,
        "safe_rollout_plan": [
            {"phase": "shadow_only", "allowed": "write boards and annotations only", "blocked": "core/trading/TG behavior changes"},
            {"phase": "preview", "allowed": "show confidence caps and source statuses in operator UI", "blocked": "automatic trade or TG promotion"},
            {"phase": "bounded_decision_support", "allowed": "use penalties as advisory gates after validation", "blocked": "live orders"},
            {"phase": "promotion_gates", "allowed": "consider integration only after 10/25/40 strict closes and source truth scored rows", "blocked": "bypassing go/no-go"},
        ],
        "missing_data_uncertainty": missing,
        "source_paths": {
            "truth_json": str(truth_json),
            "decision_json": str(decision_json),
            "source_response_json": str(source_response_json),
            "source_conflict_json": str(source_conflict_json),
            "source_truth_json": str(source_truth_json),
            "settlement_json": str(settlement_json),
            "preflip_json": str(preflip_json),
            "tg_blocker_json": str(tg_blocker_json),
            "weather_variable_json": str(weather_variable_json),
            "heating_json": str(heating_json),
            "probability_calibration_json": str(probability_calibration_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    ex = payload.get("executive_summary") if isinstance(payload.get("executive_summary"), Mapping) else {}
    cal = payload.get("forecast_calibration_report") if isinstance(payload.get("forecast_calibration_report"), Mapping) else {}
    overall = cal.get("overall") if isinstance(cal.get("overall"), Mapping) else {}
    rules = payload.get("rules") if isinstance(payload.get("rules"), Mapping) else {}
    lines = [
        "# Weather Brain Calibration + Source Scoring Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no core forecast changes, no trading logic changes, no Telegram sends, no live flags, no risk-limit changes.",
        "",
        "## Executive Summary",
        "",
        f"- Forecast scored rows: **{ex.get('forecast_scored_rows')}**",
        f"- Forecast calibration quality: **{ex.get('overall_calibration_quality')}**",
        f"- Source rows: **{ex.get('source_rows')}**",
        f"- Source statuses: `{ex.get('by_source_operational_status')}`",
        f"- City trust levels: `{ex.get('by_city_trust_level')}`",
        f"- Telegram risk: `{ex.get('by_telegram_candidate_risk')}`",
        f"- Missing / uncertainty: `{ex.get('missing_data_or_uncertainty')}`",
        "",
        "## Forecast Calibration Report",
        "",
        f"- MAE: **{overall.get('mae')}**",
        f"- RMSE: **{overall.get('rmse')}**",
        f"- Bias: **{overall.get('bias')}**",
        f"- Median abs error: **{overall.get('median_abs_error')}**",
        f"- Overforecast share: **{overall.get('overforecast_share')}**",
        f"- Underforecast share: **{overall.get('underforecast_share')}**",
        f"- Usable hit-rate: **{overall.get('usable_hit_rate')}**",
        "",
        "## Source Scoring Table",
        "",
        "| ICAO | Source | Score | Status | Grade | Conflict | Fresh age | Bootstrap |",
        "|---:|---|---:|---|---|---|---:|---|",
    ]
    for row in payload.get("source_scoring_table") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {icao} | {source} | {score} | {status} | {grade} | {conflict} | {age} | {boot} |".format(
                icao=row.get("icao"),
                source=row.get("source_name"),
                score=row.get("reliability_score"),
                status=row.get("operational_status"),
                grade=row.get("effective_grade"),
                conflict=row.get("source_conflict_class"),
                age=row.get("freshest_age_min"),
                boot=row.get("bootstrap_only"),
            )
        )
    lines.extend(
        [
            "",
            "## City Trust Matrix",
            "",
            "| ICAO | Trust | TG risk | Main issue | Confidence policy | Candidate safety |",
            "|---:|---|---|---|---|---|",
        ]
    )
    for row in payload.get("city_trust_matrix") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {icao} | {trust} | {risk} | {issue} | {policy} | {safety} |".format(
                icao=row.get("icao"),
                trust=row.get("current_trust_level"),
                risk=row.get("telegram_candidate_risk"),
                issue=row.get("main_issue"),
                policy=row.get("confidence_policy"),
                safety=row.get("candidate_safety_rule"),
            )
        )
    lines.extend(
        [
            "",
            "## Confidence Correction Rules",
            "",
            *[f"- {item}" for item in rules.get("confidence_correction_rules") or []],
            "",
            "## Candidate Safety Rules",
            "",
            *[f"- {item}" for item in rules.get("candidate_safety_rules") or []],
            "",
            "## Safe Rollout Plan",
            "",
        ]
    )
    for row in payload.get("safe_rollout_plan") or []:
        if isinstance(row, Mapping):
            lines.append(f"- **{row.get('phase')}**: allowed `{row.get('allowed')}`; blocked `{row.get('blocked')}`")
    return "\n".join(lines) + "\n"


def write_csv(path: Path, rows_out: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


SOURCE_FIELDS = [
    "icao",
    "city",
    "source_name",
    "effective_grade",
    "source_conflict_class",
    "freshest_age_min",
    "reliability_score",
    "operational_status",
    "bootstrap_only",
    "issues",
    "source_flags",
]

CITY_FIELDS = [
    "icao",
    "city",
    "primary_source",
    "current_trust_level",
    "source_operational_status",
    "source_reliability_score",
    "calibration_quality",
    "calibration_rows",
    "mae",
    "bias",
    "usable_hit_rate",
    "telegram_candidate_risk",
    "telegram_risk_reasons",
    "main_issue",
    "confidence_policy",
    "candidate_safety_rule",
]


def run_weather_brain_calibration_source_scoring_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    output_city_csv: Path = OUTPUT_CITY_CSV,
    output_source_csv: Path = OUTPUT_SOURCE_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_source_csv, [row for row in payload.get("source_scoring_table") or [] if isinstance(row, Mapping)], SOURCE_FIELDS)
    write_csv(output_city_csv, [row for row in payload.get("city_trust_matrix") or [] if isinstance(row, Mapping)], CITY_FIELDS)
    write_csv(output_csv, [row for row in payload.get("city_trust_matrix") or [] if isinstance(row, Mapping)], CITY_FIELDS)
    return payload


def main() -> None:
    payload = run_weather_brain_calibration_source_scoring_board()
    print(
        "weather_brain_calibration_source_scoring_board "
        f"{json.dumps(payload.get('executive_summary', {}), ensure_ascii=False, sort_keys=True)}"
    )


if __name__ == "__main__":
    main()
