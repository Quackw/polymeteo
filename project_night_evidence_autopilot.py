from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: autonomous shadow-only evidence autopilot for overnight checks.

This module consolidates already-safe diagnostic layers into a single nightly
pack. It writes reports, city memory, source latency summaries, and card/truth
QA. It never changes live truth, thresholds, settlement logic, alert routing,
Telegram commands, or trading execution.
"""

import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from market.project_market_evidence_factory import write_market_evidence_outputs
from forecast.project_model_blending_walkforward import build_model_blending_walkforward_outputs


NIGHTLY_DIR = Path("reports/nightly")

EVIDENCE_AUTOPILOT_SUMMARY_PATH = NIGHTLY_DIR / "evidence_autopilot_summary.md"
MARKET_EVIDENCE_DELTA_PATH = NIGHTLY_DIR / "market_evidence_delta.csv"
SETTLEMENT_CLOSEOUT_DELTA_PATH = NIGHTLY_DIR / "settlement_closeout_delta.csv"
ANOMALY_SWEEP_PATH = NIGHTLY_DIR / "anomaly_sweep.md"
MODEL_BLEND_WALKFORWARD_DELTA_PATH = NIGHTLY_DIR / "model_blend_walkforward_delta.md"

CITY_ERROR_MEMORY_PATH = NIGHTLY_DIR / "city_error_memory.md"
CITY_ERROR_MEMORY_CSV_PATH = NIGHTLY_DIR / "city_error_memory.csv"
CITY_ERROR_PATTERNS_PATH = NIGHTLY_DIR / "city_error_patterns.md"
CITY_CORRECTIVE_HINTS_PATH = NIGHTLY_DIR / "city_corrective_hints.csv"

SOURCE_LATENCY_RACE_PATH = NIGHTLY_DIR / "source_latency_race.md"
SOURCE_LATENCY_RACE_CSV_PATH = NIGHTLY_DIR / "source_latency_race.csv"
SOURCE_SPEED_PROFILE_PATH = NIGHTLY_DIR / "source_speed_profile.csv"
LATE_SOURCE_CASES_PATH = NIGHTLY_DIR / "late_source_cases.md"

CARD_TRUTH_QA_PATH = NIGHTLY_DIR / "card_truth_qa.md"
CARD_TRUTH_QA_CSV_PATH = NIGHTLY_DIR / "card_truth_qa.csv"

CITY_TRUST_CHANGES_PATH = NIGHTLY_DIR / "city_trust_changes.csv"
CITY_TRUST_STATE_PATH = NIGHTLY_DIR / "city_trust_state.json"
OPERATOR_MORNING_BRIEF_PATH = NIGHTLY_DIR / "operator_morning_brief.md"


def run_night_evidence_autopilot(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    """Run the full shadow-only overnight evidence pack."""

    root = repo_root or Path(".")
    now = utc_now()

    market_outputs = write_market_evidence_outputs(root)
    walkforward_outputs = build_model_blending_walkforward_outputs(root)

    signals = load_json_file(root / "runtime" / "polytrade_signals.json")
    source_rows = load_jsonl_rows(root / "data" / "source_verification.jsonl")
    market_rows = read_csv_rows(root / "reports" / "analysis" / "market_evidence_snapshot.csv")
    settlement_rows = read_csv_rows(root / "reports" / "analysis" / "settlement_evidence_ledger.csv")
    anomaly_rows = read_csv_rows(root / "reports" / "analysis" / "anomaly_guard_cases.csv")
    edge_rows = read_csv_rows(root / "reports" / "analysis" / "edge_score_city_ranking.csv")
    walkforward_score_rows = read_csv_rows(root / "reports" / "analysis" / "model_blending_walkforward_scorecard.csv")

    city_error_rows = build_city_error_memory_rows(source_rows)
    corrective_rows = [
        {
            "icao": row["icao"],
            "city": row["city"],
            "top_error_pattern": row["top_error_pattern"],
            "corrective_hint": row["corrective_hint"],
            "autopilot_use": "audit_hint_only",
        }
        for row in city_error_rows
    ]

    latency_rows = build_source_latency_rows(source_rows, signals)
    speed_profile_rows = summarize_source_speed_profile(latency_rows)
    late_cases = [row for row in latency_rows if (_safe_float(row.get("lag_minutes")) or 0.0) >= 60.0]

    card_qa_rows = build_card_truth_qa_rows(signals)
    city_trust_rows = build_city_trust_change_rows(signals, root / CITY_TRUST_STATE_PATH, now)

    write_csv(root / CITY_ERROR_MEMORY_CSV_PATH, city_error_rows)
    write_text(root / CITY_ERROR_MEMORY_PATH, render_city_error_memory(city_error_rows))
    write_text(root / CITY_ERROR_PATTERNS_PATH, render_city_error_patterns(city_error_rows))
    write_csv(root / CITY_CORRECTIVE_HINTS_PATH, corrective_rows)

    write_csv(root / SOURCE_LATENCY_RACE_CSV_PATH, latency_rows)
    write_csv(root / SOURCE_SPEED_PROFILE_PATH, speed_profile_rows)
    write_text(root / SOURCE_LATENCY_RACE_PATH, render_source_latency_race(speed_profile_rows))
    write_text(root / LATE_SOURCE_CASES_PATH, render_late_source_cases(late_cases))

    write_csv(root / CARD_TRUTH_QA_CSV_PATH, card_qa_rows)
    write_text(root / CARD_TRUTH_QA_PATH, render_card_truth_qa(card_qa_rows))
    write_csv(root / CITY_TRUST_CHANGES_PATH, city_trust_rows)

    write_csv(root / MARKET_EVIDENCE_DELTA_PATH, build_market_evidence_delta_rows(market_rows))
    write_csv(root / SETTLEMENT_CLOSEOUT_DELTA_PATH, build_settlement_closeout_delta_rows(settlement_rows))
    write_text(root / ANOMALY_SWEEP_PATH, render_anomaly_sweep(anomaly_rows))
    write_text(root / MODEL_BLEND_WALKFORWARD_DELTA_PATH, render_model_blend_delta(walkforward_score_rows))

    brief = render_operator_morning_brief(
        generated_at_utc=now,
        city_trust_rows=city_trust_rows,
        city_error_rows=city_error_rows,
        speed_profile_rows=speed_profile_rows,
        card_qa_rows=card_qa_rows,
        edge_rows=edge_rows,
        anomaly_rows=anomaly_rows,
        walkforward_score_rows=walkforward_score_rows,
    )
    write_text(root / OPERATOR_MORNING_BRIEF_PATH, brief)
    write_text(
        root / EVIDENCE_AUTOPILOT_SUMMARY_PATH,
        render_evidence_autopilot_summary(
            generated_at_utc=now,
            market_rows=market_rows,
            settlement_rows=settlement_rows,
            anomaly_rows=anomaly_rows,
            city_error_rows=city_error_rows,
            latency_rows=latency_rows,
            card_qa_rows=card_qa_rows,
            city_trust_rows=city_trust_rows,
        ),
    )

    return {
        "generated_at_utc": now,
        "market_outputs": {key: str(value) for key, value in market_outputs.items()},
        "walkforward_outputs": {key: str(value) for key, value in walkforward_outputs.items()},
        "nightly_outputs": {
            "summary": str(root / EVIDENCE_AUTOPILOT_SUMMARY_PATH),
            "operator_morning_brief": str(root / OPERATOR_MORNING_BRIEF_PATH),
            "city_error_memory": str(root / CITY_ERROR_MEMORY_PATH),
            "source_latency_race": str(root / SOURCE_LATENCY_RACE_PATH),
            "card_truth_qa": str(root / CARD_TRUTH_QA_PATH),
        },
        "counts": {
            "market_rows": len(market_rows),
            "settlement_rows": len(settlement_rows),
            "anomaly_rows": len(anomaly_rows),
            "city_error_rows": len(city_error_rows),
            "latency_rows": len(latency_rows),
            "card_qa_rows": len(card_qa_rows),
            "city_trust_rows": len(city_trust_rows),
        },
    }


def classify_error_pattern(row: Dict[str, Any]) -> str:
    flags = set(extract_flags(row.get("source_conflict_flags_at_issue") or row.get("conflict_flags_at_issue")))
    forecast = _safe_float(row.get("issued_forecast_max"))
    actual = _safe_float(row.get("actual_daymax"))
    error = _safe_float(row.get("tmax_absolute_error"))
    if error is None and forecast is not None and actual is not None:
        error = forecast - actual
    model_spread = _safe_float(row.get("model_spread_at_issue"))
    metar_age = _safe_float(row.get("metar_age_at_issue"))

    if bool(row.get("false_upside_after_closeout_flag")) or "forecast_above_daymax_after_peak" in flags:
        return "false_upside_after_closeout"
    if {"wu_metar_divergence", "taf_conflict", "pws_metar_divergence", "consensus_local_hotspot", "nowcast_conflict"} & flags:
        return "source_mismatch"
    if model_spread is not None and model_spread >= 2.5:
        return "model_spread_miss"
    if metar_age is not None and metar_age >= 45:
        return "stale_source_risk"
    if error is not None and error >= 1.0:
        return "overheat"
    if error is not None and error <= -1.0:
        return "underheat"
    return "normal_error_band"


def build_city_error_memory_rows(source_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in source_rows:
        icao = str(row.get("icao") or "")
        if icao:
            grouped[icao].append(row)

    memory_rows: List[Dict[str, Any]] = []
    for icao, rows in sorted(grouped.items()):
        pattern_counts = Counter(classify_error_pattern(row) for row in rows)
        top_pattern, top_count = pattern_counts.most_common(1)[0]
        errors = [_forecast_error(row) for row in rows]
        errors = [value for value in errors if value is not None]
        abs_errors = [abs(value) for value in errors]
        city_name = first_non_empty((row.get("city") or row.get("name") for row in rows), icao)
        memory_rows.append(
            {
                "icao": icao,
                "city": city_name,
                "sample_size": len(rows),
                "avg_forecast_error_c": fmt(avg(errors)),
                "avg_abs_forecast_error_c": fmt(avg(abs_errors)),
                "top_error_pattern": top_pattern,
                "top_error_count": top_count,
                "overheat_count": pattern_counts.get("overheat", 0),
                "underheat_count": pattern_counts.get("underheat", 0),
                "false_upside_count": pattern_counts.get("false_upside_after_closeout", 0),
                "source_mismatch_count": pattern_counts.get("source_mismatch", 0),
                "stale_source_count": pattern_counts.get("stale_source_risk", 0),
                "model_spread_miss_count": pattern_counts.get("model_spread_miss", 0),
                "corrective_hint": corrective_hint_for(icao, top_pattern, pattern_counts),
                "safe_use": safe_city_memory_use(top_pattern, len(rows)),
            }
        )
    return memory_rows


def corrective_hint_for(icao: str, top_pattern: str, counts: Counter[str]) -> str:
    if top_pattern == "false_upside_after_closeout":
        return "after peak, suppress upside narrative unless fresh observed max confirms it"
    if top_pattern == "source_mismatch":
        if icao == "EGLC":
            return "keep settlement-station proof first; do not trust breakout without closeout evidence"
        if icao == "LLBG":
            return "separate airport/local hotspot and sea-breeze cap before raising confidence"
        if icao == "LTFM":
            return "keep support noise shadow-only; require observed max path for stronger tone"
        return "require primary-source agreement before stronger confidence or card wording"
    if top_pattern == "model_spread_miss":
        return "cap confidence and show model spread only as support, not decision authority"
    if top_pattern == "stale_source_risk":
        return "downgrade freshness and avoid alert escalation until fresh observation returns"
    if top_pattern == "overheat":
        return "watch systematic overforecast; prefer upper-tail caution in similar regimes"
    if top_pattern == "underheat":
        return "watch systematic underforecast; check late warm-up and local heat retention"
    if counts.get("source_mismatch", 0) >= 2:
        return "monitor source agreement drift even if average error is small"
    return "keep as evidence; no policy change without repeated pattern"


def safe_city_memory_use(top_pattern: str, sample_size: int) -> str:
    if sample_size < 5:
        return "low_sample_shadow"
    if top_pattern in {"false_upside_after_closeout", "source_mismatch", "stale_source_risk"}:
        return "guardrail_hint_only"
    if top_pattern in {"overheat", "underheat", "model_spread_miss"}:
        return "shadow_calibration_hint"
    return "audit_memory_ok"


def build_source_latency_rows(source_rows: Sequence[Dict[str, Any]], signals_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for source_row in source_rows:
        icao = str(source_row.get("icao") or "")
        if not icao:
            continue
        issued_at = source_row.get("issued_at_utc") or ""
        source_qc = source_row.get("source_qc_snapshot") or {}
        candidates = [
            ("metar", source_row.get("metar_age_at_issue") if source_row.get("metar_age_at_issue") is not None else source_qc.get("metar_age_min")),
            ("wu", source_row.get("wu_age_at_issue") if source_row.get("wu_age_at_issue") is not None else source_qc.get("wu_age_min")),
            ("pws", source_row.get("pws_age_at_issue") if source_row.get("pws_age_at_issue") is not None else source_qc.get("pws_age_min")),
            ("forecast", source_qc.get("forecast_age_min")),
            ("model_cycle", source_qc.get("model_cycle_age_min")),
        ]
        for source_name, lag in candidates:
            lag_value = _safe_float(lag)
            if lag_value is None:
                continue
            rows.append(
                {
                    "icao": icao,
                    "city": source_row.get("city") or icao,
                    "source_name": source_name,
                    "lag_minutes": fmt(lag_value),
                    "observed_at_utc": issued_at,
                    "profile": classify_source_speed_profile(lag_value, 0.0),
                    "use": "latency_audit_only",
                }
            )

    generated_at = str(signals_payload.get("generated_at_utc") or "")
    generated_dt = parse_dt(generated_at)
    for city in signals_payload.get("cities") or []:
        if not isinstance(city, dict):
            continue
        icao = str(city.get("icao") or "")
        odds_time = city.get("odds_updated_at") or city.get("odds_last_checked_at")
        odds_dt = parse_dt(odds_time)
        if not icao or generated_dt is None or odds_dt is None:
            continue
        lag = max(0.0, (generated_dt - odds_dt).total_seconds() / 60.0)
        rows.append(
            {
                "icao": icao,
                "city": city.get("city") or city.get("name") or icao,
                "source_name": "polymarket_odds",
                "lag_minutes": fmt(lag),
                "observed_at_utc": odds_time,
                "profile": classify_source_speed_profile(lag, 0.0),
                "use": "latency_audit_only",
            }
        )

    rows.sort(key=lambda row: (str(row.get("icao")), str(row.get("source_name")), _safe_float(row.get("lag_minutes")) or 0.0))
    return rows


def classify_source_speed_profile(avg_lag_minutes: Optional[float], conflict_rate: float = 0.0) -> str:
    if avg_lag_minutes is None or not math.isfinite(avg_lag_minutes):
        return "unknown"
    if avg_lag_minutes <= 10.0:
        return "noisy_fast" if conflict_rate >= 0.25 else "fast_primary"
    if avg_lag_minutes <= 35.0:
        return "stable_but_late"
    if avg_lag_minutes <= 60.0:
        return "late_watch"
    return "stale_risk"


def summarize_source_speed_profile(latency_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in latency_rows:
        key = (str(row.get("icao") or ""), str(row.get("source_name") or ""))
        if key[0] and key[1]:
            groups[key].append(row)

    profile_rows: List[Dict[str, Any]] = []
    for (icao, source_name), rows in sorted(groups.items()):
        lags = [_safe_float(row.get("lag_minutes")) for row in rows]
        lags = [value for value in lags if value is not None]
        avg_lag = avg(lags)
        max_lag = max(lags) if lags else None
        late_count = len([value for value in lags if value >= 60.0])
        city = first_non_empty((row.get("city") for row in rows), icao)
        profile_rows.append(
            {
                "icao": icao,
                "city": city,
                "source_name": source_name,
                "sample_size": len(lags),
                "avg_lag_minutes": fmt(avg_lag),
                "max_lag_minutes": fmt(max_lag),
                "late_case_count": late_count,
                "speed_profile": classify_source_speed_profile(avg_lag, 0.0),
                "operator_note": source_latency_note(source_name, avg_lag, late_count),
            }
        )
    return profile_rows


def source_latency_note(source_name: str, avg_lag: Optional[float], late_count: int) -> str:
    if avg_lag is None:
        return "no usable latency sample"
    if late_count:
        return "watch; stale cases exist"
    if avg_lag <= 10:
        return "fast enough for hot-market evidence"
    if avg_lag <= 35:
        return "usable but not fastest source"
    return "late; use as support or audit only"


def build_card_truth_qa_rows(signals_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for city in signals_payload.get("cities") or []:
        if not isinstance(city, dict):
            continue
        icao = str(city.get("icao") or "")
        if not icao:
            continue
        confidence = _safe_float(city.get("confidence")) or 0.0
        settlement = str(city.get("settlement_truth_check") or "").lower()
        truth_contract = str(city.get("temperature_truth_contract_status") or "").lower()
        model_agreement = str(city.get("model_agreement") or "").lower()
        odds_status = str(city.get("odds_status") or "")
        qa_flags: List[Tuple[str, str, str]] = []

        if settlement in {"watch", "pending"} and confidence > 65.0:
            qa_flags.append(("medium", "confidence_too_high_for_settlement_watch", "cap confidence tone until settlement evidence improves"))
        if settlement in {"fail", "blocked", "mismatch"} and confidence > 50.0:
            qa_flags.append(("high", "blocked_truth_not_cautious_enough", "force cautious wording; do not promote support layers"))
        if any(token in truth_contract for token in ["blocked", "divergence", "mismatch"]) and confidence > 55.0:
            qa_flags.append(("high", "truth_contract_conflict_vs_confidence", "truth contract must dominate card tone"))
        if "divergence" in model_agreement and confidence > 65.0:
            qa_flags.append(("medium", "model_divergence_confidence_risk", "lower model-based confidence wording"))
        if odds_status and odds_status != "live_quotes":
            qa_flags.append(("low", "odds_stale_or_missing", "show odds as degraded context only"))

        if not qa_flags:
            qa_flags.append(("low", "no_material_card_truth_issue", "keep current wording"))

        for severity, flag, recommendation in qa_flags:
            rows.append(
                {
                    "icao": icao,
                    "city": city.get("city") or city.get("name") or icao,
                    "severity": severity,
                    "qa_flag": flag,
                    "confidence": fmt(confidence),
                    "settlement_truth_check": city.get("settlement_truth_check") or "",
                    "truth_contract_status": city.get("temperature_truth_contract_status") or "",
                    "model_agreement": city.get("model_agreement") or "",
                    "odds_status": odds_status,
                    "recommendation": recommendation,
                }
            )
    rows.sort(key=lambda row: (severity_rank(row.get("severity")), str(row.get("icao")), str(row.get("qa_flag"))))
    return rows


def city_trust_label(city: Dict[str, Any]) -> str:
    settlement = str(city.get("settlement_truth_check") or "").lower()
    truth_contract = str(city.get("temperature_truth_contract_status") or "").lower()
    preview = str(city.get("preview_status") or "").lower()
    odds_status = str(city.get("odds_status") or "").lower()
    confidence = _safe_float(city.get("confidence")) or 0.0

    if settlement in {"fail", "blocked", "mismatch"} or any(token in truth_contract for token in ["blocked", "mismatch"]):
        return "gated"
    if settlement in {"watch", "pending"}:
        return "watch"
    if preview == "blocked":
        return "shadow_only"
    if settlement == "pass" and odds_status == "live_quotes" and confidence >= 60.0:
        return "ready_observe"
    if settlement == "pass":
        return "support_ok"
    return "shadow_only"


def build_city_trust_change_rows(signals_payload: Dict[str, Any], state_path: Path, generated_at_utc: str) -> List[Dict[str, Any]]:
    previous = load_json_file(state_path)
    previous_cities = previous.get("cities") if isinstance(previous.get("cities"), dict) else {}
    current_state: Dict[str, Dict[str, Any]] = {}
    rows: List[Dict[str, Any]] = []

    for city in signals_payload.get("cities") or []:
        if not isinstance(city, dict):
            continue
        icao = str(city.get("icao") or "")
        if not icao:
            continue
        label = city_trust_label(city)
        old_label = str((previous_cities.get(icao) or {}).get("trust_label") or "")
        changed = bool(old_label and old_label != label)
        reason = trust_label_reason(city, label)
        current_state[icao] = {
            "city": city.get("city") or city.get("name") or icao,
            "trust_label": label,
            "reason": reason,
            "updated_at_utc": generated_at_utc,
        }
        rows.append(
            {
                "icao": icao,
                "city": city.get("city") or city.get("name") or icao,
                "previous_trust_label": old_label or "baseline_created",
                "current_trust_label": label,
                "changed": str(changed).lower(),
                "reason": reason,
            }
        )

    state = {"generated_at_utc": generated_at_utc, "cities": current_state}
    write_text(state_path, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    rows.sort(key=lambda row: (str(row.get("current_trust_label")), str(row.get("icao"))))
    return rows


def trust_label_reason(city: Dict[str, Any], label: str) -> str:
    if label == "gated":
        return "settlement/truth contract is not safe enough"
    if label == "watch":
        return "settlement evidence is still watch/pending"
    if label == "shadow_only":
        return "preview or maturity gate keeps city out of active use"
    if label == "ready_observe":
        return "settlement pass with live odds and workable confidence"
    if label == "support_ok":
        return "settlement pass but needs operator caution"
    return "insufficient explicit evidence"


def build_market_evidence_delta_rows(market_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in market_rows:
        rows.append(
            {
                "icao": row.get("icao") or "",
                "city": row.get("city") or row.get("icao") or "",
                "snapshot_phase": row.get("snapshot_phase") or "",
                "contract_label": row.get("contract_label") or "",
                "market_prob": row.get("market_prob") or "",
                "our_prob": row.get("our_prob") or "",
                "edge_fraction": row.get("edge_fraction") or "",
                "edge_direction": row.get("edge_direction") or "",
                "odds_status": row.get("odds_status") or "",
                "settlement_truth_check": row.get("settlement_truth_check") or "",
                "evidence_use": row.get("evidence_use") or "",
            }
        )
    return rows


def build_settlement_closeout_delta_rows(settlement_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for row in settlement_rows:
        key = (str(row.get("icao") or ""), str(row.get("date_local") or ""))
        if not key[0] or not key[1]:
            continue
        previous = latest.get(key)
        if previous is None or str(row.get("issued_at_utc") or "") >= str(previous.get("issued_at_utc") or ""):
            latest[key] = row
    output: List[Dict[str, Any]] = []
    for row in latest.values():
        output.append(
            {
                "date_local": row.get("date_local") or "",
                "icao": row.get("icao") or "",
                "issued_at_utc": row.get("issued_at_utc") or "",
                "issued_display_tmax": row.get("issued_display_tmax") or "",
                "actual_daymax": row.get("actual_daymax") or "",
                "delta_issued_minus_actual": row.get("delta_issued_minus_actual") or "",
                "reconstruction_match": row.get("reconstruction_match") or "",
                "settlement_use": row.get("settlement_use") or "",
            }
        )
    output.sort(key=lambda row: (str(row.get("date_local")), str(row.get("icao"))))
    return output


def render_city_error_memory(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# City Error Memory",
        "",
        "Status: nightly shadow memory. It explains repeated error modes; it does not retune forecasts automatically.",
        "",
    ]
    for row in rows:
        lines.append(
            f"- {row['icao']}: top={row['top_error_pattern']} ({row['top_error_count']}/{row['sample_size']}), "
            f"avg_abs_error={row['avg_abs_forecast_error_c']}C -> {row['corrective_hint']}"
        )
    return "\n".join(lines) + "\n"


def render_city_error_patterns(rows: Sequence[Dict[str, Any]]) -> str:
    totals = Counter(str(row.get("top_error_pattern") or "") for row in rows)
    lines = [
        "# City Error Patterns",
        "",
        "Dominant pattern count across cities:",
        "",
    ]
    for pattern, count in totals.most_common():
        lines.append(f"- {pattern}: {count}")
    lines.extend(
        [
            "",
            "Rule: repeated patterns become review prompts, not automatic model changes.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_source_latency_race(rows: Sequence[Dict[str, Any]]) -> str:
    fastest = [row for row in rows if row.get("speed_profile") == "fast_primary"]
    stale = [row for row in rows if row.get("speed_profile") == "stale_risk"]
    lines = [
        "# Source Latency Race",
        "",
        "Status: source-speed audit only.",
        "",
        f"- Fast primary rows: {len(fastest)}",
        f"- Stale-risk rows: {len(stale)}",
        "",
        "Slowest current/source samples:",
        "",
    ]
    for row in sorted(rows, key=lambda item: _safe_float(item.get("avg_lag_minutes")) or -1.0, reverse=True)[:10]:
        lines.append(
            f"- {row['icao']} {row['source_name']}: avg {row['avg_lag_minutes']}m, max {row['max_lag_minutes']}m -> {row['speed_profile']}"
        )
    return "\n".join(lines) + "\n"


def render_late_source_cases(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Late Source Cases",
        "",
        "Cases with source lag >= 60 minutes.",
        "",
    ]
    if not rows:
        lines.append("- no late source cases found in available evidence")
    for row in rows[-50:]:
        lines.append(
            f"- {row.get('icao')} {row.get('source_name')}: {row.get('lag_minutes')}m at {row.get('observed_at_utc')}"
        )
    return "\n".join(lines) + "\n"


def render_card_truth_qa(rows: Sequence[Dict[str, Any]]) -> str:
    issues = [row for row in rows if row.get("qa_flag") != "no_material_card_truth_issue"]
    high = [row for row in issues if row.get("severity") == "high"]
    lines = [
        "# Card Truth QA",
        "",
        "Status: wording and confidence audit only.",
        "",
        f"- Material QA issues: {len(issues)}",
        f"- High severity issues: {len(high)}",
        "",
    ]
    if not issues:
        lines.append("No material card/truth contradiction found in the current runtime snapshot.")
    else:
        lines.append("Top issues:")
        lines.append("")
        for row in issues[:12]:
            lines.append(
                f"- {row['icao']}: {row['qa_flag']} ({row['severity']}) -> {row['recommendation']}"
            )
    return "\n".join(lines) + "\n"


def render_anomaly_sweep(rows: Sequence[Dict[str, Any]]) -> str:
    high = [row for row in rows if row.get("severity") == "high"]
    by_type = Counter(str(row.get("anomaly_type") or row.get("type") or "") for row in rows)
    lines = [
        "# Anomaly Sweep",
        "",
        f"- Anomaly rows: {len(rows)}",
        f"- High severity rows: {len(high)}",
        "",
    ]
    for anomaly_type, count in by_type.most_common(8):
        lines.append(f"- {anomaly_type or 'unknown'}: {count}")
    lines.append("")
    lines.append("Rule: anomalies block actionability; they do not rewrite truth.")
    return "\n".join(lines) + "\n"


def render_model_blend_delta(score_rows: Sequence[Dict[str, Any]]) -> str:
    overall = next((row for row in score_rows if row.get("segment") == "all"), {})
    return "\n".join(
        [
            "# Model Blend Walk-Forward Delta",
            "",
            "Status: shadow-only model evidence.",
            "",
            f"- Matched city-days: {overall.get('sample_size', 0)}",
            f"- Blend MAE: {overall.get('blend_mae_c', '')}C",
            f"- Runtime forecast MAE: {overall.get('runtime_forecast_mae_c', '')}C",
            f"- Gain vs model avg: {overall.get('blend_gain_vs_model_avg_mae_c', '')}C",
            f"- Gain vs runtime forecast: {overall.get('blend_gain_vs_runtime_forecast_mae_c', '')}C",
            "",
            "Verdict: keep blend as shadow/support until it beats runtime forecast with a stable margin.",
        ]
    ) + "\n"


def render_operator_morning_brief(
    *,
    generated_at_utc: str,
    city_trust_rows: Sequence[Dict[str, Any]],
    city_error_rows: Sequence[Dict[str, Any]],
    speed_profile_rows: Sequence[Dict[str, Any]],
    card_qa_rows: Sequence[Dict[str, Any]],
    edge_rows: Sequence[Dict[str, Any]],
    anomaly_rows: Sequence[Dict[str, Any]],
    walkforward_score_rows: Sequence[Dict[str, Any]],
) -> str:
    trust_counts = Counter(str(row.get("current_trust_label") or "") for row in city_trust_rows)
    qa_issues = [row for row in card_qa_rows if row.get("qa_flag") != "no_material_card_truth_issue"]
    high_edges = [row for row in edge_rows if str(row.get("operator_bucket") or "").startswith("high_potential")]
    stale_sources = [row for row in speed_profile_rows if row.get("speed_profile") == "stale_risk"]
    blend_overall = next((row for row in walkforward_score_rows if row.get("segment") == "all"), {})

    lines = [
        "# Operator Morning Brief",
        "",
        f"Generated: {generated_at_utc}",
        "",
        "Stage: **evidence-building / pre-monetization**.",
        "",
        "What improved overnight:",
        "",
        f"- Market evidence, settlement evidence, anomaly guard, blend walk-forward, city error memory, source latency race, and card QA were refreshed.",
        f"- Current trust split: {format_counts(trust_counts)}.",
        f"- High-potential market-review rows: {len(high_edges)}; these are manual review only, not auto-trades.",
        "",
        "Main blockers:",
        "",
        f"- Card/truth QA material issues: {len(qa_issues)}.",
        f"- Stale-risk source profiles: {len(stale_sources)}.",
        f"- Anomaly rows in evidence: {len(anomaly_rows)}.",
        f"- Blend walk-forward gain vs runtime forecast: {blend_overall.get('blend_gain_vs_runtime_forecast_mae_c', '')}C.",
        "",
        "Operational recommendation:",
        "",
        "- Keep live max, settlement truth, thresholds, and market-confirmed alerts unchanged.",
        "- Use the new nightly artifacts to choose narrow fixes: source lag, card tone, city-specific error memory, and settlement blockers.",
    ]
    return "\n".join(lines) + "\n"


def render_evidence_autopilot_summary(
    *,
    generated_at_utc: str,
    market_rows: Sequence[Dict[str, Any]],
    settlement_rows: Sequence[Dict[str, Any]],
    anomaly_rows: Sequence[Dict[str, Any]],
    city_error_rows: Sequence[Dict[str, Any]],
    latency_rows: Sequence[Dict[str, Any]],
    card_qa_rows: Sequence[Dict[str, Any]],
    city_trust_rows: Sequence[Dict[str, Any]],
) -> str:
    material_qa = [row for row in card_qa_rows if row.get("qa_flag") != "no_material_card_truth_issue"]
    return "\n".join(
        [
            "# Night Evidence Autopilot Summary",
            "",
            f"Generated: {generated_at_utc}",
            "",
            "Scope: shadow/nightly/operator evidence only.",
            "",
            f"- Market snapshot rows: {len(market_rows)}",
            f"- Settlement rows: {len(settlement_rows)}",
            f"- Anomaly rows: {len(anomaly_rows)}",
            f"- City error memory rows: {len(city_error_rows)}",
            f"- Source latency samples: {len(latency_rows)}",
            f"- Card QA rows: {len(card_qa_rows)}",
            f"- Material Card QA issues: {len(material_qa)}",
            f"- City trust rows: {len(city_trust_rows)}",
            "",
            "Safety:",
            "",
            "- Live runtime unchanged.",
            "- Settlement truth unchanged.",
            "- Alerts and thresholds unchanged.",
            "- Telegram routing unchanged.",
            "- No automatic execution.",
        ]
    ) + "\n"


def _forecast_error(row: Dict[str, Any]) -> Optional[float]:
    forecast = _safe_float(row.get("issued_forecast_max"))
    actual = _safe_float(row.get("actual_daymax"))
    if forecast is not None and actual is not None:
        return forecast - actual
    error = _safe_float(row.get("tmax_absolute_error"))
    return error


def extract_flags(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if isinstance(value, str):
        if "|" in value:
            return [part for part in value.split("|") if part]
        if "," in value:
            return [part.strip() for part in value.split(",") if part.strip()]
        return [value] if value else []
    return []


def severity_rank(value: Any) -> int:
    return {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(str(value), 4)


def avg(values: Sequence[float]) -> Optional[float]:
    clean = [value for value in values if value is not None and math.isfinite(value)]
    if not clean:
        return None
    return sum(clean) / len(clean)


def first_non_empty(values: Iterable[Any], fallback: str) -> str:
    for value in values:
        if value not in {None, ""}:
            return str(value)
    return fallback


def format_counts(counts: Counter[str]) -> str:
    if not counts:
        return "none"
    return ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))


def _safe_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def fmt(value: Any, digits: int = 2) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return ""
    return f"{parsed:.{digits}f}"


def parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value)
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json_file(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def load_jsonl_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def read_csv_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        if fieldnames:
            writer.writeheader()
            for row in rows:
                writer.writerow(row)


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    result = run_night_evidence_autopilot(Path("."))
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
