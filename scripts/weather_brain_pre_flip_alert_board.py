#!/usr/bin/env python3
"""Weather-first pre-flip alert board for bucket helicopter conditions.

This is a model-quality/operator alert surface. It reads weather brain/core
state and historical helicopter evidence, but never places orders, changes live
flags, or changes risk limits.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
WEATHER_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
PROFILE_JSON = ANALYSIS_DIR / "weather_brain_city_profile_board.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
HELICOPTER_MATRIX_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
WATCH_EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
CORE_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
STRATEGY_ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.csv"

ACTIVE_HEATING_PATHS = {"building", "accelerating"}
SUPPORTIVE_WEATHER = {"supports_early_heating_path", "weather_context_watch"}
SUPPRESSIVE_WEATHER = {"weather_warns_against_bucket_chase"}
ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
BUCKET_HOLD_SIGNAL_STATUSES = {"bucket_hold_watch", "bucket_hold_strong"}
BUCKET_HOLD_WAITING_STATUS = "bucket_hold_waiting_near_peak"
STRATEGY_READY_GATES = {
    "weather_brain_primary_aligned",
    "weather_brain_runner_supported",
    "profile_supports_upper_no_caution",
    "weather_brain_bucket_hold_supported",
}
ENTRY_WATCH_STRATEGIES = {"printed_bucket_market_lag_v2", "pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
UPPER_NO_DIRECTIONAL_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
MARKET_STRATEGY_STANCES = {
    "market_already_prices_candidate_high",
    "market_leaning_to_candidate",
}
ENTRY_WINDOW_PHASES = {"morning_build", "late_morning", "afternoon_build", "pre_peak"}
ENTRY_WINDOW_PATHS = {"building", "accelerating"}
DIRECTIONAL_UPPER_NO_CORE_PROB_MIN = 0.20
DIRECTIONAL_UPPER_NO_YES_MAX = 0.30
FRAGILE_EARLY_TG_WEATHER = {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}
LOW_CORE_BRIDGE_PREFIXES = (
    "aligned_upper_no_low_core_bridge:",
    "directional_upper_no_low_core_bridge:",
)
SOFT_UPPER_NO_PREFIX = "upper_no_soft_gate:"
REVIEW_ONLY_DUST_YES_MAX = 0.01
# Telegram is the money-lane surface, not the broad research lane.
# Keep only the current top strategies here; other promising shapes can stay
# in paper/review until they earn their way back into the money lane.
MONEY_LANE_TG_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}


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


def market_rows_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def strategy_rows_by_icao(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao = str(row.get("weather_brain_icao") or row.get("icao") or "").strip().upper()
        if icao:
            out.setdefault(icao, []).append(row)
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def evidence_counts(*payloads: Mapping[str, Any]) -> dict[str, Counter[str]]:
    out: dict[str, Counter[str]] = {}
    for payload in payloads:
        for row in rows(payload):
            icao = str(row.get("icao") or "").strip().upper()
            if not icao:
                continue
            counter = out.setdefault(icao, Counter())
            for key in (
                row.get("verdict"),
                row.get("outcome"),
                row.get("promotion_bucket"),
                row.get("evidence_outcome"),
            ):
                if key:
                    counter[str(key)] += 1
    return out


def runner_candidates(brain: Mapping[str, Any], primary: int | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for item in brain.get("runner_up_buckets") or []:
        if not isinstance(item, Mapping):
            continue
        bucket = bucket_int(item.get("bucket"))
        if bucket is None:
            continue
        roles = set(listify(item.get("roles")))
        support = set(listify(item.get("support")))
        probability = safe_float(item.get("probability"))
        direction = 0 if primary is None else bucket - primary
        is_next = direction > 0 and (
            "next_threshold" in roles
            or "heating_path_threshold" in support
            or (direction == 1 and probability is not None and probability >= 0.16)
        )
        if not is_next:
            continue
        candidates.append(
            {
                "bucket": bucket,
                "probability": probability,
                "roles": sorted(roles),
                "support": sorted(support),
                "direction": direction,
            }
        )
    candidates.sort(key=lambda row: (row.get("direction") or 99, -(row.get("probability") or 0.0), row.get("bucket") or 0))
    return candidates


def market_comparison(
    *,
    market_rows: Sequence[Mapping[str, Any]],
    local_date: Any,
    primary: int | None,
    candidate_bucket: Any,
) -> dict[str, Any]:
    candidate = bucket_int(candidate_bucket)
    date_text = str(local_date or "")

    def find_bucket(bucket: int | None) -> Mapping[str, Any]:
        if bucket is None:
            return {}
        same_day = [
            row
            for row in market_rows
            if str(row.get("local_date") or "") == date_text and bucket_int(row.get("bucket") or row.get("bucket_c")) == bucket
        ]
        if same_day:
            same_day.sort(key=lambda row: str(row.get("quote_timestamp_utc") or row.get("timestamp_utc") or ""), reverse=True)
            return same_day[0]
        any_day = [row for row in market_rows if bucket_int(row.get("bucket") or row.get("bucket_c")) == bucket]
        return any_day[0] if any_day else {}

    primary_row = find_bucket(primary)
    candidate_row = find_bucket(candidate)
    row = candidate_row or primary_row
    yes = safe_float(candidate_row.get("market_yes_price") or candidate_row.get("yes_price"))
    no = safe_float(candidate_row.get("market_no_price") or candidate_row.get("no_price"))
    core_probability = safe_float(candidate_row.get("core_probability"))
    edge = safe_float(candidate_row.get("core_minus_yes_edge") or candidate_row.get("edge"))
    primary_yes = safe_float(primary_row.get("market_yes_price") or primary_row.get("yes_price"))
    if candidate is None:
        stance = "no_candidate_bucket"
    elif not candidate_row:
        stance = "candidate_not_quoted"
    elif yes is None:
        stance = "candidate_quote_missing_price"
    elif yes >= 0.85:
        stance = "market_already_prices_candidate_high"
    elif yes >= 0.55:
        stance = "market_leaning_to_candidate"
    elif yes >= 0.25:
        stance = "market_watching_candidate"
    else:
        stance = "market_not_pricing_candidate_yet"
    return {
        "market_compare_status": stance,
        "market_unit": row.get("market_unit"),
        "market_event_url": row.get("event_url") or row.get("polymarket_url"),
        "candidate_market_yes_price": yes,
        "candidate_market_no_price": no,
        "candidate_core_probability": core_probability,
        "candidate_core_minus_yes_edge": edge,
        "candidate_market_verdict": candidate_row.get("market_verdict"),
        "candidate_quote_timestamp_utc": candidate_row.get("quote_timestamp_utc") or candidate_row.get("timestamp_utc"),
        "candidate_quote_active": candidate_row.get("quote_active") if "quote_active" in candidate_row else candidate_row.get("active"),
        "candidate_quote_closed": candidate_row.get("quote_closed") if "quote_closed" in candidate_row else candidate_row.get("closed"),
        "candidate_recent_lift_move": candidate_row.get("recent_lift_move"),
        "candidate_recent_price_path": candidate_row.get("recent_price_path"),
        "primary_market_yes_price": primary_yes,
    }


def strategy_core_gate(
    *,
    strategy_rows: Sequence[Mapping[str, Any]],
    candidate_bucket: Any,
    market: Mapping[str, Any],
) -> dict[str, Any]:
    candidate = bucket_int(candidate_bucket)
    all_rows = [row for row in strategy_rows if isinstance(row, Mapping)]
    aligned = [
        row
        for row in all_rows
        if bucket_int(row.get("strategy_bucket")) == candidate
        and str(row.get("weather_brain_gate") or "") in STRATEGY_READY_GATES
        and row.get("strategy_bucket_weather_supported") is not False
    ]
    aligned.sort(key=lambda row: int(row.get("alignment_score") or 0), reverse=True)
    best = aligned[0] if aligned else {}
    soft_upper_no_rows = [
        row
        for row in all_rows
        if bucket_int(row.get("strategy_bucket")) == candidate
        and str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
        and str(row.get("side") or "").upper() == "NO"
        and str(row.get("weather_brain_gate") or "") in {"runner_visible_but_brain_uncertain", "primary_visible_but_brain_uncertain", "profile_supports_upper_no_caution"}
        and str(row.get("strategy_decision") or "") not in {"blocked_by_filter", "blocked_by_strategy_rule"}
    ]
    soft_upper_no_rows.sort(key=lambda row: int(row.get("alignment_score") or 0), reverse=True)
    soft_upper_no = soft_upper_no_rows[0] if soft_upper_no_rows else {}
    directional_upper_no_rows = [
        row
        for row in all_rows
        if str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
        and str(row.get("side") or "").upper() == "NO"
        and candidate is not None
        and (bucket_int(row.get("strategy_bucket")) or -10**9) > candidate
        and str(row.get("strategy_decision") or "") not in {"blocked_by_filter", "blocked_by_strategy_rule"}
    ]
    directional_upper_no_rows.sort(
        key=lambda row: (
            bucket_int(row.get("strategy_bucket")) - candidate if candidate is not None and bucket_int(row.get("strategy_bucket")) is not None else 10**9,
            -int(row.get("alignment_score") or 0),
            -int(row.get("strategy_score") or 0),
        )
    )
    directional_upper_no = directional_upper_no_rows[0] if directional_upper_no_rows else {}
    core_probability = safe_float(market.get("candidate_core_probability"))
    core_edge = safe_float(market.get("candidate_core_minus_yes_edge"))
    market_status = str(market.get("market_compare_status") or "")
    market_verdict = str(market.get("candidate_market_verdict") or "")
    reasons: list[str] = []
    blockers: list[str] = []
    if best:
        reasons.append(f"strategy_gate:{best.get('weather_brain_gate')}")
    elif soft_upper_no:
        reasons.append(f"upper_no_soft_gate:{soft_upper_no.get('weather_brain_gate')}")
    elif directional_upper_no:
        reasons.append(f"directional_upper_no_strategy:{directional_upper_no.get('strategy')}")
        gap = None
        strategy_bucket = bucket_int(directional_upper_no.get("strategy_bucket"))
        if candidate is not None and strategy_bucket is not None:
            gap = strategy_bucket - candidate
        if gap is not None:
            reasons.append(f"upper_no_gap:{gap}")
    else:
        blockers.append("no_strategy_bucket_alignment")
    best_support = best or soft_upper_no
    support_row = best_support or directional_upper_no
    best_gate = str(best_support.get("weather_brain_gate") or "")
    best_strategy = str(best_support.get("strategy") or "")
    best_side = str(best_support.get("side") or "").upper()
    market_yes = safe_float(market.get("candidate_market_yes_price"))
    recent_lift = safe_float(market.get("candidate_recent_lift_move"))
    strategy_blockers = " ".join(str(item) for item in (support_row.get("strategy_blockers") or []))
    directional_upper_no_bridge_candidate = (
        bool(directional_upper_no)
        and market_verdict == "core_probability_too_low"
        and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate"}
        and core_probability is not None
        and core_probability >= DIRECTIONAL_UPPER_NO_CORE_PROB_MIN
        and market_yes is not None
        and market_yes <= DIRECTIONAL_UPPER_NO_YES_MAX
    )
    aligned_upper_no_bridge_candidate = (
        bool(best_support)
        and best_strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
        and best_side == "NO"
        and market_verdict == "core_probability_too_low"
        and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate"}
        and core_probability is not None
        and core_probability >= DIRECTIONAL_UPPER_NO_CORE_PROB_MIN
        and market_yes is not None
        and market_yes <= DIRECTIONAL_UPPER_NO_YES_MAX
    )
    if best_gate == "weather_brain_bucket_hold_supported" and (
        market_verdict == "after_fact_price"
        or market_status == "market_already_prices_candidate_high"
        or (market_yes is not None and market_yes >= 0.80)
        or (market_yes is not None and market_yes >= 0.50)
        or (recent_lift is not None and recent_lift >= 0.35)
        or "price_too_high" in strategy_blockers
    ):
        blockers.append("bucket_hold_after_fact_market_already_moved")
        return {
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": reasons,
            "strategy_core_blockers": blockers,
            "strategy_alignment": {
                "icao": best.get("icao"),
                "source_board": best.get("source_board"),
                "strategy": best.get("strategy"),
                "side": best.get("side"),
                "strategy_bucket": best.get("strategy_bucket"),
                "weather_brain_gate": best.get("weather_brain_gate"),
                "alignment_score": best.get("alignment_score"),
                "alignment_reason": best.get("alignment_reason"),
            },
        }
    core_ok = False
    upper_no_low_core_bridge_ok = False
    if core_probability is not None and core_probability >= 0.35:
        core_ok = True
        reasons.append(f"core_probability:{core_probability:.3f}")
    elif core_edge is not None and core_edge >= 0.08:
        core_ok = True
        reasons.append(f"core_edge:{core_edge:.3f}")
    elif (
        directional_upper_no
        and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate"}
        and core_probability is not None
        and core_probability >= 0.30
    ):
        core_ok = True
        reasons.append(f"directional_upper_no_core_watch:{market_status}:{core_probability:.3f}")
    elif market_status in MARKET_STRATEGY_STANCES and core_probability is not None and core_probability >= 0.30:
        core_ok = True
        reasons.append(f"market_and_core_watch:{market_status}:{core_probability:.3f}")
    elif directional_upper_no_bridge_candidate:
        core_ok = True
        upper_no_low_core_bridge_ok = True
        reasons.append(f"directional_upper_no_low_core_bridge:{market_yes:.3f}:{core_probability:.3f}")
    elif aligned_upper_no_bridge_candidate:
        core_ok = True
        upper_no_low_core_bridge_ok = True
        reasons.append(f"aligned_upper_no_low_core_bridge:{market_yes:.3f}:{core_probability:.3f}")
    else:
        blockers.append("core_market_not_confirming_strategy")
    if core_ok and directional_upper_no_bridge_candidate and not any(str(item).startswith("directional_upper_no_low_core_bridge:") for item in reasons):
        upper_no_low_core_bridge_ok = True
        reasons.append(f"directional_upper_no_low_core_bridge:{market_yes:.3f}:{core_probability:.3f}")
    if core_ok and aligned_upper_no_bridge_candidate and not any(str(item).startswith("aligned_upper_no_low_core_bridge:") for item in reasons):
        upper_no_low_core_bridge_ok = True
        reasons.append(f"aligned_upper_no_low_core_bridge:{market_yes:.3f}:{core_probability:.3f}")
    if market_verdict == "core_probability_too_low" and not upper_no_low_core_bridge_ok:
        core_ok = False
        blockers.append("core_probability_too_low")

    fallback_candidates = [
        row
        for row in all_rows
        if str(row.get("strategy") or "") in ENTRY_WATCH_STRATEGIES
        and str(row.get("decision") or row.get("strategy_decision") or "") in {"watch_only", "blocked_by_source"}
    ]
    fallback_candidates.sort(
        key=lambda row: (
            0 if str(row.get("strategy") or "") == "printed_bucket_market_lag_v2" else 1,
            -int(row.get("decision_score") or row.get("strategy_score") or 0),
        )
    )
    fallback = fallback_candidates[0] if fallback_candidates else {}
    allow_entry_window_watch = (
        not best
        and bool(fallback)
        and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate", "market_leaning_to_candidate"}
    )
    if (
        not best
        and directional_upper_no
        and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate", "market_leaning_to_candidate"}
    ):
        allow_entry_window_watch = True
    if not best and fallback and market_verdict == "core_probability_too_low":
        blockers = [item for item in blockers if item != "core_probability_too_low"]
    directional_ready = bool(directional_upper_no) and core_ok and market_status in {"market_not_pricing_candidate_yet", "market_watching_candidate", "market_leaning_to_candidate"}
    status = (
        "strategy_core_ready"
        if (best_support and core_ok) or directional_ready
        else ("strategy_entry_window_watch" if allow_entry_window_watch else "weather_only_watch")
    )
    if status == "strategy_entry_window_watch":
        watch_source = soft_upper_no or fallback or directional_upper_no
        reasons = [f"entry_window_strategy:{watch_source.get('strategy')}"]
        decision_value = watch_source.get("decision") or watch_source.get("strategy_decision")
        if decision_value:
            reasons.append(f"entry_window_decision:{decision_value}")
        strategy_bucket = bucket_int(watch_source.get("strategy_bucket"))
        if strategy_bucket is not None and candidate is not None and strategy_bucket > candidate:
            reasons.append(f"entry_window_upper_no_above_runner:{strategy_bucket}")
        blockers = [item for item in blockers if item != "no_strategy_bucket_alignment"]
    elif status == "strategy_core_ready" and not best_support and directional_upper_no:
        reasons.append(f"entry_window_upper_no_above_runner:{directional_upper_no.get('strategy_bucket')}")
        blockers = [item for item in blockers if item != "no_strategy_bucket_alignment"]
    return {
        "strategy_core_gate": status,
        "strategy_core_reasons": reasons,
        "strategy_core_blockers": blockers,
        "strategy_alignment": {
            "icao": (best_support or directional_upper_no or fallback).get("icao"),
            "source_board": (best_support or directional_upper_no or fallback).get("source_board"),
            "strategy": (best_support or directional_upper_no or fallback).get("strategy"),
            "side": (best_support or directional_upper_no or fallback).get("side"),
            "strategy_bucket": (best_support or directional_upper_no or fallback).get("strategy_bucket"),
            "weather_brain_gate": (best_support or directional_upper_no or fallback).get("weather_brain_gate"),
            "alignment_score": (best_support or directional_upper_no or fallback).get("alignment_score"),
            "alignment_reason": (
                (best_support or directional_upper_no or fallback).get("alignment_reason")
                or (fallback.get("decision_reason") if fallback else None)
            ),
        }
        if best_support or directional_upper_no or fallback
        else {},
    }


def has_low_core_bridge(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(LOW_CORE_BRIDGE_PREFIXES)
        for reason in reasons
    )


def has_soft_upper_no_gate(strategy_gate: Mapping[str, Any]) -> bool:
    reasons = strategy_gate.get("strategy_core_reasons")
    if not isinstance(reasons, list):
        return False
    return any(
        isinstance(reason, str) and reason.startswith(SOFT_UPPER_NO_PREFIX)
        for reason in reasons
    )


UPPER_NO_LINKAGE_GATES = {
    "runner_visible_but_brain_uncertain",
    "primary_visible_but_brain_uncertain",
    "profile_supports_upper_no_caution",
}


def linkage_strategy_alignment(
    *,
    strategy_rows: Sequence[Mapping[str, Any]],
    primary_bucket: int | None,
    raw_candidate_bucket: int | None,
    local_date: Any,
) -> dict[str, Any]:
    """Pick a strategy row for diagnostics when the strict gate did not align one."""

    rows_ = [row for row in strategy_rows if isinstance(row, Mapping)]
    local_date_str = str(local_date or "").strip()
    if local_date_str:
        current_rows = [
            row
            for row in rows_
            if not str(row.get("local_date") or "").strip()
            or str(row.get("local_date") or "").strip() == local_date_str
        ]
        rows_ = current_rows or rows_

    def score(row: Mapping[str, Any]) -> tuple[int, int, int]:
        return (
            int(row.get("alignment_score") or 0),
            int(row.get("strategy_score") or row.get("decision_score") or 0),
            0 if str(row.get("source_board") or "") == "strategy_decision_board" else -1,
        )

    if raw_candidate_bucket is None and primary_bucket is not None:
        directional_rows = [
            row
            for row in rows_
            if str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
            and str(row.get("side") or "").upper() == "NO"
            and bucket_int(row.get("strategy_bucket")) is not None
            and bucket_int(row.get("strategy_bucket")) > primary_bucket
            and str(row.get("weather_brain_gate") or "") in UPPER_NO_LINKAGE_GATES
            and str(row.get("strategy_decision") or row.get("decision") or "")
            not in {"blocked_by_filter", "blocked_by_strategy_rule"}
        ]
        directional_rows.sort(
            key=lambda row: (
                bucket_int(row.get("strategy_bucket")) - primary_bucket,
                -score(row)[0],
                -score(row)[1],
                score(row)[2],
            )
        )
        if directional_rows:
            return dict(directional_rows[0])

        primary_rows = [
            row
            for row in rows_
            if bucket_int(row.get("strategy_bucket")) == primary_bucket
            and str(row.get("strategy") or "")
            not in {"thermal_observation", "source_conflict_block"}
        ]
        primary_rows.sort(key=score, reverse=True)
        if primary_rows:
            return dict(primary_rows[0])

    return {}


def bucket_linkage_detail(
    *,
    status: str,
    primary_bucket: int | None,
    raw_candidate_bucket: int | None,
    strategy_gate: Mapping[str, Any],
    strategy_rows: Sequence[Mapping[str, Any]] | None = None,
    local_date: Any = None,
) -> dict[str, Any]:
    alignment = strategy_gate.get("strategy_alignment")
    alignment = alignment if isinstance(alignment, Mapping) else {}
    if not bucket_int(alignment.get("strategy_bucket")) and strategy_rows:
        alignment = linkage_strategy_alignment(
            strategy_rows=strategy_rows,
            primary_bucket=primary_bucket,
            raw_candidate_bucket=raw_candidate_bucket,
            local_date=local_date,
        ) or alignment
    strategy_bucket = bucket_int(alignment.get("strategy_bucket"))
    strategy = str(alignment.get("strategy") or "")
    side = str(alignment.get("side") or "").upper()
    gate = str(alignment.get("weather_brain_gate") or "")
    reasons = [str(item) for item in strategy_gate.get("strategy_core_reasons") or []]

    intentional_directional = (
        raw_candidate_bucket is None
        and strategy_bucket is not None
        and strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
        and side == "NO"
        and any(
            reason.startswith("directional_upper_no_strategy:")
            or reason.startswith("entry_window_upper_no_above_runner:")
            for reason in reasons
        )
        or (
            raw_candidate_bucket is None
            and strategy_bucket is not None
            and primary_bucket is not None
            and strategy_bucket > primary_bucket
            and strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
            and side == "NO"
            and (
                str(strategy_gate.get("strategy_core_gate") or "") in {"strategy_entry_window_watch", "strategy_core_ready"}
                or gate in UPPER_NO_LINKAGE_GATES
            )
        )
    )
    if raw_candidate_bucket is not None:
        candidate_bucket = raw_candidate_bucket
        source = "bucket_hold_primary" if status.startswith("bucket_hold") else "runner_next"
    elif intentional_directional:
        candidate_bucket = strategy_bucket
        source = "directional_strategy_bucket"
    else:
        candidate_bucket = None
        source = "missing_candidate"

    if strategy_bucket is None:
        link_status = "missing_strategy_bucket"
    elif candidate_bucket is not None and candidate_bucket == strategy_bucket:
        link_status = "candidate_aligned"
    elif raw_candidate_bucket is not None and strategy_bucket > raw_candidate_bucket:
        link_status = "strategy_above_candidate"
    elif raw_candidate_bucket is not None:
        link_status = "primary_fallback_mismatch"
    elif primary_bucket is not None and primary_bucket == strategy_bucket:
        link_status = "primary_fallback_aligned"
    elif primary_bucket is not None:
        link_status = "primary_fallback_mismatch"
    else:
        link_status = "missing_candidate"

    return {
        "candidate_next_bucket": candidate_bucket,
        "raw_candidate_next_bucket": raw_candidate_bucket,
        "candidate_bucket_source": source,
        "candidate_bucket_link_status": link_status,
        "strategy_alignment_bucket": strategy_bucket,
    }


def weather_brake(profile: Mapping[str, Any], weather: Mapping[str, Any]) -> str:
    moisture = str(profile.get("moisture_profile") or "")
    water = str(profile.get("water_proximity") or "")
    head_bias = str(profile.get("head_bias") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    precip = str(weather.get("precip_signal") or "")
    moisture_signal = str(weather.get("moisture_signal") or "")
    cloud = str(weather.get("cloud_signal") or "")
    if precip == "precip_heating_block":
        return "precip_brake"
    if weather_trust in SUPPRESSIVE_WEATHER and moisture_signal == "humid_heating_suppression":
        return "humid_weather_brake"
    if head_bias == "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout":
        return "city_profile_upper_chase_brake"
    if water in {"coastal_or_marine", "lake_or_big_water_influence"} and cloud == "cloud_suppression":
        return "water_cloud_brake"
    if moisture == "humid" and cloud == "cloud_suppression":
        return "humid_cloud_brake"
    return "no_hard_weather_brake"


def score_row(
    *,
    brain: Mapping[str, Any],
    gap: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    profile: Mapping[str, Any],
    evidence: Counter[str],
) -> tuple[int, list[str], list[str], str, Mapping[str, Any] | None]:
    score = 0
    support: list[str] = []
    blockers: list[str] = []
    primary = bucket_int(brain.get("primary_bucket"))
    runners = runner_candidates(brain, primary)
    candidate = runners[0] if runners else None
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    distance = safe_float(heat.get("distance_to_next_bucket"))
    required_rate = safe_float(heat.get("required_rate_to_next_bucket"))
    warm30 = safe_float(heat.get("warm_rate_30m_c_h"))
    warm60 = safe_float(heat.get("warm_rate_60m_c_h"))
    gap_priority = str(gap.get("priority") or "P2")
    brain_verdict = str(brain.get("brain_verdict") or "")
    brake = weather_brake(profile, weather)

    if candidate:
        score += 20
        support.append(f"next_runner:{candidate.get('bucket')}")
    else:
        blockers.append("no_next_threshold_runner")
    if heating_path in ACTIVE_HEATING_PATHS:
        score += 20
        support.append(f"heating_path:{heating_path}")
    else:
        blockers.append(f"heating_path_not_active:{heating_path or 'unknown'}")
    if distance is not None and distance <= 0.8:
        score += 18
        support.append(f"distance_to_next:{distance:.2f}")
    elif distance is not None and distance <= 1.2:
        score += 10
        support.append(f"distance_watch:{distance:.2f}")
    else:
        blockers.append("distance_to_next_too_wide")
    if warm60 is not None and required_rate is not None and warm60 >= required_rate:
        score += 16
        support.append(f"warm60_covers_required:{warm60:.2f}>={required_rate:.2f}")
    elif warm30 is not None and required_rate is not None and warm30 >= required_rate:
        score += 10
        support.append(f"warm30_covers_required:{warm30:.2f}>={required_rate:.2f}")
    else:
        blockers.append("warm_rate_below_required_or_missing")
    if weather_trust in SUPPORTIVE_WEATHER:
        score += 12
        support.append(f"weather:{weather_trust}")
    elif weather_trust == "fragile_heating_path_weather_risk":
        score += 4
        support.append("weather_fragile_watch")
    else:
        blockers.append(f"weather_not_supportive:{weather_trust or 'unknown'}")
    if brake == "no_hard_weather_brake":
        score += 8
        support.append("no_hard_weather_brake")
    else:
        score -= 12
        blockers.append(brake)
    if gap_priority in {"P0", "P1"}:
        score -= 20
        blockers.append(f"active_brain_repair:{gap_priority}")
    if brain_verdict in {"brain_primary_bucket_focus", "brain_primary_with_neighbor_watch", "brain_weather_watch"}:
        score += 8
        support.append(f"brain_claim:{brain_verdict}")
    elif brain_verdict == "brain_pre_peak_runner_watch":
        support.append("brain_pre_peak_runner_watch_only")
        blockers.append("brain_context:brain_pre_peak_runner_watch")
    elif brain_verdict == "brain_uncertain":
        support.append("brain_uncertain_keeps_watch")
    else:
        blockers.append(f"brain_context:{brain_verdict or 'unknown'}")
    historical = sum(evidence.values())
    if historical:
        score += min(8, historical * 2)
        support.append(f"similarity_memory:{historical}")
    return max(0, min(100, int(round(score)))), support, blockers, brake, candidate


def status_for(score: int, blockers: Sequence[str], candidate: Mapping[str, Any] | None) -> str:
    hard_blockers = [
        item
        for item in blockers
        if item.startswith("active_brain_repair")
        or item
        in {
            "no_next_threshold_runner",
            "precip_brake",
            "humid_weather_brake",
            "city_profile_upper_chase_brake",
        }
        or item.startswith("heating_path_not_active")
        or item.startswith("weather_not_supportive:late_weather_context_only")
        or item == "brain_context:brain_late_context"
        or item == "brain_context:brain_pre_peak_runner_watch"
    ]
    if hard_blockers or candidate is None:
        return "observe_only"
    if score >= 78:
        return "pre_flip_strong"
    if score >= 62:
        return "pre_flip_watch"
    if score >= 45:
        return "weather_watch"
    return "observe_only"


def near_peak_confirmation(
    *,
    brain: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    blockers: Sequence[str],
) -> dict[str, Any]:
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    warm30 = safe_float(heat.get("warm_rate_30m_c_h"))
    warm60 = safe_float(heat.get("warm_rate_60m_c_h"))
    runner_gap = safe_float(brain.get("surface_runner_gap")) or 0.0
    core_confidence = str(brain.get("core_confidence") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    blocker_set = {str(item) for item in blockers}

    temp_near_max = (
        (hours_to_peak is not None and hours_to_peak <= 0.75)
        or (
            hours_to_peak is None
            and (
                heating_path in {"peak_locked", "stalling"}
                or phase in {"near_peak", "past_peak", "closeout"}
            )
        )
    )
    warming_slows = (
        heating_path in {"peak_locked", "stalling"}
        or (warm60 is not None and abs(warm60) <= 0.45)
        or (warm30 is not None and abs(warm30) <= 0.60)
    )
    neighbor_not_rising = runner_gap >= 0.15 and not any(item.startswith("runner_too_close:") for item in blocker_set)
    core_stable = core_confidence not in {"core_blocked_late", "core_blocked_source", "core_confidence_low"}
    no_clear_weather_upside = (
        heating_path not in {"building", "accelerating"}
        and weather_trust not in {"supports_early_heating_path"}
        and not any(item.startswith("bucket_hold_too_early_before_peak:") for item in blocker_set)
    )
    components = {
        "temp_near_max": temp_near_max,
        "warming_slows": warming_slows,
        "neighbor_not_rising": neighbor_not_rising,
        "core_stable": core_stable,
        "no_clear_weather_upside": no_clear_weather_upside,
    }
    missing = [name for name, ok in components.items() if not ok]
    return {
        "near_peak_confirmation_state": "confirmed_bucket_hold" if not missing else "waiting_near_peak_confirmation",
        "near_peak_confirmation_passed": not missing,
        "near_peak_confirmation_missing": missing,
        "near_peak_confirmation_components": components,
    }


def bucket_hold_candidate(
    *,
    brain: Mapping[str, Any],
    gap: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    evidence: Counter[str],
) -> tuple[int, list[str], list[str], dict[str, Any]]:
    score = 0
    support: list[str] = []
    blockers: list[str] = []
    primary = bucket_int(brain.get("primary_bucket"))
    best_prob = safe_float(brain.get("best_probability")) or 0.0
    runner_gap = safe_float(brain.get("surface_runner_gap")) or 0.0
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    temperature_phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))
    weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
    brain_verdict = str(brain.get("brain_verdict") or "")
    core_confidence = str(brain.get("core_confidence") or "")
    gap_priority = str(gap.get("priority") or "P2")
    role = brain.get("primary_bucket_role") if isinstance(brain.get("primary_bucket_role"), Mapping) else {}
    role_names = {str(item) for item in (role.get("roles") or [])}

    if primary is None:
        blockers.append("missing_primary_bucket")
    else:
        score += 12
        support.append(f"primary_bucket:{primary}")
    if brain_verdict == "brain_bucket_hold_market_catchup":
        score += 24
        support.append("brain_bucket_hold_market_catchup")
    else:
        blockers.append(f"brain_context:{brain_verdict or 'unknown'}")
    if heating_path in {"peak_locked", "stalling"}:
        score += 16
        support.append(f"bucket_hold_phase:{heating_path}")
    else:
        blockers.append(f"not_bucket_hold_phase:{heating_path or 'unknown'}")
    if core_confidence in {"core_blocked_late", "core_blocked_source", "core_confidence_low"}:
        blockers.append(f"core_not_bucket_hold_ready:{core_confidence}")
    if temperature_phase in {"morning_build", "pre_peak"} and hours_to_peak is not None and hours_to_peak > 0.75:
        blockers.append(f"bucket_hold_too_early_before_peak:{hours_to_peak:.2f}h")
    if "observed_day_max" in role_names or "current_trace" in role_names:
        score += 14
        support.append("temperature_trace_supports_primary")
    else:
        blockers.append("primary_not_trace_supported")
    if best_prob >= 0.55:
        score += 18
        support.append(f"primary_probability:{best_prob:.3f}")
    elif best_prob >= 0.45:
        score += 12
        support.append(f"primary_probability_watch:{best_prob:.3f}")
    else:
        blockers.append(f"primary_probability_low:{best_prob:.3f}")
    if runner_gap >= 0.25:
        score += 14
        support.append(f"runner_gap:{runner_gap:.3f}")
    elif runner_gap >= 0.15:
        score += 8
        support.append(f"runner_gap_watch:{runner_gap:.3f}")
    else:
        blockers.append(f"runner_too_close:{runner_gap:.3f}")
    if weather_trust in {"late_weather_context_only", "weather_context_watch", "supports_early_heating_path"}:
        score += 6
        support.append(f"weather_context:{weather_trust}")
    elif weather_trust in SUPPRESSIVE_WEATHER:
        score -= 8
        blockers.append(f"weather_suppresses_hold:{weather_trust}")
    if gap_priority in {"P0", "P1"}:
        score -= 24
        blockers.append(f"active_brain_repair:{gap_priority}")
    historical = sum(evidence.values())
    if historical:
        score += min(6, historical)
        support.append(f"similarity_memory:{historical}")
    confirmation = near_peak_confirmation(brain=brain, heat=heat, weather=weather, blockers=blockers)
    if not confirmation["near_peak_confirmation_passed"]:
        blockers.append(
            "bucket_hold_waiting_near_peak:"
            + ",".join(str(item) for item in confirmation["near_peak_confirmation_missing"])
        )
    return max(0, min(100, int(round(score)))), support, blockers, confirmation


def bucket_hold_status(score: int, blockers: Sequence[str]) -> str:
    blocker_items = [str(item) for item in blockers]
    non_timing_hard_blockers = [
        item
        for item in blocker_items
        if item in {"missing_primary_bucket", "primary_not_trace_supported"}
        or item.startswith("brain_context:")
        or item.startswith("core_not_bucket_hold_ready:")
        or item.startswith("primary_probability_low:")
        or item.startswith("active_brain_repair:")
    ]
    if non_timing_hard_blockers:
        return "observe_only"
    if any(item.startswith("bucket_hold_waiting_near_peak:") for item in blocker_items):
        return BUCKET_HOLD_WAITING_STATUS
    if score >= 76:
        return "bucket_hold_strong"
    if score >= 62:
        return "bucket_hold_watch"
    return "observe_only"


def signal_state(
    *,
    status: str,
    score: int,
    blockers: Sequence[str],
    strategy_gate: Mapping[str, Any],
    market: Mapping[str, Any],
) -> dict[str, Any]:
    strategy_blockers = [str(item) for item in (strategy_gate.get("strategy_core_blockers") or [])]
    model_blockers = [str(item) for item in blockers]
    market_yes = safe_float(market.get("candidate_market_yes_price"))
    recent_lift = safe_float(market.get("candidate_recent_lift_move"))
    market_status = str(market.get("market_compare_status") or "")
    market_verdict = str(market.get("candidate_market_verdict") or "")
    reasons: list[str] = []
    severity = "active"

    if (
        "bucket_hold_after_fact_market_already_moved" in strategy_blockers
        or market_verdict == "after_fact_price"
        or market_status == "market_already_prices_candidate_high"
        or (market_yes is not None and market_yes >= 0.80)
    ):
        severity = "cancelled"
        reasons.append("market_already_moved")
    elif status == BUCKET_HOLD_WAITING_STATUS:
        severity = "cancelled"
        reasons.extend([item for item in model_blockers if item.startswith("bucket_hold_waiting_near_peak:")][:1] or ["waiting_near_peak_confirmation"])
    elif any(
        item.startswith("active_brain_repair:")
        or item.startswith("bucket_hold_too_early_before_peak:")
        or item in {"precip_brake", "primary_not_trace_supported", "no_next_threshold_runner"}
        or item.startswith("heating_path_not_active:")
        or item.startswith("weather_not_supportive:")
        for item in model_blockers
    ):
        severity = "cancelled"
        reasons.extend(model_blockers[:2])
    elif str(strategy_gate.get("strategy_core_gate") or "") not in {"strategy_core_ready", "strategy_entry_window_watch"}:
        severity = "cancelled"
        reasons.extend(strategy_blockers[:2] or ["strategy_core_not_ready"])
    elif str(status) not in ALERT_STATUSES:
        severity = "cancelled"
        reasons.append(f"alert_status:{status or 'unknown'}")
    elif (
        any(
            item == "warm_rate_below_required_or_missing"
            or item == "distance_to_next_too_wide"
            or item.startswith("runner_too_close:")
            or item.startswith("primary_probability_low:")
            for item in model_blockers
        )
        or score < 78
    ):
        severity = "weakened"
        reasons.extend(model_blockers[:2] or [f"score_watch:{score}"])
    else:
        reasons.append("model_strategy_core_agree")

    if severity != "cancelled" and market_yes is not None and market_yes >= 0.50:
        severity = "weakened"
        reasons.append("market_price_already_high")
    if severity != "cancelled" and recent_lift is not None and recent_lift >= 0.25:
        severity = "weakened"
        reasons.append("market_recent_lift_watch")

    return {
        "status": severity,
        "reasons": reasons[:4],
        "market_yes": market_yes,
        "recent_lift": recent_lift,
        "score": score,
    }


def entry_timing_state(
    *,
    status: str,
    heat: Mapping[str, Any],
    brain: Mapping[str, Any],
) -> str:
    heating_path = str(heat.get("heating_path") or brain.get("heating_path") or "")
    phase = str(heat.get("temperature_phase") or "")
    hours_to_peak = safe_float(heat.get("hours_to_peak"))

    if status == BUCKET_HOLD_WAITING_STATUS:
        return "waiting_near_peak_confirmation"

    if status not in {"pre_flip_watch", "pre_flip_strong"} and not status.startswith("bucket_hold"):
        if heating_path in {"peak_locked", "stalling"}:
            if phase in {"late_night", "overnight", "morning_build", "pre_peak"}:
                return "too_early_preheat"
            return "late_hold"
        return "watch_only"

    if status.startswith("bucket_hold"):
        if phase in {"late_night", "overnight"}:
            return "too_early_preheat"
        if phase in {"past_peak", "closeout"}:
            return "late_hold"
        if heating_path not in ENTRY_WINDOW_PATHS:
            return "late_hold"
        if hours_to_peak is not None:
            if hours_to_peak > 1.5:
                return "too_early_preheat"
            if hours_to_peak < 0.5:
                return "late_hold"
        if phase in ENTRY_WINDOW_PHASES:
            return "entry_window"
        return "watch_only"

    if heating_path not in ENTRY_WINDOW_PATHS:
        return "timing_not_active"

    if phase in {"late_night", "overnight"}:
        return "too_early_preheat"
    if phase in {"past_peak", "closeout"}:
        return "too_late_context"

    if hours_to_peak is not None:
        if hours_to_peak > 6.0:
            return "too_early_preheat"
        if hours_to_peak < 1.5:
            return "too_late_entry"
        if hours_to_peak <= 4.5 and phase in ENTRY_WINDOW_PHASES:
            return "entry_window"

    if phase in ENTRY_WINDOW_PHASES:
        return "entry_window"
    return "watch_only"


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    gap_json: Path = GAP_JSON,
    heating_json: Path = HEATING_JSON,
    weather_json: Path = WEATHER_JSON,
    profile_json: Path = PROFILE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    helicopter_matrix_json: Path = HELICOPTER_MATRIX_JSON,
    watch_evidence_json: Path = WATCH_EVIDENCE_JSON,
    core_market_json: Path = CORE_MARKET_JSON,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_map = by_icao(read_json(brain_json))
    gap_map = by_icao(read_json(gap_json))
    heat_map = by_icao(read_json(heating_json))
    weather_map = by_icao(read_json(weather_json))
    profile_map = by_icao(read_json(profile_json))
    evidence_map = evidence_counts(read_json(pre_helicopter_json), read_json(helicopter_matrix_json), read_json(watch_evidence_json))
    market_map = market_rows_by_icao(read_json(core_market_json))
    strategy_map = strategy_rows_by_icao(read_json(strategy_alignment_json))
    out_rows: list[dict[str, Any]] = []
    for icao, brain in sorted(brain_map.items()):
        gap = gap_map.get(icao, {})
        heat = heat_map.get(icao, {})
        weather = weather_map.get(icao, {})
        profile = profile_map.get(icao, {})
        score, support, blockers, brake, candidate = score_row(
            brain=brain,
            gap=gap,
            heat=heat,
            weather=weather,
            profile=profile,
            evidence=evidence_map.get(icao, Counter()),
        )
        status = status_for(score, blockers, candidate)
        hold_score, hold_support, hold_blockers, hold_confirmation = bucket_hold_candidate(
            brain=brain,
            gap=gap,
            heat=heat,
            weather=weather,
            evidence=evidence_map.get(icao, Counter()),
        )
        hold_status = bucket_hold_status(hold_score, hold_blockers)
        if hold_status in BUCKET_HOLD_SIGNAL_STATUSES and hold_score >= score:
            score = hold_score
            support = hold_support
            blockers = hold_blockers
            status = hold_status
            candidate = None
        elif hold_status == BUCKET_HOLD_WAITING_STATUS and hold_score >= score:
            score = hold_score
            support = hold_support
            blockers = hold_blockers
            status = BUCKET_HOLD_WAITING_STATUS
            candidate = None
        elif any(
            str(item).startswith("bucket_hold_too_early_before_peak:")
            or str(item).startswith("core_not_bucket_hold_ready:")
            for item in hold_blockers
        ) and hold_score >= score:
            score = hold_score
            support = hold_support
            blockers = hold_blockers
            status = "observe_only"
            candidate = None
        primary = bucket_int(brain.get("primary_bucket"))
        raw_candidate_bucket = primary if status.startswith("bucket_hold") else (candidate.get("bucket") if candidate else None)
        market = market_comparison(
            market_rows=market_map.get(icao, []),
            local_date=brain.get("local_date") or heat.get("local_date"),
            primary=primary,
            candidate_bucket=raw_candidate_bucket,
        )
        strategy_gate = strategy_core_gate(
            strategy_rows=strategy_map.get(icao, []),
            candidate_bucket=raw_candidate_bucket,
            market=market,
        )
        bucket_linkage = bucket_linkage_detail(
            status=status,
            primary_bucket=primary,
            raw_candidate_bucket=raw_candidate_bucket,
            strategy_gate=strategy_gate,
            strategy_rows=strategy_map.get(icao, []),
            local_date=brain.get("local_date") or heat.get("local_date"),
        )
        candidate_bucket = bucket_linkage["candidate_next_bucket"]
        candidate_bucket_market = (
            market_comparison(
                market_rows=market_map.get(icao, []),
                local_date=brain.get("local_date") or heat.get("local_date"),
                primary=primary,
                candidate_bucket=candidate_bucket,
            )
            if candidate_bucket != raw_candidate_bucket
            else market
        )
        strategy_alignment_bucket = bucket_linkage.get("strategy_alignment_bucket")
        strategy_alignment_market = (
            market_comparison(
                market_rows=market_map.get(icao, []),
                local_date=brain.get("local_date") or heat.get("local_date"),
                primary=primary,
                candidate_bucket=strategy_alignment_bucket,
            )
            if strategy_alignment_bucket not in (None, "")
            else {}
        )
        current_state = signal_state(
            status=status,
            score=score,
            blockers=blockers,
            strategy_gate=strategy_gate,
            market=market,
        )
        timing_state = entry_timing_state(status=status, heat=heat, brain=brain)
        active_entry_window = (
            status in {"pre_flip_watch", "pre_flip_strong"}
            and current_state.get("status") == "active"
            and timing_state == "entry_window"
        )
        strategy_gate_name = str(strategy_gate.get("strategy_core_gate") or "")
        tg_strategy = str((strategy_gate.get("strategy_alignment") or {}).get("strategy") or "")
        candidate_market_yes = safe_float(market.get("candidate_market_yes_price"))
        candidate_market_verdict = str(market.get("candidate_market_verdict") or "")
        low_core_bridge = has_low_core_bridge(strategy_gate)
        soft_upper_no_gate = has_soft_upper_no_gate(strategy_gate)
        weather_trust = str(weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict") or "")
        fragile_bridge_review_only = (
            active_entry_window
            and strategy_gate_name == "strategy_core_ready"
            and low_core_bridge
            and weather_trust in FRAGILE_EARLY_TG_WEATHER
        )
        soft_upper_no_review_only = (
            active_entry_window
            and strategy_gate_name == "strategy_core_ready"
            and soft_upper_no_gate
        )
        ultra_cheap_bridge_review_only = (
            active_entry_window
            and strategy_gate_name == "strategy_core_ready"
            and low_core_bridge
            and candidate_market_yes is not None
            and candidate_market_yes <= REVIEW_ONLY_DUST_YES_MAX
        )
        core_market_unconfirmed_review_only = (
            active_entry_window
            and strategy_gate_name == "strategy_core_ready"
            and candidate_market_verdict == "core_market_edge_unconfirmed"
        )
        review_only_ready_lane = (
            fragile_bridge_review_only
            or soft_upper_no_review_only
            or ultra_cheap_bridge_review_only
            or core_market_unconfirmed_review_only
        )
        telegram_candidate = (
            active_entry_window
            and strategy_gate_name == "strategy_core_ready"
            and not review_only_ready_lane
            and tg_strategy in MONEY_LANE_TG_STRATEGIES
        )
        review_candidate = active_entry_window and (
            strategy_gate_name == "strategy_entry_window_watch" or review_only_ready_lane
        )
        if telegram_candidate:
            candidate_class = "telegram_ready"
        elif review_candidate:
            candidate_class = "review_only"
        else:
            candidate_class = "not_candidate"
        out_rows.append(
            {
                "icao": icao,
                "city": brain.get("city") or heat.get("city"),
                "local_date": brain.get("local_date") or heat.get("local_date"),
                "alert_status": status,
                "alert_score": score,
                "primary_bucket": primary,
                **bucket_linkage,
                "candidate_runner_probability": (candidate or {}).get("probability"),
                "brain_verdict": brain.get("brain_verdict"),
                "brain_confidence": brain.get("confidence"),
                "gap_priority": gap.get("priority"),
                "heating_path": heat.get("heating_path") or brain.get("heating_path"),
                "temperature_phase": heat.get("temperature_phase"),
                "distance_to_next_bucket": heat.get("distance_to_next_bucket"),
                "required_rate_to_next_bucket": heat.get("required_rate_to_next_bucket"),
                "warm_rate_30m_c_h": heat.get("warm_rate_30m_c_h"),
                "warm_rate_60m_c_h": heat.get("warm_rate_60m_c_h"),
                "weather_trust_verdict": weather.get("weather_trust_verdict") or brain.get("weather_trust_verdict"),
                "cloud_signal": weather.get("cloud_signal"),
                "moisture_signal": weather.get("moisture_signal"),
                "wind_signal": weather.get("wind_signal"),
                "precip_signal": weather.get("precip_signal"),
                "weather_brake": brake,
                "city_head_bias": profile.get("head_bias") or (brain.get("city_profile") or {}).get("head_bias"),
                "support_reasons": support,
                "blockers": blockers,
                "similarity_memory": dict(evidence_map.get(icao, Counter())),
                "what_would_cancel": cancel_conditions(blockers, brake),
                "signal_state": current_state,
                "entry_timing_state": timing_state,
                "near_peak_confirmation_state": hold_confirmation.get("near_peak_confirmation_state"),
                "near_peak_confirmation_passed": hold_confirmation.get("near_peak_confirmation_passed"),
                "near_peak_confirmation_missing": hold_confirmation.get("near_peak_confirmation_missing"),
                "near_peak_confirmation_components": hold_confirmation.get("near_peak_confirmation_components"),
                "market_comparison": market,
                "candidate_bucket_market_comparison": candidate_bucket_market,
                "strategy_alignment_market_comparison": strategy_alignment_market,
                **strategy_gate,
                "alert_signature": f"{brain.get('local_date') or heat.get('local_date') or ''}|{icao}|{primary}|{candidate_bucket}|{status}",
                "telegram_alert_candidate": telegram_candidate,
                "review_alert_candidate": review_candidate,
                "telegram_candidate_class": candidate_class,
                "read_only": True,
                "model_quality_only": True,
                "market_inputs_used_for_weather_brain": False,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    order = {
        "pre_flip_strong": 0,
        "bucket_hold_strong": 1,
        "pre_flip_watch": 2,
        "bucket_hold_watch": 3,
        BUCKET_HOLD_WAITING_STATUS: 4,
        "weather_watch": 4,
        "observe_only": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("alert_status")), 9), -int(row.get("alert_score") or 0), str(row.get("icao"))))
    by_status = Counter(str(row.get("alert_status")) for row in out_rows)
    by_timing_state = Counter(str(row.get("entry_timing_state") or "unknown") for row in out_rows)
    by_strategy_core_gate = Counter(str(row.get("strategy_core_gate") or "unknown") for row in out_rows)
    by_candidate_class = Counter(str(row.get("telegram_candidate_class") or "unknown") for row in out_rows)
    by_candidate_bucket_source = Counter(str(row.get("candidate_bucket_source") or "unknown") for row in out_rows)
    by_candidate_bucket_link_status = Counter(str(row.get("candidate_bucket_link_status") or "unknown") for row in out_rows)
    by_strategy_core_blocker = Counter(
        str(blocker)
        for row in out_rows
        for blocker in (row.get("strategy_core_blockers") or [])
    )
    bucket_hold_rows = [
        row
        for row in out_rows
        if str(row.get("alert_status")) in BUCKET_HOLD_SIGNAL_STATUSES
    ]
    bucket_hold_waiting_rows = [
        row
        for row in out_rows
        if str(row.get("alert_status")) == BUCKET_HOLD_WAITING_STATUS
    ]
    after_fact_blocked_rows = [
        row
        for row in out_rows
        if "bucket_hold_after_fact_market_already_moved" in (row.get("strategy_core_blockers") or [])
    ]
    telegram_rows = [row for row in out_rows if row.get("telegram_alert_candidate")]
    review_rows = [row for row in out_rows if row.get("review_alert_candidate")]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_pre_flip_alert_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_alert_status": dict(by_status),
            "by_entry_timing_state": dict(by_timing_state),
            "by_strategy_core_gate": dict(by_strategy_core_gate),
            "by_telegram_candidate_class": dict(by_candidate_class),
            "by_candidate_bucket_source": dict(by_candidate_bucket_source),
            "by_candidate_bucket_link_status": dict(by_candidate_bucket_link_status),
            "by_strategy_core_blocker": dict(by_strategy_core_blocker),
            "bucket_hold_rows": len(bucket_hold_rows),
            "bucket_hold_waiting_near_peak_rows": len(bucket_hold_waiting_rows),
            "bucket_hold_waiting_near_peak_icaos": [row.get("icao") for row in bucket_hold_waiting_rows],
            "bucket_hold_telegram_candidates": sum(1 for row in bucket_hold_rows if row.get("telegram_alert_candidate")),
            "bucket_hold_after_fact_blocked": len(after_fact_blocked_rows),
            "telegram_alert_candidates": len(telegram_rows),
            "review_alert_candidates": len(review_rows),
            "top_alerts": [
                {
                    "icao": row.get("icao"),
                    "status": row.get("alert_status"),
                    "score": row.get("alert_score"),
                    "primary": row.get("primary_bucket"),
                    "next": row.get("candidate_next_bucket"),
                    "bucket_source": row.get("candidate_bucket_source"),
                    "bucket_link_status": row.get("candidate_bucket_link_status"),
                }
                for row in telegram_rows
            ][:12],
            "after_fact_blocked_examples": [
                {
                    "icao": row.get("icao"),
                    "status": row.get("alert_status"),
                    "bucket": row.get("candidate_next_bucket"),
                    "market_yes": (row.get("market_comparison") or {}).get("candidate_market_yes_price"),
                    "recent_lift": (row.get("market_comparison") or {}).get("candidate_recent_lift_move"),
                }
                for row in after_fact_blocked_rows
            ][:12],
        },
        "rows": out_rows,
        "source_paths": {
            "brain_json": str(brain_json),
            "gap_json": str(gap_json),
            "heating_json": str(heating_json),
            "weather_json": str(weather_json),
            "profile_json": str(profile_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "helicopter_matrix_json": str(helicopter_matrix_json),
            "watch_evidence_json": str(watch_evidence_json),
            "core_market_json": str(core_market_json),
            "strategy_alignment_json": str(strategy_alignment_json),
        },
    }


def cancel_conditions(blockers: Sequence[str], brake: str) -> list[str]:
    out = ["temperature stalls for 30m", "runner bucket stops being next_threshold"]
    if brake != "no_hard_weather_brake":
        out.append(f"weather brake persists: {brake}")
    if any("distance_to_next" in item for item in blockers):
        out.append("distance to next bucket stays wide")
    if any("warm_rate" in item for item in blockers):
        out.append("warm rate stays below required threshold")
    return out[:5]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Pre-Flip Alert Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-first pre-flip watch**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By status: `{summary.get('by_alert_status')}`",
        f"- Bucket sources: `{summary.get('by_candidate_bucket_source')}`",
        f"- Bucket link status: `{summary.get('by_candidate_bucket_link_status')}`",
        f"- Telegram-ready candidates: **{summary.get('telegram_alert_candidates')}**",
        f"- Review-only candidates: **{summary.get('review_alert_candidates')}**",
        "",
        "| Status | ICAO | Primary | Next | Score | Path | Distance | Weather | Why |",
        "|---|---:|---:|---:|---:|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("alert_status") == "observe_only":
            continue
        lines.append(
            "| {status} | `{icao}` | {primary} | {next_bucket} | {score} | {path} | {distance} | {weather} | {why} |".format(
                status=row.get("alert_status"),
                icao=row.get("icao"),
                primary=row.get("primary_bucket"),
                next_bucket=row.get("candidate_next_bucket"),
                score=row.get("alert_score"),
                path=row.get("heating_path"),
                distance=row.get("distance_to_next_bucket"),
                weather=row.get("weather_trust_verdict"),
                why=", ".join(str(item) for item in row.get("support_reasons") or [])[:180],
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    rows_out = list(payload.get("rows") or [])
    if rows_out:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows_out[0].keys()), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows_out)


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload.get("summary", {})
    print(
        "weather_brain_pre_flip_alert_board "
        f"rows={summary.get('rows')} status={summary.get('by_alert_status')} "
        f"telegram_candidates={summary.get('telegram_alert_candidates')} "
        f"review_candidates={summary.get('review_alert_candidates')}"
    )


if __name__ == "__main__":
    main()
