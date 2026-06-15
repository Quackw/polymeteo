#!/usr/bin/env python3
"""Weather-first pre-flip alert board for bucket helicopter conditions.

This is a model-quality/operator alert surface. It reads weather brain/core
state and historical helicopter evidence, but never places orders, changes live
flags, or changes risk limits.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_pre_flip_bucket_linkage import (  # noqa: E402,F401
    UPPER_NO_DIRECTIONAL_STRATEGIES,
    bucket_linkage_detail,
    linkage_strategy_alignment,
)
from scripts.weather_brain_pre_flip_io import (  # noqa: E402,F401
    bucket_int,
    by_icao,
    evidence_counts,
    listify,
    market_rows_by_icao,
    now_utc,
    read_json,
    rows,
    safe_float,
    strategy_rows_by_icao,
)
from scripts.weather_brain_pre_flip_market_context import market_comparison  # noqa: E402,F401
from scripts.weather_brain_pre_flip_outputs import (  # noqa: E402,F401
    render_markdown,
    write_outputs as write_pre_flip_outputs,
)
from scripts.weather_brain_pre_flip_status import (  # noqa: E402,F401
    BUCKET_HOLD_WAITING_STATUS,
    bucket_hold_candidate,
    bucket_hold_status,
    cancel_conditions,
    entry_timing_state,
    has_low_core_bridge,
    has_soft_upper_no_gate,
    score_row,
    status_for,
)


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

ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
BUCKET_HOLD_SIGNAL_STATUSES = {"bucket_hold_watch", "bucket_hold_strong"}
STRATEGY_READY_GATES = {
    "weather_brain_primary_aligned",
    "weather_brain_runner_supported",
    "profile_supports_upper_no_caution",
    "weather_brain_bucket_hold_supported",
}
ENTRY_WATCH_STRATEGIES = {"printed_bucket_market_lag_v2", "pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
MARKET_STRATEGY_STANCES = {
    "market_already_prices_candidate_high",
    "market_leaning_to_candidate",
}
DIRECTIONAL_UPPER_NO_CORE_PROB_MIN = 0.20
DIRECTIONAL_UPPER_NO_YES_MAX = 0.30
FRAGILE_EARLY_TG_WEATHER = {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}
REVIEW_ONLY_DUST_YES_MAX = 0.01
# Telegram is the money-lane surface, not the broad research lane.
# Keep only the current top strategies here; other promising shapes can stay
# in paper/review until they earn their way back into the money lane.
MONEY_LANE_TG_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}


def strategy_core_gate(
    *,
    strategy_rows: Sequence[Mapping[str, Any]],
    candidate_bucket: Any,
    market: Mapping[str, Any],
) -> dict[str, Any]:
    def has_market_confirmation_context(market_row: Mapping[str, Any]) -> bool:
        market_status_local = str(market_row.get("market_compare_status") or "")
        if market_status_local in {"no_candidate_bucket", "candidate_not_quoted", "candidate_quote_missing_price"}:
            return False
        return any(
            market_row.get(field) not in (None, "", [])
            for field in (
                "candidate_market_yes_price",
                "candidate_market_no_price",
                "candidate_core_probability",
                "candidate_core_minus_yes_edge",
                "candidate_market_verdict",
                "candidate_quote_timestamp_utc",
            )
        )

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
    market_confirmation_context = has_market_confirmation_context(market)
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
    elif market_confirmation_context:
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


def hydrate_strategy_alignment(
    *,
    strategy_gate: Mapping[str, Any],
    inferred_alignment: Mapping[str, Any],
    bucket_linkage: Mapping[str, Any],
) -> dict[str, Any]:
    """Keep strategy-core diagnostics consistent with inferred bucket linkage."""

    alignment = strategy_gate.get("strategy_alignment")
    has_alignment = isinstance(alignment, Mapping) and bool(alignment)
    if has_alignment or not inferred_alignment:
        return dict(strategy_gate)

    candidate_bucket = bucket_linkage.get("candidate_next_bucket")
    strategy_alignment_bucket = bucket_linkage.get("strategy_alignment_bucket")
    if (
        candidate_bucket not in (None, "")
        and strategy_alignment_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_alignment_bucket)
    ):
        return dict(strategy_gate)

    hydrated = dict(strategy_gate)
    hydrated["strategy_alignment"] = {
        "icao": inferred_alignment.get("icao"),
        "source_board": inferred_alignment.get("source_board"),
        "strategy": inferred_alignment.get("strategy"),
        "side": inferred_alignment.get("side"),
        "strategy_bucket": inferred_alignment.get("strategy_bucket"),
        "weather_brain_gate": inferred_alignment.get("weather_brain_gate"),
        "alignment_score": inferred_alignment.get("alignment_score"),
        "alignment_reason": inferred_alignment.get("alignment_reason"),
    }

    blockers = [str(item) for item in strategy_gate.get("strategy_core_blockers") or []]
    if bucket_linkage.get("strategy_alignment_bucket") not in (None, ""):
        blockers = [item for item in blockers if item != "no_strategy_bucket_alignment"]
    hydrated["strategy_core_blockers"] = blockers
    return hydrated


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
        inferred_alignment = linkage_strategy_alignment(
            strategy_rows=strategy_map.get(icao, []),
            primary_bucket=primary,
            raw_candidate_bucket=raw_candidate_bucket,
            local_date=brain.get("local_date") or heat.get("local_date"),
        )
        bucket_linkage = bucket_linkage_detail(
            status=status,
            primary_bucket=primary,
            raw_candidate_bucket=raw_candidate_bucket,
            strategy_gate=strategy_gate,
            strategy_rows=strategy_map.get(icao, []),
            local_date=brain.get("local_date") or heat.get("local_date"),
        )
        strategy_gate = hydrate_strategy_alignment(
            strategy_gate=strategy_gate,
            inferred_alignment=inferred_alignment,
            bucket_linkage=bucket_linkage,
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
                "model_quality_only": review_only_ready_lane,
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
        "model_quality_only": any(bool(row.get("model_quality_only")) for row in out_rows),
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


def write_outputs(payload: Mapping[str, Any]) -> None:
    write_pre_flip_outputs(payload, output_json=OUTPUT_JSON, output_md=OUTPUT_MD, output_csv=OUTPUT_CSV)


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
