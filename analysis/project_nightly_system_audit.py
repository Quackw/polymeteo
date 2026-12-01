from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: Nightly system audit for latency, truth divergence, support-noise, and alert timing.
"""

import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from forecast.project_historical_hint import build_historical_hint_rows
from analysis.project_market_repricing import analyze_local_day, load_backtest_rows, parse_utc
from forecast.project_model_signal import build_model_signal_rows
from forecast.project_range_hint import build_range_hint_rows
from evidence.project_source_reliability import (
    build_odds_reliability_rows,
    build_settlement_verification_rows,
)


FOCUS_ICAOS = ("LTFM", "EGLC", "EHAM", "ZSPD", "LEMD", "EPWA", "RJTT")
SEVERITY_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}
RECOMMENDATION_ORDER = {
    "do not touch": 0,
    "monitor": 1,
    "shadow": 2,
    "gate": 3,
    "fix next": 4,
}
PENDING_ALERT_STATES = {
    "pending_settlement_confirmation",
}
CONFIRMED_ALERT_STATES = {
    "market_confirmed",
    "market_confirmed_max",
}
MEANINGFUL_TRUTH_STATES = {
    "direct_observation",
    "wu_source_open_day",
    "wu_source_finalized",
    "source_divergence",
}
NOISY_SUPPORT_FLAGS = {
    "consensus_sparse_support",
    "consensus_mixed",
    "forecast_above_daymax_after_peak",
    "nowcast_conflict",
    "pws_metar_divergence",
    "wu_metar_divergence",
    "local_bias_detected",
    "consensus_local_bias_detected",
    "consensus_local_hotspot",
}


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _minutes_between(start: Optional[datetime], end: Optional[datetime]) -> Optional[float]:
    if start is None or end is None:
        return None
    return round((end - start).total_seconds() / 60.0, 1)


def _iso_or_blank(value: Optional[datetime]) -> str:
    if value is None:
        return ""
    return value.isoformat(timespec="seconds")


def _latest_verification_by_city(rows: Sequence[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    grouped: Dict[str, List[Dict[str, object]]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip()
        if not icao:
            continue
        grouped.setdefault(icao, []).append(row)

    latest: Dict[str, Dict[str, object]] = {}
    for icao, scoped in grouped.items():
        scoped.sort(
            key=lambda row: (
                str(row.get("date_local") or ""),
                1 if str(row.get("row_id") or "").startswith("live:") else 0,
                str(row.get("issued_at_utc") or ""),
            )
        )
        latest[icao] = scoped[-1]
    return latest


def _index_by_icao(rows: Iterable[Dict[str, object]], *, key_field: str = "icao") -> Dict[str, Dict[str, object]]:
    index: Dict[str, Dict[str, object]] = {}
    for row in rows:
        icao = str(row.get(key_field) or "").strip()
        if not icao:
            continue
        index[icao] = dict(row)
    return index


def _index_city_maturity(rows: Iterable[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    index: Dict[str, Dict[str, object]] = {}
    for row in rows:
        if str(row.get("scope") or "") != "city_evidence":
            continue
        icao = str(row.get("name") or "").strip()
        if not icao:
            continue
        index[icao] = dict(row)
    return index


def _timeline_state(row: Dict[str, object]) -> Dict[str, object]:
    observed = row.get("observed") or {}
    signals = row.get("signals") or {}
    last_signal = signals.get("last_signal") or {}
    return {
        "timestamp": parse_utc(row.get("timestamp_utc")),
        "truth_status": str(
            observed.get("temperature_truth_status")
            or last_signal.get("temperature_truth_status")
            or ""
        ),
        "decision_ladder": str(
            observed.get("temperature_decision_ladder")
            or last_signal.get("temperature_decision_ladder")
            or ""
        ),
        "alert_status": str(last_signal.get("temperature_alert_status") or ""),
        "divergence_status": str(
            observed.get("temperature_source_divergence_status")
            or last_signal.get("temperature_source_divergence_status")
            or ""
        ),
        "market_reference_status": str(
            observed.get("market_reference_status")
            or last_signal.get("market_reference_status")
            or ""
        ),
        "pre_alert_state": str(signals.get("pre_alert_state") or last_signal.get("pre_alert_state") or "none"),
        "hot_alert_state": str(signals.get("hot_alert_state") or last_signal.get("hot_alert_state") or "idle"),
    }


def _find_first_truth_shift(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    if not states:
        return None
    initial = states[0]
    initial_truth = str(initial.get("truth_status") or "")
    initial_divergence = str(initial.get("divergence_status") or "")
    initial_market_reference = str(initial.get("market_reference_status") or "")

    if initial_truth in MEANINGFUL_TRUTH_STATES:
        return initial.get("timestamp")  # type: ignore[return-value]

    for state in states[1:]:
        truth_status = str(state.get("truth_status") or "")
        divergence_status = str(state.get("divergence_status") or "")
        market_reference_status = str(state.get("market_reference_status") or "")
        if truth_status and truth_status != initial_truth and truth_status != "proxy_only_open_day":
            return state.get("timestamp")  # type: ignore[return-value]
        if divergence_status and divergence_status != initial_divergence and divergence_status != "aligned":
            return state.get("timestamp")  # type: ignore[return-value]
        if (
            market_reference_status
            and market_reference_status != initial_market_reference
            and market_reference_status != "observed_day_max"
        ):
            return state.get("timestamp")  # type: ignore[return-value]

    if getattr(analysis, "fact_obvious_at", None) is not None:
        return analysis.fact_obvious_at
    return states[0].get("timestamp")  # type: ignore[return-value]


def _find_first_detection(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    candidates: List[datetime] = []
    if getattr(analysis, "first_signal_aligned_at", None) is not None:
        candidates.append(analysis.first_signal_aligned_at)

    if states:
        initial_decision = str(states[0].get("decision_ladder") or "")
        initial_alert = str(states[0].get("alert_status") or "")
        if initial_decision in {"confirmed", "market_confirmed", "blocked_by_source_mismatch"}:
            ts = states[0].get("timestamp")
            if isinstance(ts, datetime):
                candidates.append(ts)
        for state in states[1:]:
            if str(state.get("decision_ladder") or "") != initial_decision:
                ts = state.get("timestamp")
                if isinstance(ts, datetime):
                    candidates.append(ts)
                break
            if str(state.get("alert_status") or "") != initial_alert:
                ts = state.get("timestamp")
                if isinstance(ts, datetime):
                    candidates.append(ts)
                break

    return min(candidates) if candidates else None


def _find_first_prealert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if str(state.get("pre_alert_state") or "none") != "none":
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def _find_first_pending_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if str(state.get("alert_status") or "") in PENDING_ALERT_STATES:
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def _find_first_confirmed_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
    for state in states:
        if str(state.get("alert_status") or "") in CONFIRMED_ALERT_STATES:
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                return ts
    return None


def classify_latency_issue(
    *,
    lag_to_detection_min: Optional[float],
    lag_to_alert_min: Optional[float],
    has_truth_shift: bool,
    has_detection: bool,
    has_alert: bool,
    hot_tier: str,
    focus_case: bool,
) -> Tuple[str, str, str]:
    if not has_truth_shift:
        return "low", "do not touch", "no_truth_shift_seen"
    if not has_detection:
        severity = "critical" if focus_case or hot_tier in {"hot", "warm"} else "high"
        return severity, "fix next", "detection_missing"
    if not has_alert:
        severity = "high" if focus_case or hot_tier in {"hot", "warm"} else "medium"
        recommendation = "fix next" if focus_case else "monitor"
        return severity, recommendation, "alert_missing"

    lag_detection = lag_to_detection_min or 0.0
    lag_alert = lag_to_alert_min or 0.0
    worst_lag = max(lag_detection, lag_alert)
    if lag_alert < -30.0:
        return "medium", "monitor", "alert_ran_early"
    if worst_lag >= 90.0:
        return "critical", "fix next", "severe_lag"
    if worst_lag >= 45.0:
        return "high", "fix next", "late_signal"
    if worst_lag >= 15.0:
        recommendation = "gate" if focus_case or hot_tier in {"hot", "warm"} else "monitor"
        return "medium", recommendation, "moderate_lag"
    if lag_alert <= 0.0:
        return "low", "do not touch", "early_or_on_time"
    return "low", "monitor", "minor_lag"


def classify_divergence_issue(
    *,
    settlement_state: str,
    divergence_status: str,
    divergence_c: Optional[float],
    truth_status: str,
    focus_case: bool,
) -> Tuple[str, str, str]:
    magnitude = abs(divergence_c or 0.0)
    if settlement_state == "mismatch_detected" or truth_status == "blocked_by_source_mismatch":
        if magnitude >= 2.0 or divergence_status in {"proxy_above_settlement", "settlement_above_proxy"}:
            return "critical", "gate", "active_truth_mismatch"
        return "high", "gate", "truth_mismatch"
    if settlement_state == "stale_day":
        return "high", "fix next", "stale_settlement_day"
    if settlement_state == "needs_verification":
        severity = "high" if focus_case else "medium"
        recommendation = "shadow" if focus_case else "monitor"
        return severity, recommendation, "settlement_unverified"
    if settlement_state == "verified_open_day":
        return "medium", "gate", "open_day_not_finalized"
    if divergence_status not in {"", "aligned"}:
        severity = "high" if magnitude >= 1.0 else "medium"
        return severity, "gate", "divergence_watch"
    return "low", "do not touch", "aligned_truth"


def classify_support_noise(
    *,
    model_agreement: str,
    range_state: str,
    truth_status: str,
    historical_quality: str,
    historical_relation: str,
    historical_show_in_card: bool,
    conflict_flags: Sequence[str],
    stale_flags: Sequence[str],
    maturity_label: str,
    odds_status: str,
    focus_case: bool,
) -> Tuple[int, str, str, str]:
    score = 0
    reasons: List[str] = []
    shadow_only = True

    if model_agreement == "notable_divergence":
        score += 2
        reasons.append("model_divergence")
    elif model_agreement == "slight_divergence":
        score += 1
        reasons.append("model_spread")

    if range_state in {"soft_rise", "weak_lift"} and truth_status in {
        "display_only",
        "pending_confirmation",
        "blocked_by_source_mismatch",
    }:
        score += 2
        reasons.append("range_hint_vs_truth")

    if historical_quality == "insufficient":
        score += 1
        reasons.append("thin_history")
    if historical_relation == "conflicts":
        score += 2
        reasons.append("history_conflicts_live")
    if historical_show_in_card:
        shadow_only = False

    noisy_conflicts = [flag for flag in conflict_flags if flag in NOISY_SUPPORT_FLAGS]
    if noisy_conflicts:
        score += min(2, len(noisy_conflicts))
        reasons.append("support_conflicts")
    if stale_flags:
        score += 1
        reasons.append("stale_support")
    if maturity_label in {"needs verification", "backfill-only"}:
        score += 1
        reasons.append("immature_support")
    if odds_status in {"cached_context_only", "fetch_failed"}:
        score += 1
        reasons.append("odds_context_only")

    if score >= 6:
        severity = "high" if shadow_only else "critical"
        recommendation = "shadow" if shadow_only else "gate"
        verdict = "heavy_noise"
    elif score >= 4:
        severity = "medium" if shadow_only else "high"
        recommendation = "shadow" if shadow_only else "monitor"
        verdict = "noisy_support"
    elif score >= 2:
        severity = "medium" if focus_case else "low"
        recommendation = "monitor"
        verdict = "mild_noise"
    else:
        severity = "low"
        recommendation = "do not touch"
        verdict = "stable_support"

    if focus_case and score >= 4 and not shadow_only:
        recommendation = "gate"
    if focus_case and score >= 6:
        recommendation = "fix next" if not shadow_only else "shadow"

    return score, severity, recommendation, verdict + (":" + ",".join(reasons) if reasons else "")


def classify_alert_timing_issue(
    *,
    pre_alert_at: Optional[datetime],
    pending_alert_at: Optional[datetime],
    confirmed_alert_at: Optional[datetime],
    truth_shift_at: Optional[datetime],
    hot_tier: str,
    truth_status: str,
    settlement_state: str,
    focus_case: bool,
) -> Tuple[str, str, str]:
    if settlement_state == "mismatch_detected" or truth_status == "blocked_by_source_mismatch":
        return "low", "do not touch", "blocked_correctly"
    if truth_shift_at is None:
        return "low", "monitor", "no_truth_shift_baseline"

    if confirmed_alert_at is None:
        if pending_alert_at is not None and settlement_state == "verified_open_day":
            if pre_alert_at is not None:
                return "low", "monitor", "pending_open_day_with_prealert"
            if hot_tier in {"hot", "warm"} or focus_case:
                return "medium", "gate", "pending_open_day_without_prealert"
            return "low", "monitor", "pending_open_day_only"
        if hot_tier in {"hot", "warm"} or focus_case:
            return "high", "fix next", "confirmed_alert_missing"
        return "medium", "monitor", "confirmed_alert_missing"

    confirmed_gap = _minutes_between(truth_shift_at, confirmed_alert_at) or 0.0
    if pre_alert_at is not None:
        pre_gap = _minutes_between(pre_alert_at, truth_shift_at)
        if pre_gap is not None and pre_gap >= 10.0:
            return "low", "do not touch", "prealert_led_confirm"
        if confirmed_gap >= 45.0:
            return "high", "fix next", "prealert_too_close_to_confirm"
        return "low", "monitor", "prealert_present"

    if confirmed_gap >= 60.0:
        return "critical", "fix next", "late_confirm_without_prealert"
    if confirmed_gap >= 20.0:
        recommendation = "fix next" if hot_tier in {"hot", "warm"} or focus_case else "monitor"
        return "high", recommendation, "no_prealert_gap"
    if confirmed_gap > 0.0:
        return "medium", "monitor", "no_prealert_minor_gap"
    return "low", "do not touch", "confirm_on_time"


def _pick_overall_severity(values: Sequence[str]) -> str:
    if not values:
        return "low"
    return max(values, key=lambda item: SEVERITY_ORDER.get(item, -1))


def _pick_overall_recommendation(values: Sequence[str]) -> str:
    if not values:
        return "monitor"
    return max(values, key=lambda item: RECOMMENDATION_ORDER.get(item, -1))


def _normalize_support_overall(support_severity: str, support_recommendation: str) -> Tuple[str, str]:
    if support_severity in {"critical", "high"}:
        if support_recommendation in {"gate", "fix next"}:
            return "medium", "shadow"
        return "medium", "shadow" if support_recommendation == "shadow" else "monitor"
    if support_severity == "medium":
        if support_recommendation in {"gate", "fix next"}:
            return "medium", "monitor"
        return "medium", support_recommendation
    return "low", "do not touch"


def _verdict_fragment(label: str, severity: str, verdict: str) -> Optional[str]:
    if severity == "low":
        return None
    return f"{label}={verdict}"


def build_nightly_system_case_rows(
    *,
    repo_root: Path,
    trade_feed_payload: Dict[str, object],
    verification_rows: Sequence[Dict[str, object]],
    support_maturity_rows: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    city_rows = list(trade_feed_payload.get("cities") or [])
    city_index = _index_by_icao(city_rows)
    verification_index = _latest_verification_by_city(verification_rows)
    settlement_rows = _index_by_icao(build_settlement_verification_rows(trade_feed_payload))
    model_rows = _index_by_icao(build_model_signal_rows(trade_feed_payload))
    range_rows = _index_by_icao(build_range_hint_rows(trade_feed_payload))
    historical_rows = _index_by_icao(build_historical_hint_rows(trade_feed_payload))
    odds_rows = _index_by_icao(build_odds_reliability_rows(trade_feed_payload))
    maturity_index = _index_city_maturity(support_maturity_rows)
    backtest_dir = repo_root / "data" / "backtest_snapshots"

    combined_rows: List[Dict[str, object]] = []
    for icao, city_row in sorted(city_index.items()):
        grouped_backtest = load_backtest_rows(backtest_dir, icao)
        local_date = max(grouped_backtest.keys()) if grouped_backtest else ""
        latest_day_rows = grouped_backtest.get(local_date, [])
        states = [_timeline_state(row) for row in latest_day_rows]
        analysis, _ = analyze_local_day(icao, local_date, latest_day_rows) if latest_day_rows else (None, [])

        truth_shift_at = _find_first_truth_shift(states, analysis) if analysis is not None else None
        detection_at = _find_first_detection(states, analysis) if analysis is not None else None
        pre_alert_at = _find_first_prealert(states)
        pending_alert_at = _find_first_pending_alert(states)
        confirmed_alert_at = _find_first_confirmed_alert(states)
        alert_at = min(
            [item for item in (pre_alert_at, pending_alert_at, confirmed_alert_at) if item is not None],
            default=None,
        )
        lag_to_detection_min = _minutes_between(truth_shift_at, detection_at)
        lag_to_alert_min = _minutes_between(truth_shift_at, alert_at)

        settlement_row = settlement_rows.get(icao, {})
        model_row = model_rows.get(icao, {})
        range_row = range_rows.get(icao, {})
        historical_row = historical_rows.get(icao, {})
        odds_row = odds_rows.get(icao, {})
        maturity_row = maturity_index.get(icao, {})
        verification_row = verification_index.get(icao, {})
        source_qc = verification_row.get("source_qc_snapshot") or {}

        truth_status = str(city_row.get("temperature_truth_contract_status") or settlement_row.get("truth_status") or "")
        hot_tier = str(city_row.get("hot_market_tier") or "normal")
        focus_case = icao in FOCUS_ICAOS

        latency_severity, latency_rec, latency_verdict = classify_latency_issue(
            lag_to_detection_min=lag_to_detection_min,
            lag_to_alert_min=lag_to_alert_min,
            has_truth_shift=truth_shift_at is not None,
            has_detection=detection_at is not None,
            has_alert=alert_at is not None,
            hot_tier=hot_tier,
            focus_case=focus_case,
        )
        divergence_severity, divergence_rec, divergence_verdict = classify_divergence_issue(
            settlement_state=str(settlement_row.get("settlement_verification_state") or ""),
            divergence_status=str(settlement_row.get("source_divergence_status") or ""),
            divergence_c=_safe_float(settlement_row.get("source_divergence_c")),
            truth_status=truth_status,
            focus_case=focus_case,
        )
        support_noise_score, support_severity, support_rec, support_verdict = classify_support_noise(
            model_agreement=str(model_row.get("model_agreement") or ""),
            range_state=str(range_row.get("range_state") or ""),
            truth_status=truth_status,
            historical_quality=str(historical_row.get("pattern_quality") or ""),
            historical_relation=str(historical_row.get("relation_to_live") or ""),
            historical_show_in_card=bool(historical_row.get("show_in_card")),
            conflict_flags=list(verification_row.get("source_conflict_flags_at_issue") or []),
            stale_flags=list(source_qc.get("stale_flags") or []),
            maturity_label=str(maturity_row.get("maturity_label") or "needs verification"),
            odds_status=str(odds_row.get("odds_status") or ""),
            focus_case=focus_case,
        )
        alert_severity, alert_rec, alert_verdict = classify_alert_timing_issue(
            pre_alert_at=pre_alert_at,
            pending_alert_at=pending_alert_at,
            confirmed_alert_at=confirmed_alert_at,
            truth_shift_at=truth_shift_at,
            hot_tier=hot_tier,
            truth_status=truth_status,
            settlement_state=str(settlement_row.get("settlement_verification_state") or ""),
            focus_case=focus_case,
        )

        primary_severity = _pick_overall_severity(
            [latency_severity, divergence_severity, alert_severity]
        )
        primary_recommendation = _pick_overall_recommendation(
            [latency_rec, divergence_rec, alert_rec]
        )
        support_overall_severity, support_overall_recommendation = _normalize_support_overall(
            support_severity,
            support_rec,
        )
        overall_severity = _pick_overall_severity(
            [primary_severity, support_overall_severity]
        )
        overall_recommendation = _pick_overall_recommendation(
            [primary_recommendation, support_overall_recommendation]
        )
        verdict_parts = [
            _verdict_fragment("latency", latency_severity, latency_verdict),
            _verdict_fragment("truth", divergence_severity, divergence_verdict),
            _verdict_fragment("support", support_severity, support_verdict),
            _verdict_fragment("alert", alert_severity, alert_verdict),
        ]
        final_verdict = "; ".join(part for part in verdict_parts if part) or "stable"

        combined_rows.append(
            {
                "focus_case": focus_case,
                "icao": icao,
                "city": city_row.get("city") or city_row.get("name") or icao,
                "local_date": local_date,
                "first_truth_shift_utc": _iso_or_blank(truth_shift_at),
                "detection_utc": _iso_or_blank(detection_at),
                "pre_alert_utc": _iso_or_blank(pre_alert_at),
                "pending_alert_utc": _iso_or_blank(pending_alert_at),
                "confirmed_alert_utc": _iso_or_blank(confirmed_alert_at),
                "alert_utc": _iso_or_blank(alert_at),
                "lag_to_detection_min": lag_to_detection_min if lag_to_detection_min is not None else "",
                "lag_to_alert_min": lag_to_alert_min if lag_to_alert_min is not None else "",
                "current_source_state": settlement_row.get("settlement_verification_state") or "",
                "current_truth_status": truth_status,
                "current_alert_status": city_row.get("temperature_alert_status") or settlement_row.get("alert_status") or "",
                "divergence_status": settlement_row.get("source_divergence_status") or "",
                "proxy_max_c": city_row.get("day_max") or settlement_row.get("proxy_max_c") or "",
                "market_reference_max_c": settlement_row.get("market_reference_max_c") or city_row.get("market_reference_max_c") or "",
                "settlement_source_max_c": settlement_row.get("settlement_source_max_c") or "",
                "support_noise_score": support_noise_score,
                "hot_market_tier": hot_tier,
                "threshold_pressure_band": city_row.get("hot_market_threshold_pressure_band") or "",
                "confidence": city_row.get("confidence") or "",
                "confidence_band": city_row.get("confidence_band") or "",
                "model_agreement": model_row.get("model_agreement") or "",
                "range_state": range_row.get("range_state") or "",
                "historical_quality": historical_row.get("pattern_quality") or "",
                "historical_relation": historical_row.get("relation_to_live") or "",
                "latest_verification_grade": verification_row.get("verification_quality_grade") or "",
                "settlement_verification_label": settlement_row.get("settlement_verification_label") or "",
                "support_maturity_label": maturity_row.get("maturity_label") or "",
                "latency_severity": latency_severity,
                "latency_recommendation": latency_rec,
                "latency_verdict": latency_verdict,
                "divergence_severity": divergence_severity,
                "divergence_recommendation": divergence_rec,
                "divergence_verdict": divergence_verdict,
                "support_severity": support_severity,
                "support_recommendation": support_rec,
                "support_verdict": support_verdict,
                "alert_timing_severity": alert_severity,
                "alert_timing_recommendation": alert_rec,
                "alert_timing_verdict": alert_verdict,
                "primary_severity": primary_severity,
                "primary_recommendation": primary_recommendation,
                "overall_severity": overall_severity,
                "overall_recommendation": overall_recommendation,
                "final_audit_verdict": final_verdict,
            }
        )

    combined_rows.sort(
        key=lambda row: (
            0 if row.get("focus_case") else 1,
            -SEVERITY_ORDER.get(str(row.get("overall_severity") or "low"), 0),
            str(row.get("icao") or ""),
        )
    )
    return combined_rows


def _render_counts(rows: Sequence[Dict[str, object]], field: str) -> List[str]:
    counts = Counter(str(row.get(field) or "") for row in rows if row.get(field) not in (None, ""))
    return [f"- `{key}`: **{counts[key]}**" for key in sorted(counts)]


def _render_table(headers: Sequence[str], keys: Sequence[str], rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        values = [str(row.get(key) if row.get(key) is not None else "") for key in keys]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def render_nightly_latency_audit(rows: Sequence[Dict[str, object]]) -> str:
    focus_rows = [row for row in rows if row.get("focus_case")]
    lines = [
        "# Nightly Latency Audit",
        "",
        "- This audit tracks `truth_shift -> detection -> first alert-eligible state`.",
        "- `alert_utc` is the first eligible alert state seen in the snapshot stream; it is not a Telegram send-log replay.",
        "",
        "## Severity",
        "",
        *_render_counts(rows, "latency_severity"),
        "",
        "## Focus cases",
        "",
        _render_table(
            ["ICAO", "City", "Truth shift", "Detection", "Alert", "Lag det (m)", "Lag alert (m)", "Severity", "Recommendation", "Verdict"],
            [
                "icao",
                "city",
                "first_truth_shift_utc",
                "detection_utc",
                "alert_utc",
                "lag_to_detection_min",
                "lag_to_alert_min",
                "latency_severity",
                "latency_recommendation",
                "latency_verdict",
            ],
            focus_rows,
        ),
        "",
    ]
    return "\n".join(lines) + "\n"


def render_nightly_truth_divergence(rows: Sequence[Dict[str, object]]) -> str:
    focus_rows = [row for row in rows if row.get("focus_case")]
    lines = [
        "# Nightly Truth Divergence Audit",
        "",
        "- This audit compares `proxy max`, `market reference`, and `settlement-aware truth` without changing the truth contract.",
        "",
        "## Settlement states",
        "",
        *_render_counts(rows, "current_source_state"),
        "",
        "## Focus cases",
        "",
        _render_table(
            ["ICAO", "City", "Proxy", "Market ref", "Settlement", "State", "Divergence", "Severity", "Recommendation", "Verdict"],
            [
                "icao",
                "city",
                "proxy_max_c",
                "market_reference_max_c",
                "settlement_source_max_c",
                "current_source_state",
                "divergence_status",
                "divergence_severity",
                "divergence_recommendation",
                "divergence_verdict",
            ],
            focus_rows,
        ),
        "",
    ]
    return "\n".join(lines) + "\n"


def render_nightly_support_noise(rows: Sequence[Dict[str, object]]) -> str:
    focus_rows = [row for row in rows if row.get("focus_case")]
    lines = [
        "# Nightly Support Noise Audit",
        "",
        "- This audit keeps primary truth separate from support diagnostics.",
        "- `model` and `range` remain support-only/shadow inputs; they are scored here for noise, not for authority.",
        "",
        "## Support severity",
        "",
        *_render_counts(rows, "support_severity"),
        "",
        "## Focus cases",
        "",
        _render_table(
            ["ICAO", "City", "Noise", "Model", "Range", "History", "Maturity", "Severity", "Recommendation", "Verdict"],
            [
                "icao",
                "city",
                "support_noise_score",
                "model_agreement",
                "range_state",
                "historical_quality",
                "support_maturity_label",
                "support_severity",
                "support_recommendation",
                "support_verdict",
            ],
            focus_rows,
        ),
        "",
    ]
    return "\n".join(lines) + "\n"


def render_nightly_alert_timing(rows: Sequence[Dict[str, object]]) -> str:
    focus_rows = [row for row in rows if row.get("focus_case")]
    lines = [
        "# Nightly Alert Timing Audit",
        "",
        "- This audit tracks whether pre-alert / confirmed states appear early enough for hot or near-threshold cities.",
        "",
        "## Alert timing severity",
        "",
        *_render_counts(rows, "alert_timing_severity"),
        "",
        "## Focus cases",
        "",
        _render_table(
            ["ICAO", "City", "Tier", "Pressure", "Pre-alert", "Pending", "Confirmed", "Severity", "Recommendation", "Verdict"],
            [
                "icao",
                "city",
                "hot_market_tier",
                "threshold_pressure_band",
                "pre_alert_utc",
                "pending_alert_utc",
                "confirmed_alert_utc",
                "alert_timing_severity",
                "alert_timing_recommendation",
                "alert_timing_verdict",
            ],
            focus_rows,
        ),
        "",
    ]
    return "\n".join(lines) + "\n"


def render_nightly_system_summary(rows: Sequence[Dict[str, object]]) -> str:
    focus_rows = [row for row in rows if row.get("focus_case")]
    high_rows = [row for row in rows if row.get("overall_severity") in {"high", "critical"}]
    lines = [
        "# Nightly System Summary",
        "",
        "## Executive summary",
        f"- Cases audited: **{len(rows)}**",
        f"- Focus cases: **{len(focus_rows)}**",
        f"- High or critical findings: **{len(high_rows)}**",
        "",
        "## Overall severity",
        "",
        *_render_counts(rows, "overall_severity"),
        "",
        "## Overall recommendation",
        "",
        *_render_counts(rows, "overall_recommendation"),
        "",
        "## Highest-priority cases",
        "",
    ]
    if not high_rows:
        lines.append("- No high-severity nightly findings.")
    else:
        for row in high_rows[:8]:
            lines.append(
                "- {icao} {city}: `{severity}` -> {verdict}. Recommendation: `{rec}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    severity=row.get("overall_severity") or "low",
                    verdict=row.get("final_audit_verdict") or "stable",
                    rec=row.get("overall_recommendation") or "monitor",
                )
            )
    lines.extend(
        [
            "",
            "## Focus-case matrix",
            "",
            _render_table(
                ["ICAO", "City", "Source state", "Divergence", "Noise", "Severity", "Recommendation", "Final verdict"],
                [
                    "icao",
                    "city",
                    "current_source_state",
                    "divergence_status",
                    "support_noise_score",
                    "overall_severity",
                    "overall_recommendation",
                    "final_audit_verdict",
                ],
                focus_rows,
            ),
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def write_nightly_cases_csv(path: Path, rows: Sequence[Dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "focus_case",
        "icao",
        "city",
        "local_date",
        "first_truth_shift_utc",
        "detection_utc",
        "pre_alert_utc",
        "pending_alert_utc",
        "confirmed_alert_utc",
        "alert_utc",
        "lag_to_detection_min",
        "lag_to_alert_min",
        "current_source_state",
        "current_truth_status",
        "current_alert_status",
        "divergence_status",
        "proxy_max_c",
        "market_reference_max_c",
        "settlement_source_max_c",
        "support_noise_score",
        "hot_market_tier",
        "threshold_pressure_band",
        "confidence",
        "confidence_band",
        "model_agreement",
        "range_state",
        "historical_quality",
        "historical_relation",
        "latest_verification_grade",
        "settlement_verification_label",
        "support_maturity_label",
        "latency_severity",
        "latency_recommendation",
        "latency_verdict",
        "divergence_severity",
        "divergence_recommendation",
        "divergence_verdict",
        "support_severity",
        "support_recommendation",
        "support_verdict",
        "alert_timing_severity",
        "alert_timing_recommendation",
        "alert_timing_verdict",
        "primary_severity",
        "primary_recommendation",
        "overall_severity",
        "overall_recommendation",
        "final_audit_verdict",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return path
