from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: operational watchlist for active trading cities without changing global truth authority or live runtime.
"""

import csv
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from forecast.project_historical_hint import build_historical_hint_rows
from analysis.project_market_repricing import analyze_local_day, load_backtest_rows, parse_utc
from forecast.project_model_signal import build_model_signal_rows
from analysis.project_nightly_system_audit import (
    classify_alert_timing_issue,
    classify_divergence_issue,
    classify_support_noise,
)
from forecast.project_range_hint import build_range_hint_rows
from evidence.project_source_reliability import (
    build_odds_reliability_rows,
    build_settlement_verification_rows,
)
from gates.project_support_layer_rollout import historical_hint_card_enabled


ACTIVE_TRADING_CITY_CONFIG = {
    "LLBG": {
        "city": "Tel Aviv 🇮🇱",
        "operator_focus": "Следить за стабильностью truth path и не пускать support layers в лишнюю уверенность.",
    },
    "LTAC": {
        "city": "Ankara 🇹🇷",
        "operator_focus": "Проверять устойчивость day max и truth/market alignment; при слабом evidence держать город в watch.",
    },
    "UUWW": {
        "city": "Moscow 🇷🇺",
        "operator_focus": "Следить за late alerts и не допускать расхождения между live max и market reference.",
    },
    "LTFM": {
        "city": "Istanbul 🇹🇷",
        "operator_focus": "Держать timing around threshold под контролем и не позволять support noise залезать в primary path.",
    },
}
ACTIVE_TRADING_ICAOS = tuple(ACTIVE_TRADING_CITY_CONFIG.keys())
PENDING_ALERT_STATES = {"pending_settlement_confirmation"}
CONFIRMED_ALERT_STATES = {"market_confirmed", "market_confirmed_max"}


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


def _earliest_defined(*values: Optional[datetime]) -> Optional[datetime]:
    defined = [value for value in values if value is not None]
    return min(defined) if defined else None


def _index_by_icao(rows: Iterable[Dict[str, object]], *, key_field: str = "icao") -> Dict[str, Dict[str, object]]:
    index: Dict[str, Dict[str, object]] = {}
    for row in rows:
        icao = str(row.get(key_field) or "").strip().upper()
        if icao:
            index[icao] = dict(row)
    return index


def _index_city_maturity(rows: Iterable[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    index: Dict[str, Dict[str, object]] = {}
    for row in rows:
        if str(row.get("scope") or "") != "city_evidence":
            continue
        icao = str(row.get("name") or "").strip().upper()
        if icao:
            index[icao] = dict(row)
    return index


def _latest_verification_by_city(rows: Sequence[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    grouped: Dict[str, List[Dict[str, object]]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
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
        latest[icao] = dict(scoped[-1])
    return latest


def _timeline_state(row: Dict[str, object]) -> Dict[str, object]:
    observed = row.get("observed") or {}
    signals = row.get("signals") or {}
    last_signal = signals.get("last_signal") or {}
    return {
        "timestamp": parse_utc(row.get("timestamp_utc")),
        "truth_status": str(
            observed.get("temperature_truth_contract_status")
            or observed.get("temperature_truth_status")
            or last_signal.get("temperature_truth_contract_status")
            or last_signal.get("temperature_truth_status")
            or ""
        ),
        "decision_ladder": str(
            observed.get("temperature_decision_ladder")
            or last_signal.get("temperature_decision_ladder")
            or ""
        ),
        "alert_status": str(
            observed.get("temperature_alert_status")
            or last_signal.get("temperature_alert_status")
            or ""
        ),
        "pre_alert_state": str(
            signals.get("pre_alert_state")
            or last_signal.get("pre_alert_state")
            or "none"
        ),
    }


def _find_first_truth_shift(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    if not states:
        return None
    initial_truth = str(states[0].get("truth_status") or "")
    initial_ladder = str(states[0].get("decision_ladder") or "")
    if initial_truth in {"pending_confirmation", "market_confirmed", "blocked_by_source_mismatch"}:
        ts = states[0].get("timestamp")
        return ts if isinstance(ts, datetime) else None
    for state in states[1:]:
        truth_status = str(state.get("truth_status") or "")
        ladder = str(state.get("decision_ladder") or "")
        if truth_status and truth_status != initial_truth and truth_status != "display_only":
            ts = state.get("timestamp")
            return ts if isinstance(ts, datetime) else None
        if ladder and ladder != initial_ladder and ladder not in {"candidate", ""}:
            ts = state.get("timestamp")
            return ts if isinstance(ts, datetime) else None
    if getattr(analysis, "fact_obvious_at", None) is not None:
        return analysis.fact_obvious_at
    ts = states[0].get("timestamp")
    return ts if isinstance(ts, datetime) else None


def _find_first_detection(states: Sequence[Dict[str, object]], analysis) -> Optional[datetime]:
    candidates: List[datetime] = []
    if getattr(analysis, "first_signal_aligned_at", None) is not None:
        candidates.append(analysis.first_signal_aligned_at)
    for state in states:
        ladder = str(state.get("decision_ladder") or "")
        truth = str(state.get("truth_status") or "")
        if ladder in {"confirmed", "market_confirmed", "blocked_by_source_mismatch"} or truth in {
            "pending_confirmation",
            "market_confirmed",
            "blocked_by_source_mismatch",
        }:
            ts = state.get("timestamp")
            if isinstance(ts, datetime):
                candidates.append(ts)
                break
    return min(candidates) if candidates else None


def _find_first_pre_alert(states: Sequence[Dict[str, object]]) -> Optional[datetime]:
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


def summarize_active_trading_timing(
    *,
    states: Sequence[Dict[str, object]],
    analysis,
    settlement_state: str,
    truth_status: str,
    hot_tier: str,
) -> Dict[str, object]:
    truth_shift_at = _find_first_truth_shift(states, analysis) if analysis is not None else None
    detection_at = _find_first_detection(states, analysis) if analysis is not None else None
    pre_alert_at = _find_first_pre_alert(states)
    pending_alert_at = _find_first_pending_alert(states)
    confirmed_alert_at = _find_first_confirmed_alert(states)

    earliest_signal_at = _earliest_defined(
        detection_at,
        pre_alert_at,
        pending_alert_at,
        confirmed_alert_at,
    )
    if earliest_signal_at is not None and (
        truth_shift_at is None or earliest_signal_at < truth_shift_at
    ):
        truth_shift_at = earliest_signal_at

    alert_at = _earliest_defined(pre_alert_at, pending_alert_at, confirmed_alert_at)
    lag_to_detection = _minutes_between(truth_shift_at, detection_at)
    lag_to_alert = _minutes_between(truth_shift_at, alert_at)

    severity, recommendation, verdict = classify_alert_timing_issue(
        pre_alert_at=pre_alert_at,
        pending_alert_at=pending_alert_at,
        confirmed_alert_at=confirmed_alert_at,
        truth_shift_at=truth_shift_at,
        hot_tier=hot_tier,
        truth_status=truth_status,
        settlement_state=settlement_state,
        focus_case=True,
    )

    return {
        "first_truth_shift_utc": _iso_or_blank(truth_shift_at),
        "detection_utc": _iso_or_blank(detection_at),
        "pre_alert_utc": _iso_or_blank(pre_alert_at),
        "pending_alert_utc": _iso_or_blank(pending_alert_at),
        "confirmed_alert_utc": _iso_or_blank(confirmed_alert_at),
        "alert_utc": _iso_or_blank(alert_at),
        "lag_to_detection_min": lag_to_detection if lag_to_detection is not None else "",
        "lag_to_alert_min": lag_to_alert if lag_to_alert is not None else "",
        "alert_timing_severity": severity,
        "alert_timing_recommendation": recommendation,
        "alert_timing_verdict": verdict,
    }


def _normalize_blockers(value) -> List[str]:
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value if str(item or "").strip()]
    text = str(value or "").strip()
    return [text] if text else []


def classify_core_trading_status(
    *,
    resolution_mode: str,
    truth_status: str,
    settlement_state: str,
    divergence_status: str,
    alert_timing_severity: str,
    support_noise_severity: str,
) -> Tuple[str, str]:
    if settlement_state in {"mismatch_detected", "stale_day"} or truth_status == "blocked_by_source_mismatch":
        return "gate", "truth or settlement path is blocked and must not influence active trading"
    if divergence_status not in {"", "aligned"}:
        return "gate", "live proxy and settlement-aware truth diverge"
    if support_noise_severity in {"high", "critical"}:
        return "watch", "support layers are noisy enough to require operator watch, even if truth path is still clean"
    if settlement_state in {"needs_verification", "display_only"}:
        if resolution_mode == "wu_daily_history_finalized":
            return "gate", "settlement-aware city still lacks usable verification"
        return "watch", "direct city stays usable, but truth evidence is thinner than ideal"
    if settlement_state == "verified_open_day" or truth_status == "pending_confirmation":
        return "watch", "open-day settlement path is usable but not finalized"
    if alert_timing_severity in {"high", "critical"}:
        return "watch", "truth path is usable, but alert timing still needs closer control"
    return "ready", "truth, settlement alignment, and timing are stable enough for active trading watch"


def apply_policy_gate(
    *,
    core_status: str,
    core_reason: str,
    preview_allowed_mode: str,
    preview_blocking_gates: Sequence[str],
) -> Tuple[str, str, str]:
    blockers = {str(item).strip() for item in preview_blocking_gates if str(item).strip()}
    if preview_allowed_mode == "shadow" or "shadow_only_policy" in blockers:
        return (
            "shadow_only",
            "nightly preview gate keeps this city in shadow-only mode",
            "shadow_only_policy",
        )
    return core_status, core_reason, "live_allowed"


def _severity_at_least(value: str, threshold: str) -> bool:
    rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    return rank.get(str(value or "low"), 0) >= rank.get(threshold, 0)


def classify_active_trading_next_action(
    *,
    core_trading_status: str,
    policy_gate_status: str,
    settlement_state: str,
    truth_status: str,
    divergence_status: str,
    alert_timing_severity: str,
    alert_timing_verdict: str,
    support_noise_severity: str,
    preview_blocking_gates: Sequence[str],
) -> Dict[str, object]:
    blockers: List[str] = []
    support_noise_action = "monitor"
    timing_fix_needed = False

    if policy_gate_status == "shadow_only_policy" or "shadow_only_policy" in preview_blocking_gates:
        blockers.append("preview_policy_gate")
    if settlement_state in {"mismatch_detected", "stale_day", "needs_verification", "display_only"}:
        blockers.append(f"settlement_{settlement_state}")
    if truth_status == "blocked_by_source_mismatch" or divergence_status not in {"", "aligned"}:
        blockers.append("source_divergence")
    if _severity_at_least(alert_timing_severity, "high") or "missing" in str(alert_timing_verdict or ""):
        blockers.append("alert_timing")
        timing_fix_needed = True
    elif "no_prealert" in str(alert_timing_verdict or ""):
        blockers.append("prealert_watch")
        timing_fix_needed = True
    if _severity_at_least(support_noise_severity, "high"):
        blockers.append("support_noise")
        support_noise_action = "keep_support_shadow"
    elif support_noise_severity == "medium":
        support_noise_action = "watch_support_only"

    unique_blockers = list(dict.fromkeys(blockers))

    if core_trading_status == "gate" or settlement_state in {"mismatch_detected", "stale_day", "needs_verification", "display_only"}:
        return {
            "operator_next_action": "keep_gated",
            "operator_next_action_reason": "settlement/truth evidence is not strong enough for active trading",
            "unblock_candidate": False,
            "unblock_blockers": ", ".join(unique_blockers) or "truth_gate",
            "timing_fix_needed": timing_fix_needed,
            "support_noise_action": support_noise_action,
        }

    if timing_fix_needed and core_trading_status in {"ready", "watch"}:
        return {
            "operator_next_action": "fix_alert_timing",
            "operator_next_action_reason": "truth path is usable, but alert/pre-alert timing needs repair before broader use",
            "unblock_candidate": False,
            "unblock_blockers": ", ".join(unique_blockers),
            "timing_fix_needed": True,
            "support_noise_action": support_noise_action,
        }

    if _severity_at_least(support_noise_severity, "high"):
        return {
            "operator_next_action": "hold_shadow_support_noise",
            "operator_next_action_reason": "support layers are too noisy to promote beyond shadow/operator review",
            "unblock_candidate": False,
            "unblock_blockers": ", ".join(unique_blockers),
            "timing_fix_needed": timing_fix_needed,
            "support_noise_action": support_noise_action,
        }

    if core_trading_status == "ready" and policy_gate_status == "shadow_only_policy":
        review_blockers = unique_blockers or ["preview_policy_gate"]
        return {
            "operator_next_action": "policy_unblock_review",
            "operator_next_action_reason": "core truth path is ready; only policy/shadow gate remains for manual review",
            "unblock_candidate": True,
            "unblock_blockers": ", ".join(review_blockers),
            "timing_fix_needed": False,
            "support_noise_action": support_noise_action,
        }

    if core_trading_status == "ready":
        return {
            "operator_next_action": "ready_monitor",
            "operator_next_action_reason": "truth, settlement, and timing are aligned; keep monitoring for drift",
            "unblock_candidate": False,
            "unblock_blockers": ", ".join(unique_blockers),
            "timing_fix_needed": False,
            "support_noise_action": support_noise_action,
        }

    return {
        "operator_next_action": "watch_evidence",
        "operator_next_action_reason": "city remains usable for monitoring, but evidence is not mature enough to promote",
        "unblock_candidate": False,
        "unblock_blockers": ", ".join(unique_blockers) or "watch_status",
        "timing_fix_needed": timing_fix_needed,
        "support_noise_action": support_noise_action,
    }


def build_active_trading_rows(
    *,
    repo_root: Path,
    trade_feed_payload: Dict[str, object],
    verification_rows: Sequence[Dict[str, object]],
    support_maturity_rows: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    city_rows = _index_by_icao(trade_feed_payload.get("cities") or [])
    verification_index = _latest_verification_by_city(verification_rows)
    settlement_rows = _index_by_icao(build_settlement_verification_rows(trade_feed_payload))
    model_rows = _index_by_icao(build_model_signal_rows(trade_feed_payload))
    range_rows = _index_by_icao(build_range_hint_rows(trade_feed_payload))
    historical_rows = _index_by_icao(build_historical_hint_rows(trade_feed_payload))
    odds_rows = _index_by_icao(build_odds_reliability_rows(trade_feed_payload))
    maturity_index = _index_city_maturity(support_maturity_rows)
    backtest_dir = repo_root / "data" / "backtest_snapshots"

    rows: List[Dict[str, object]] = []
    for icao in ACTIVE_TRADING_ICAOS:
        city_row = city_rows.get(icao, {})
        settlement_row = settlement_rows.get(icao, {})
        model_row = model_rows.get(icao, {})
        range_row = range_rows.get(icao, {})
        historical_row = historical_rows.get(icao, {})
        odds_row = odds_rows.get(icao, {})
        maturity_row = maturity_index.get(icao, {})
        verification_row = verification_index.get(icao, {})
        source_qc = verification_row.get("source_qc_snapshot") or {}

        grouped_backtest = load_backtest_rows(backtest_dir, icao)
        local_date = max(grouped_backtest.keys()) if grouped_backtest else ""
        latest_day_rows = grouped_backtest.get(local_date, [])
        states = [_timeline_state(row) for row in latest_day_rows]
        analysis, _ = analyze_local_day(icao, local_date, latest_day_rows) if latest_day_rows else (None, [])

        truth_status = str(city_row.get("temperature_truth_contract_status") or settlement_row.get("truth_status") or "")
        settlement_state = str(settlement_row.get("settlement_verification_state") or "")
        hot_tier = str(city_row.get("hot_market_tier") or "normal")
        preview_allowed_mode = str(city_row.get("preview_allowed_mode") or "")
        preview_blocking_gates = _normalize_blockers(city_row.get("preview_blocking_gates"))

        timing = summarize_active_trading_timing(
            states=states,
            analysis=analysis,
            settlement_state=settlement_state,
            truth_status=truth_status,
            hot_tier=hot_tier,
        )

        historical_visible_in_card = bool(
            historical_hint_card_enabled(icao)
            and str(historical_row.get("pattern_quality") or "") not in {"", "insufficient", "weak"}
            and str(historical_row.get("relation_to_live") or "") != "insufficient"
        )
        maturity_label_for_noise = str(maturity_row.get("maturity_label") or "needs verification")
        if settlement_state in {"verified_direct", "verified_finalized"} and maturity_label_for_noise == "needs verification":
            maturity_label_for_noise = "support-only"

        support_noise_score, support_noise_severity, support_noise_rec, support_noise_verdict = classify_support_noise(
            model_agreement=str(model_row.get("model_agreement") or ""),
            range_state=str(range_row.get("range_state") or ""),
            truth_status=truth_status,
            historical_quality=str(historical_row.get("pattern_quality") or ""),
            historical_relation=str(historical_row.get("relation_to_live") or ""),
            historical_show_in_card=historical_visible_in_card,
            conflict_flags=list(verification_row.get("source_conflict_flags_at_issue") or []),
            stale_flags=list(source_qc.get("stale_flags") or []),
            maturity_label=maturity_label_for_noise,
            odds_status=str(odds_row.get("odds_status") or city_row.get("odds_status") or ""),
            focus_case=True,
        )

        divergence_severity, divergence_rec, divergence_verdict = classify_divergence_issue(
            settlement_state=settlement_state,
            divergence_status=str(settlement_row.get("source_divergence_status") or ""),
            divergence_c=_safe_float(settlement_row.get("source_divergence_c")),
            truth_status=truth_status,
            focus_case=True,
        )

        core_trading_status, core_trading_status_reason = classify_core_trading_status(
            resolution_mode=str(city_row.get("resolution_mode") or ""),
            truth_status=truth_status,
            settlement_state=settlement_state,
            divergence_status=str(settlement_row.get("source_divergence_status") or ""),
            alert_timing_severity=str(timing.get("alert_timing_severity") or ""),
            support_noise_severity=support_noise_severity,
        )
        trading_status, trading_status_reason, policy_gate_status = apply_policy_gate(
            core_status=core_trading_status,
            core_reason=core_trading_status_reason,
            preview_allowed_mode=preview_allowed_mode,
            preview_blocking_gates=preview_blocking_gates,
        )
        next_action = classify_active_trading_next_action(
            core_trading_status=core_trading_status,
            policy_gate_status=policy_gate_status,
            settlement_state=settlement_state,
            truth_status=truth_status,
            divergence_status=str(settlement_row.get("source_divergence_status") or ""),
            alert_timing_severity=str(timing.get("alert_timing_severity") or ""),
            alert_timing_verdict=str(timing.get("alert_timing_verdict") or ""),
            support_noise_severity=support_noise_severity,
            preview_blocking_gates=preview_blocking_gates,
        )

        rows.append(
            {
                "icao": icao,
                "city": ACTIVE_TRADING_CITY_CONFIG[icao]["city"],
                "operator_focus": ACTIVE_TRADING_CITY_CONFIG[icao]["operator_focus"],
                "local_date": local_date,
                "current_temp_c": _safe_float(city_row.get("current_temp")),
                "day_max_c": _safe_float(city_row.get("day_max")),
                "market_reference_max_c": _safe_float(settlement_row.get("market_reference_max_c") or city_row.get("market_reference_max_c")),
                "settlement_source_max_c": _safe_float(settlement_row.get("settlement_source_max_c")),
                "current_truth_status": truth_status,
                "current_alert_status": city_row.get("temperature_alert_status") or settlement_row.get("alert_status") or "",
                "settlement_verification_state": settlement_state,
                "settlement_verification_label": settlement_row.get("settlement_verification_label") or "",
                "divergence_status": settlement_row.get("source_divergence_status") or "",
                "divergence_c": _safe_float(settlement_row.get("source_divergence_c")),
                "city_truth_check": settlement_row.get("city_truth_check") or "",
                "confidence": city_row.get("confidence") or "",
                "confidence_band": city_row.get("confidence_band") or "",
                "hot_market_tier": hot_tier,
                "threshold_pressure_band": city_row.get("hot_market_threshold_pressure_band") or "",
                "preview_status": city_row.get("preview_status") or "",
                "preview_allowed_mode": preview_allowed_mode,
                "preview_blocking_gates": ", ".join(preview_blocking_gates),
                "preview_reason": city_row.get("preview_reason") or "",
                "odds_status": odds_row.get("odds_status") or city_row.get("odds_status") or "",
                "model_agreement": model_row.get("model_agreement") or "",
                "range_state": range_row.get("range_state") or "",
                "historical_relation": historical_row.get("relation_to_live") or "",
                "historical_quality": historical_row.get("pattern_quality") or "",
                "historical_visible_in_card": historical_visible_in_card,
                "support_maturity_label": maturity_label_for_noise,
                "support_noise_score": support_noise_score,
                "support_noise_severity": support_noise_severity,
                "support_noise_recommendation": support_noise_rec,
                "support_noise_verdict": support_noise_verdict,
                "divergence_severity": divergence_severity,
                "divergence_recommendation": divergence_rec,
                "divergence_verdict": divergence_verdict,
                "core_trading_status": core_trading_status,
                "core_trading_status_reason": core_trading_status_reason,
                "policy_gate_status": policy_gate_status,
                "trading_status": trading_status,
                "trading_status_reason": trading_status_reason,
                "latest_verification_grade": verification_row.get("verification_quality_grade") or "",
                **next_action,
                **timing,
            }
        )

    rank = {"ready": 0, "watch": 1, "gate": 2, "shadow_only": 3}
    rows.sort(key=lambda row: (rank.get(str(row.get("trading_status") or ""), 9), str(row.get("icao") or "")))
    return rows


def write_active_trading_truth_alignment_csv(path: Path, rows: Sequence[Dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "current_temp_c",
        "day_max_c",
        "market_reference_max_c",
        "settlement_source_max_c",
        "current_truth_status",
        "current_alert_status",
        "settlement_verification_state",
        "settlement_verification_label",
        "divergence_status",
        "divergence_c",
        "city_truth_check",
        "confidence",
        "confidence_band",
        "hot_market_tier",
        "threshold_pressure_band",
        "first_truth_shift_utc",
        "detection_utc",
        "pre_alert_utc",
        "pending_alert_utc",
        "confirmed_alert_utc",
        "alert_utc",
        "lag_to_detection_min",
        "lag_to_alert_min",
        "alert_timing_severity",
        "alert_timing_recommendation",
        "alert_timing_verdict",
        "model_agreement",
        "range_state",
        "historical_relation",
        "historical_quality",
        "historical_visible_in_card",
        "odds_status",
        "support_maturity_label",
        "support_noise_score",
        "support_noise_severity",
        "support_noise_recommendation",
        "support_noise_verdict",
        "core_trading_status",
        "core_trading_status_reason",
        "policy_gate_status",
        "preview_status",
        "preview_allowed_mode",
        "preview_blocking_gates",
        "preview_reason",
        "trading_status",
        "trading_status_reason",
        "operator_next_action",
        "operator_next_action_reason",
        "unblock_candidate",
        "unblock_blockers",
        "timing_fix_needed",
        "support_noise_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return path


def write_active_trading_action_plan_csv(path: Path, rows: Sequence[Dict[str, object]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "trading_status",
        "core_trading_status",
        "policy_gate_status",
        "operator_next_action",
        "operator_next_action_reason",
        "unblock_candidate",
        "unblock_blockers",
        "timing_fix_needed",
        "support_noise_action",
        "settlement_verification_state",
        "current_truth_status",
        "divergence_status",
        "alert_timing_severity",
        "alert_timing_verdict",
        "support_noise_severity",
        "support_noise_verdict",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})
    return path


def render_active_trading_action_plan(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Active Trading Action Plan",
        "",
        "- Scope: Tel Aviv, Ankara, Moscow, Istanbul.",
        "- This is an operator action layer only: it does not change live truth, Telegram routing, or settlement confirmation.",
        "- `policy_unblock_review` means core evidence is good enough for manual review, not automatic live promotion.",
        "",
        "| ICAO | City | Final | Core | Next action | Candidate | Blockers | Timing fix | Support action |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    action_rank = {
        "keep_gated": 0,
        "fix_alert_timing": 1,
        "hold_shadow_support_noise": 2,
        "policy_unblock_review": 3,
        "watch_evidence": 4,
        "ready_monitor": 5,
    }
    sorted_rows = sorted(
        rows,
        key=lambda row: (
            action_rank.get(str(row.get("operator_next_action") or ""), 9),
            str(row.get("icao") or ""),
        ),
    )
    for row in sorted_rows:
        lines.append(
            "| {icao} | {city} | {final} | {core} | {action} | {candidate} | {blockers} | {timing} | {support} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                final=row.get("trading_status") or "watch",
                core=row.get("core_trading_status") or "watch",
                action=row.get("operator_next_action") or "watch_evidence",
                candidate="yes" if row.get("unblock_candidate") else "no",
                blockers=row.get("unblock_blockers") or "—",
                timing="yes" if row.get("timing_fix_needed") else "no",
                support=row.get("support_noise_action") or "monitor",
            )
        )
    lines.extend(["", "## Notes", ""])
    for row in sorted_rows:
        lines.append(
            "- `{icao}`: {reason}".format(
                icao=row.get("icao") or "—",
                reason=row.get("operator_next_action_reason") or "monitor",
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def render_active_trading_watchlist(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Active Trading Watchlist",
        "",
        "- Scope: Tel Aviv, Ankara, Moscow, Istanbul only.",
        "- Goal: keep active trading cities aligned on live truth, settlement-aware logic, and alert timing without touching healthy core.",
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"## {row['icao']} {row['city']}",
                f"- Final status: `{row.get('trading_status')}` — {row.get('trading_status_reason')}",
                f"- Core status: `{row.get('core_trading_status')}` — {row.get('core_trading_status_reason')}",
                f"- Truth: `{row.get('current_truth_status')}` / settlement `{row.get('settlement_verification_state')}` / divergence `{row.get('divergence_status') or 'aligned'}`",
                f"- Timing: `{row.get('alert_timing_severity')}` / `{row.get('alert_timing_verdict')}`",
                f"- Support noise: `{row.get('support_noise_severity')}` / `{row.get('support_noise_verdict')}`",
                f"- Policy gate: `{row.get('policy_gate_status')}` / preview `{row.get('preview_allowed_mode') or 'live'}`",
                f"- Next action: `{row.get('operator_next_action')}` — {row.get('operator_next_action_reason')}",
                f"- Focus: {row.get('operator_focus')}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def render_active_trading_alert_timing(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Active Trading Alert Timing",
        "",
        "| ICAO | City | Truth shift | Detection | Pre-alert | Pending | Confirmed | Lag det (m) | Lag alert (m) | Severity | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {truth} | {detect} | {pre} | {pending} | {confirmed} | {lag_det} | {lag_alert} | {severity} | {verdict} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                truth=row.get("first_truth_shift_utc") or "—",
                detect=row.get("detection_utc") or "—",
                pre=row.get("pre_alert_utc") or "—",
                pending=row.get("pending_alert_utc") or "—",
                confirmed=row.get("confirmed_alert_utc") or "—",
                lag_det=row.get("lag_to_detection_min") if row.get("lag_to_detection_min") not in ("", None) else "—",
                lag_alert=row.get("lag_to_alert_min") if row.get("lag_to_alert_min") not in ("", None) else "—",
                severity=row.get("alert_timing_severity") or "low",
                verdict=row.get("alert_timing_verdict") or "stable",
            )
        )
    return "\n".join(lines) + "\n"


def render_active_trading_support_noise(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Active Trading Support Noise",
        "",
        "| ICAO | City | Model | Range | Historical | Odds | Noise | Severity | Recommendation |",
        "| --- | --- | --- | --- | --- | --- | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {model} | {range_state} | {hist} | {odds} | {score} | {severity} | {rec} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                model=row.get("model_agreement") or "—",
                range_state=row.get("range_state") or "—",
                hist=row.get("historical_relation") or "—",
                odds=row.get("odds_status") or "—",
                score=row.get("support_noise_score") or 0,
                severity=row.get("support_noise_severity") or "low",
                rec=row.get("support_noise_recommendation") or "monitor",
            )
        )
    return "\n".join(lines) + "\n"


def render_active_trading_status(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Active Trading Status",
        "",
    ]
    for row in rows:
        lines.append(
            "- `{icao}` {city}: final `{status}` / core `{core}` / action `{action}`. Truth `{truth}` / settlement `{settlement}` / timing `{timing}` / noise `{noise}`. {focus}".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                status=row.get("trading_status") or "watch",
                core=row.get("core_trading_status") or "watch",
                action=row.get("operator_next_action") or "watch_evidence",
                truth=row.get("current_truth_status") or "—",
                settlement=row.get("settlement_verification_state") or "—",
                timing=row.get("alert_timing_verdict") or "stable",
                noise=row.get("support_noise_verdict") or "stable_support",
                focus=row.get("operator_focus") or "",
            )
        )
    return "\n".join(lines) + "\n"
