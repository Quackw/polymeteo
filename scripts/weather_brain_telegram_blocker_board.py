#!/usr/bin/env python3
"""Explain why weather-brain review/pre-flip rows are not Telegram-ready.

Read-only: no Telegram sends, no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_pre_flip_bucket_linkage import UPPER_NO_DIRECTIONAL_STRATEGIES  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
GATE_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.json"
SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.csv"

ACTIVE_PREFLIP_STATUSES = {"pre_flip_watch", "pre_flip_strong"}
MONEY_LANE_TG_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
FRAGILE_WEATHER = {
    "fragile_heating_path_weather_risk",
    "weather_warns_against_bucket_chase",
}
LOW_CORE_BRIDGE_CORE_PROB_MIN = 0.20
LOW_CORE_BRIDGE_YES_MAX = 0.30
LOW_CORE_BRIDGE_MARKET_STATUSES = {
    "market_not_pricing_candidate_yet",
    "market_watching_candidate",
}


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def source_reliability_action(row: Mapping[str, Any] | None) -> str:
    if not isinstance(row, Mapping):
        return ""
    recommended = str(row.get("recommended_action") or "").strip()
    if recommended:
        return recommended
    next_action = str(row.get("next_action") or "").strip()
    return next_action.replace("_", " ") if next_action else ""


def has_non_hard_source_context_replay(row: Mapping[str, Any] | None) -> bool:
    if not isinstance(row, Mapping):
        return False
    if bool(row.get("source_hard_repair_required")):
        return False
    if str(row.get("resolution_class") or "") == "source_preference_review_ready":
        return False
    return str(row.get("current_flow_block_type") or "") == "source_context_replay"


def has_source_preference_review_ready(row: Mapping[str, Any] | None) -> bool:
    if not isinstance(row, Mapping):
        return False
    if bool(row.get("source_hard_repair_required")):
        return False
    return (
        str(row.get("current_flow_block_type") or "") == "source_context_replay"
        and str(row.get("resolution_class") or "") == "source_preference_review_ready"
    )


def has_background_source_repair(row: Mapping[str, Any] | None) -> bool:
    if not isinstance(row, Mapping):
        return False
    if bool(row.get("source_hard_repair_required")):
        return True
    return str(row.get("current_flow_block_type") or "") in {
        "runtime_source_background_repair",
        "hard_source_background_repair",
    }


def preferred_non_hard_background_action(row: Mapping[str, Any] | None) -> str:
    if not isinstance(row, Mapping):
        return ""
    if bool(row.get("source_hard_repair_required")):
        return ""
    flow = str(row.get("current_flow_block_type") or "")
    if flow not in {"timing_or_truth_wait", "regime_replay_with_timing_context", "closeout_replay"}:
        return ""
    return source_reliability_action(row)


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    candidate_value = preflip.get("candidate_bucket_market_comparison")
    if isinstance(candidate_value, Mapping) and preflip.get("candidate_next_bucket") not in (None, ""):
        return candidate_value
    value = preflip.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


def signal_state(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("signal_state")
    return value if isinstance(value, Mapping) else {}


def strategy_name(preflip: Mapping[str, Any]) -> str:
    alignment = preflip.get("strategy_alignment")
    if isinstance(alignment, Mapping):
        return str(alignment.get("strategy") or "")
    return ""


def weather_brain_gate(preflip: Mapping[str, Any]) -> str:
    alignment = preflip.get("strategy_alignment")
    if isinstance(alignment, Mapping):
        value = str(alignment.get("weather_brain_gate") or "").strip()
        if value:
            return value
    return str(preflip.get("weather_brain_gate") or "").strip()


def has_low_core_bridge(preflip: Mapping[str, Any]) -> bool:
    reasons = [str(item) for item in preflip.get("strategy_core_reasons") or []]
    if any(
        reason.startswith(("aligned_upper_no_low_core_bridge:", "directional_upper_no_low_core_bridge:"))
        for reason in reasons
    ):
        return True

    comparison = market(preflip)
    strategy = strategy_name(preflip)
    strategy_gate = str(preflip.get("strategy_core_gate") or "").strip()
    market_verdict = str(comparison.get("candidate_market_verdict") or "").strip()
    market_status = str(comparison.get("market_compare_status") or "").strip()
    core_probability = safe_float(comparison.get("candidate_core_probability"))
    market_yes = safe_float(comparison.get("candidate_market_yes_price"))
    return (
        strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
        and strategy_gate == "strategy_core_ready"
        and market_verdict == "core_probability_too_low"
        and market_status in LOW_CORE_BRIDGE_MARKET_STATUSES
        and core_probability is not None
        and core_probability >= LOW_CORE_BRIDGE_CORE_PROB_MIN
        and market_yes is not None
        and market_yes <= LOW_CORE_BRIDGE_YES_MAX
    )


def has_fallback_probability_surface(preflip: Mapping[str, Any]) -> bool:
    comparison = market(preflip)
    if not comparison:
        return False
    method = str(comparison.get("candidate_probability_method") or "").strip()
    core_probability = safe_float(comparison.get("candidate_core_probability"))
    return method == "fallback_forecast_bucket_normal" and core_probability is not None


def has_primary_probability_low(preflip: Mapping[str, Any]) -> bool:
    blockers = [str(item).strip() for item in preflip.get("blockers") or [] if str(item).strip()]
    return any(item.startswith("primary_probability_low:") for item in blockers)


def has_fragile_weather_context(preflip: Mapping[str, Any], weather_trust: str) -> bool:
    if weather_trust in FRAGILE_WEATHER:
        return True
    if weather_trust != "late_weather_context_only":
        return False
    alert_status = str(preflip.get("alert_status") or "")
    strategy_core_gate = str(preflip.get("strategy_core_gate") or "")
    entry_timing_state = str(preflip.get("entry_timing_state") or "")
    near_peak_state = str(preflip.get("near_peak_confirmation_state") or "")
    blockers = [str(item) for item in preflip.get("blockers") or []]
    waiting_near_peak = (
        alert_status == "bucket_hold_waiting_near_peak"
        or entry_timing_state == "waiting_near_peak_confirmation"
        or near_peak_state == "waiting_near_peak_confirmation"
        or any(item.startswith("bucket_hold_waiting_near_peak:") for item in blockers)
    )
    return waiting_near_peak and strategy_core_gate in {"strategy_core_ready", "weather_only_watch"}


def blocker_row(code: str, detail: str, next_action: str) -> dict[str, str]:
    return {"blocker": code, "detail": detail, "next_action": next_action}


UNBLOCK_CRITERION_BY_BLOCKER = {
    "not_active_pre_flip_shape": "alert_status becomes pre_flip_watch/pre_flip_strong",
    "signal_state_not_active": "signal_state becomes active",
    "not_in_entry_window": "entry_timing_state becomes entry_window",
    "strategy_core_not_ready": "strategy_core_gate becomes strategy_core_ready",
    "candidate_core_not_ready": "candidate core confidence is no longer late/source-blocked",
    "strategy_not_money_lane": "strategy is promoted into money-lane policy",
    "source_repair_required": "source/runtime repair is cleared and candidate formation can run on clean evidence",
    "source_context_replay": "source context replay/bypass is resolved and candidate formation can run on clean evidence",
    "source_preference_review_ready": "operator source-preference review is completed while TG stays suppressed",
    "core_market_not_confirming_strategy": "core_vs_market confirms strategy direction",
    "core_probability_too_low": "candidate core probability clears Telegram threshold",
    "review_only_low_core_bridge": "review bridge either graduates on stronger probability/weather or stays review-only",
    "core_market_edge_unconfirmed": "core-market edge becomes confirmed instead of review-only",
    "fallback_probability_surface": "fresh model probability surface replaces fallback-only probability context",
    "fragile_weather_context": "weather trust is no longer fragile or row stays review-only",
    "missing_candidate_bucket": "candidate bucket is formed from clean source/context inputs",
    "missing_candidate_price": "candidate market price is present and fresh",
    "market_already_moved": "fresh entry appears before market reprices",
    "gate_audit:telegram_probability_overconfidence_segment": "probability segment clears repair board or row has independent fresh confirmation",
}

NON_MODEL_QUALITY_BLOCKERS = {
    "source_repair_required",
    "source_context_replay",
    "source_preference_review_ready",
    "missing_candidate_bucket",
    "missing_candidate_price",
    "market_already_moved",
}

NON_MODEL_QUALITY_ENTRY_TIMING_STATES = {
    "late_hold",
    "too_late_entry",
}

MODEL_QUALITY_PRIORITY_BLOCKERS = (
    "review_only_low_core_bridge",
    "core_probability_too_low",
    "fallback_probability_surface",
)

SOURCE_PRIORITY_BLOCKERS = {
    "source_repair_required",
    "source_context_replay",
    "source_preference_review_ready",
}


def unblock_criterion(blockers: list[Mapping[str, str]]) -> str:
    criteria: list[str] = []
    for blocker in blockers:
        code = str(blocker.get("blocker") or "")
        if code in UNBLOCK_CRITERION_BY_BLOCKER:
            criteria.append(UNBLOCK_CRITERION_BY_BLOCKER[code])
        elif code.startswith("gate_audit:"):
            criteria.append("Telegram gate audit has zero safety issues")
    return "; ".join(dict.fromkeys(criteria)) if criteria else "candidate already satisfies Telegram blocker checks"


def model_quality_only(
    preflip: Mapping[str, Any],
    blockers: Sequence[Mapping[str, Any]],
) -> bool:
    entry_timing_state = str(preflip.get("entry_timing_state") or "").strip()
    if entry_timing_state in NON_MODEL_QUALITY_ENTRY_TIMING_STATES:
        return False
    for blocker in blockers:
        code = str(blocker.get("blocker") or "").strip()
        if code in NON_MODEL_QUALITY_BLOCKERS or code.startswith("gate_audit:"):
            return False
    return True


def preferred_model_quality_action(blockers: Sequence[Mapping[str, Any]]) -> str:
    blocker_map = {
        str(blocker.get("blocker") or "").strip(): str(blocker.get("next_action") or "").strip()
        for blocker in blockers
        if isinstance(blocker, Mapping)
    }
    for code in MODEL_QUALITY_PRIORITY_BLOCKERS:
        action = blocker_map.get(code) or ""
        if action:
            return action
    return ""


def telegram_blockers(
    preflip: Mapping[str, Any],
    gate: Mapping[str, Any],
    source_reliability: Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    blockers: list[dict[str, str]] = []
    alert_status = str(preflip.get("alert_status") or "")
    state = str(signal_state(preflip).get("status") or "")
    strategy_gate = str(preflip.get("strategy_core_gate") or "")
    entry_timing = str(preflip.get("entry_timing_state") or "")
    strategy = strategy_name(preflip)
    m = market(preflip)
    yes = safe_float(m.get("candidate_market_yes_price"))
    recent_lift = safe_float(m.get("candidate_recent_lift_move"))
    market_verdict = str(m.get("candidate_market_verdict") or "")
    market_status = str(m.get("market_compare_status") or "")
    candidate_core_confidence = str(m.get("candidate_core_confidence") or "")
    weather_trust = str(preflip.get("weather_trust_verdict") or "")
    review_only = bool(preflip.get("review_alert_candidate")) and not bool(preflip.get("telegram_alert_candidate"))
    low_core_bridge = has_low_core_bridge(preflip)
    fallback_probability_surface = has_fallback_probability_surface(preflip)
    primary_probability_low = has_primary_probability_low(preflip)
    core_blockers = [str(item) for item in preflip.get("strategy_core_blockers") or []]
    source_blocked = (
        str(preflip.get("brain_verdict") or "").strip() == "brain_blocked_source"
        or weather_brain_gate(preflip) == "blocked_by_weather_brain_repair"
        or any("core_blocked_source" in item or "brain_blocked_source" in item for item in core_blockers)
        or any(
            "core_blocked_source" in item or "brain_blocked_source" in item
            for item in [str(reason) for reason in signal_state(preflip).get("reasons") or []]
        )
    )
    source_context_replay = has_non_hard_source_context_replay(source_reliability)
    source_preference_review = has_source_preference_review_ready(source_reliability)
    background_source_repair = has_background_source_repair(source_reliability)
    source_context_replay_action = source_reliability_action(source_reliability)
    gate_issues = [
        str(issue.get("issue_code"))
        for issue in gate.get("issues") or []
        if isinstance(issue, Mapping) and issue.get("issue_code")
    ]

    if source_preference_review:
        blockers.append(
            blocker_row(
                "source_preference_review_ready",
                f"flow={source_reliability.get('current_flow_block_type') or 'unknown'} resolution={source_reliability.get('resolution_class') or 'unknown'}",
                str(source_reliability.get("next_evidence_gate") or "").strip()
                or source_context_replay_action
                or "complete operator source-preference review before Telegram readiness",
            )
        )
    elif source_context_replay:
        blockers.append(
            blocker_row(
                "source_context_replay",
                f"flow={source_reliability.get('current_flow_block_type') or 'unknown'} root_cause={source_reliability.get('root_cause') or 'unknown'}",
                source_context_replay_action or "repair source context replay before Telegram candidate selection",
            )
        )
    elif background_source_repair:
        blockers.append(
            blocker_row(
                "source_repair_required",
                f"flow={source_reliability.get('current_flow_block_type') or 'unknown'} root_cause={source_reliability.get('root_cause') or 'unknown'}",
                source_reliability_action(source_reliability) or "repair source/runtime context before Telegram candidate selection",
            )
        )
    elif source_blocked:
        blockers.append(
            blocker_row(
                "source_repair_required",
                f"brain_verdict={preflip.get('brain_verdict') or 'unknown'} weather_brain_gate={weather_brain_gate(preflip) or 'unknown'}",
                "repair source/runtime context before Telegram candidate selection",
            )
        )
    if fallback_probability_surface:
        blockers.append(
            blocker_row(
                "fallback_probability_surface",
                "candidate bucket still uses fallback_forecast_bucket_normal",
                "refresh model/Herbie probability surface before treating this row as Telegram-ready",
            )
        )
    if alert_status not in ACTIVE_PREFLIP_STATUSES:
        blockers.append(
            blocker_row(
                "not_active_pre_flip_shape",
                f"alert_status={alert_status or 'unknown'}",
                "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
            )
        )
    if state != "active":
        blockers.append(
            blocker_row(
                "signal_state_not_active",
                f"signal_state={state or 'unknown'}",
                "wait for model/core/market state to become active again",
            )
        )
    if entry_timing != "entry_window":
        blockers.append(
            blocker_row(
                "not_in_entry_window",
                f"entry_timing_state={entry_timing or 'unknown'}",
                "wait for a real entry window, not too-early or late-context",
            )
        )
    if strategy_gate != "strategy_core_ready":
        blockers.append(
            blocker_row(
                "strategy_core_not_ready",
                f"strategy_core_gate={strategy_gate or 'unknown'}",
                "repair upstream strategy/core confirmation before Telegram",
            )
        )
    if candidate_core_confidence in {"core_blocked_late", "core_blocked_source"}:
        blockers.append(
            blocker_row(
                "candidate_core_not_ready",
                f"candidate_core_confidence={candidate_core_confidence}",
                "wait for core confidence to leave late/source-blocked context before Telegram",
            )
        )
    if strategy_gate == "strategy_core_ready" and strategy and strategy not in MONEY_LANE_TG_STRATEGIES:
        blockers.append(
            blocker_row(
                "strategy_not_money_lane",
                f"strategy={strategy}",
                "keep in paper/review until this strategy is promoted into money lane",
            )
        )
    if "core_market_not_confirming_strategy" in core_blockers and not (
        source_blocked or source_preference_review or source_context_replay or background_source_repair
    ):
        blockers.append(
            blocker_row(
                "core_market_not_confirming_strategy",
                "strategy/core alignment lacks market confirmation",
                "improve core_vs_market confirmation or keep review-only",
            )
        )
    if not bool(preflip.get("telegram_alert_candidate")) and low_core_bridge:
        blockers.append(
            blocker_row(
                "review_only_low_core_bridge",
                f"review_bridge core_probability={m.get('candidate_core_probability')} yes={yes} market_status={market_status or 'unknown'}",
                "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
            )
        )
    elif (
        market_verdict == "core_probability_too_low"
        or "core_probability_too_low" in core_blockers
        or primary_probability_low
    ):
        blockers.append(
            blocker_row(
                "core_probability_too_low",
                (
                    f"core_probability={m.get('candidate_core_probability')} yes={yes}"
                    if m.get("candidate_core_probability") not in (None, "")
                    else "primary_probability_low inferred from pre-flip weather-brain blockers"
                ),
                "raise core probability quality before TG; do not bridge thin probability blindly",
            )
        )
    if market_verdict == "core_market_edge_unconfirmed":
        blockers.append(
            blocker_row(
                "core_market_edge_unconfirmed",
                f"core_probability={m.get('candidate_core_probability')} yes={yes}",
                "keep review-only until core_vs_market confirms the edge",
            )
        )
    if has_fragile_weather_context(preflip, weather_trust):
        blockers.append(
            blocker_row(
                "fragile_weather_context",
                f"weather_trust_verdict={weather_trust}",
                "keep fragile heating/weather rows in review until truth/evidence confirms them",
            )
        )
    if yes is None and not (source_blocked or source_preference_review or source_context_replay or background_source_repair):
        if market_status == "no_candidate_bucket":
            blockers.append(
                blocker_row(
                    "missing_candidate_bucket",
                    "candidate bucket not formed yet",
                    "repair candidate formation/source context before Telegram candidate selection",
                )
            )
        else:
            blockers.append(
                blocker_row(
                    "missing_candidate_price",
                    "candidate_market_yes_price missing",
                    "repair quote bridge before Telegram candidate selection",
                )
            )
    elif yes is not None and (
        yes >= 0.80 or (recent_lift is not None and recent_lift >= 0.35) or market_status == "market_already_prices_candidate_high"
    ):
        blockers.append(
            blocker_row(
                "market_already_moved",
                f"yes={yes} recent_lift={recent_lift}",
                "cancel TG; keep as after-fact learning only",
            )
        )
    for issue in gate_issues:
        if issue.startswith("telegram_allowed_") or issue.startswith("telegram_probability_"):
            blockers.append(
                blocker_row(
                    f"gate_audit:{issue}",
                    "gate audit found a safety issue",
                    "fix Telegram gate invariant before any send",
                )
            )
    return blockers


def row_state(preflip: Mapping[str, Any], blockers: list[Mapping[str, str]]) -> str:
    if preflip.get("telegram_alert_candidate") and not blockers:
        return "telegram_ready"
    if preflip.get("review_alert_candidate"):
        return "review_only"
    if preflip.get("telegram_alert_candidate") or str(preflip.get("alert_status") or "") in ACTIVE_PREFLIP_STATUSES:
        return "blocked_pre_flip"
    if blockers:
        return "observe_blocked"
    return "observe"


def primary_next_action(
    blockers: list[Mapping[str, str]],
    *,
    state: str,
    source_reliability: Mapping[str, Any] | None = None,
) -> str:
    if state in {"blocked_pre_flip", "observe_blocked"}:
        for blocker in blockers:
            if str(blocker.get("blocker") or "").strip() in SOURCE_PRIORITY_BLOCKERS:
                action = str(blocker.get("next_action") or "").strip()
                if action:
                    return action
        model_quality_action = preferred_model_quality_action(blockers)
        if model_quality_action:
            return model_quality_action
        preferred = preferred_non_hard_background_action(source_reliability)
        if preferred:
            return preferred
    return blockers[0]["next_action"] if blockers else "candidate can stay in TG path"


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    source_reliability_json: Path = SOURCE_RELIABILITY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_payload = read_json(preflip_json)
    gate_by_icao = by_icao(read_json(gate_audit_json))
    source_reliability_by_icao = by_icao(read_json(source_reliability_json))
    out_rows: list[dict[str, Any]] = []
    for preflip in rows(preflip_payload):
        icao = str(preflip.get("icao") or "").strip().upper()
        if not icao:
            continue
        blockers = telegram_blockers(
            preflip,
            gate_by_icao.get(icao, {}),
            source_reliability_by_icao.get(icao),
        )
        state = row_state(preflip, blockers)
        if state == "observe":
            continue
        m = market(preflip)
        out_rows.append(
            {
                "icao": icao,
                "city": preflip.get("city"),
                "local_date": preflip.get("local_date"),
                "row_state": state,
                "telegram_alert_candidate": bool(preflip.get("telegram_alert_candidate")),
                "review_alert_candidate": bool(preflip.get("review_alert_candidate")),
                "alert_status": preflip.get("alert_status"),
                "alert_score": preflip.get("alert_score"),
                "entry_timing_state": preflip.get("entry_timing_state"),
                "strategy_core_gate": preflip.get("strategy_core_gate"),
                "strategy": strategy_name(preflip),
                "candidate_bucket": preflip.get("candidate_next_bucket"),
                "candidate_core_probability": m.get("candidate_core_probability"),
                "candidate_probability_method": m.get("candidate_probability_method"),
                "candidate_core_confidence": m.get("candidate_core_confidence"),
                "candidate_market_yes_price": m.get("candidate_market_yes_price"),
                "candidate_market_verdict": m.get("candidate_market_verdict"),
                "candidate_recent_lift_move": m.get("candidate_recent_lift_move"),
                "weather_trust_verdict": preflip.get("weather_trust_verdict"),
                "blocker_count": len(blockers),
                "blockers": blockers,
                "primary_next_action": primary_next_action(
                    blockers,
                    state=state,
                    source_reliability=source_reliability_by_icao.get(icao),
                ),
                "telegram_unblock_criterion": unblock_criterion(blockers),
                "read_only": True,
                "preflip_model_quality_only": bool(preflip.get("model_quality_only")),
                "model_quality_only": model_quality_only(preflip, blockers),
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )

    state_order = {"telegram_ready": 0, "review_only": 1, "blocked_pre_flip": 2, "observe_blocked": 3}
    out_rows.sort(
        key=lambda row: (
            state_order.get(str(row.get("row_state")), 9),
            -int(row.get("alert_score") or 0),
            str(row.get("icao")),
        )
    )
    by_state = Counter(str(row.get("row_state")) for row in out_rows)
    by_blocker = Counter(
        str(blocker.get("blocker"))
        for row in out_rows
        for blocker in row.get("blockers") or []
    )
    review_rows = [row for row in out_rows if row.get("row_state") == "review_only"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_telegram_blocker_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "telegram_ready_rows": by_state.get("telegram_ready", 0),
            "review_only_rows": by_state.get("review_only", 0),
            "blocked_pre_flip_rows": by_state.get("blocked_pre_flip", 0),
            "by_row_state": dict(by_state),
            "by_blocker": dict(by_blocker),
            "review_icaos": [str(row.get("icao")) for row in review_rows],
            "top_next_action": review_rows[0].get("primary_next_action") if review_rows else "wait for a true TG-ready row",
        },
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "gate_audit_json": str(gate_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Telegram Blocker Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. Explains Telegram blockers; does not send alerts.",
        "",
        f"- Telegram-ready rows: **{summary.get('telegram_ready_rows')}**",
        f"- Review-only rows: **{summary.get('review_only_rows')}**",
        f"- Blocked pre-flip rows: **{summary.get('blocked_pre_flip_rows')}**",
        f"- Review ICAO: `{summary.get('review_icaos')}`",
        f"- By blocker: `{summary.get('by_blocker')}`",
        "",
        "| State | ICAO | Status | Score | Gate | Strategy | Yes | Core p | Main blocker | Next action | Unblock criterion |",
        "|---|---:|---|---:|---|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = row.get("blockers") if isinstance(row.get("blockers"), list) else []
        main = blockers[0].get("blocker") if blockers and isinstance(blockers[0], Mapping) else ""
        lines.append(
            "| {state} | `{icao}` | {status} | {score} | {gate} | {strategy} | {yes} | {core} | {main} | {next_action} | {criterion} |".format(
                state=row.get("row_state"),
                icao=row.get("icao"),
                status=row.get("alert_status"),
                score=row.get("alert_score"),
                gate=row.get("strategy_core_gate"),
                strategy=row.get("strategy"),
                yes=row.get("candidate_market_yes_price"),
                core=row.get("candidate_core_probability"),
                main=main,
                next_action=row.get("primary_next_action"),
                criterion=row.get("telegram_unblock_criterion"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "row_state",
    "icao",
    "city",
    "local_date",
    "alert_status",
    "alert_score",
    "entry_timing_state",
    "strategy_core_gate",
    "strategy",
    "candidate_bucket",
    "candidate_core_probability",
    "candidate_probability_method",
    "candidate_core_confidence",
    "candidate_market_yes_price",
    "candidate_market_verdict",
    "candidate_recent_lift_move",
    "weather_trust_verdict",
    "blocker_count",
    "primary_next_action",
    "telegram_unblock_criterion",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_telegram_blocker_board(
    *,
    preflip_json: Path = PREFLIP_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(preflip_json=preflip_json, gate_audit_json=gate_audit_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_telegram_blocker_board()
    print(f"weather_brain_telegram_blocker_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
