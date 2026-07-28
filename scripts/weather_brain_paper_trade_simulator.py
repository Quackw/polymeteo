#!/usr/bin/env python3
"""Paper trade simulator gated by the updated weather brain.

This simulator replays strategy bucket candidates only after they pass through
weather_brain_strategy_alignment_board. It is paper-only and read-only: no real
orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_brain_paper_trade_price_context import (  # noqa: E402,F401
    DEFAULT_ENTRY_PRICE,
    entry_price,
    entry_price_source,
    has_fresh_bucket_and_price,
    market_for_strategy_bucket,
    market_price_from_preflip,
    preflip_bucket_link,
    preflip_bucket_matches_strategy,
    preflip_market,
    raw_entry_price,
    raw_strategy_price,
    strategy_bucket_for_diagnostic,
    untrusted_strategy_price_reason,
)
from scripts.weather_brain_paper_trade_io import (  # noqa: E402,F401
    bucket_int,
    latest_decision_by_icao,
    latest_truth_by_icao_date,
    now_utc,
    preflip_by_icao_date,
    preflip_by_icao_date_bucket,
    read_json,
    rows,
    safe_float,
)
from scripts.weather_brain_paper_trade_dedupe import (  # noqa: E402,F401
    PERMISSION_RANK,
    conservative_permission_seen,
    dedupe_paper_cases,
    paper_case_rank,
)
from scripts.weather_brain_paper_trade_history import (  # noqa: E402,F401
    build_history_payload as build_paper_trade_history_payload,
    has_closed_outcome,
    merge_history_rows,
    merge_seen_values,
    paper_case_key,
    paper_case_key_text,
    read_history_payload as read_paper_trade_history_payload,
    summarize_history,
)
from scripts.weather_brain_paper_trade_outputs import (  # noqa: E402,F401
    CSV_FIELDS,
    render_history_markdown,
    render_markdown,
    write_outputs as write_paper_trade_outputs,
)
from scripts.weather_brain_paper_trade_summary import summarize as summarize_paper_rows  # noqa: E402,F401
from scripts.weather_brain_paper_trade_permissions import (  # noqa: E402,F401
    diagnostic_blocker_class,
    diagnostic_blocker_reason_group,
    diagnostic_blocker_subclass,
    is_yes_noise_quarantined,
    observation_paper_reason,
    operational_policy_override,
    sim_permission,
    soft_paper_reason,
    trial_paper_reason,
)
from scripts.weather_brain_paper_trade_lineage import (  # noqa: E402,F401
    REQUIRED_LINEAGE_FIELDS,
    lineage_summary,
    lineage_value,
    strategy_bucket_missing_class,
)
from scripts.weather_brain_paper_trade_policy import (  # noqa: E402,F401
    current_decision_clears_source_repair,
    has_active_p0_p1,
    has_source_block,
    is_pre_peak_upper_no,
)
from scripts.weather_brain_paper_trade_scoring import (  # noqa: E402,F401
    paper_outcome,
    pnl_for,
)
from scripts.weather_brain_strict_price_context import (  # noqa: E402,F401
    price_context_diagnostic_class as strict_price_context_diagnostic_class,
    price_diagnostic_class as strict_price_diagnostic_class,
    price_relevance_class as strict_price_relevance_class,
    price_required_for_strict_watch as strict_price_required_for_strict_watch,
)
from scripts.weather_brain_strict_repair_classes import (  # noqa: E402,F401
    effective_flow_blocker_class as strict_effective_flow_blocker_class,
    price_context_repair_class as strict_price_context_repair_class,
)
from scripts.weather_brain_go_no_go_helpers import current_money_lane_watchlist  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
TELEGRAM_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
SOURCE_CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.csv"
HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"
HISTORY_MD = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.md"
HISTORY_CSV = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.csv"

STAKE_USD = 1.0
STRICT_SUPPORTED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
RUNNER_REVIEW_GATES = {"weather_brain_runner_supported"}
SUPPORTED_GATES = STRICT_SUPPORTED_GATES | RUNNER_REVIEW_GATES
WATCH_ONLY_GATES = {"primary_visible_but_brain_uncertain", "runner_visible_but_brain_uncertain"}
CITY_LEVEL_QUARANTINE_ICAOS = {"EDDM", "HKO", "ZUUU"}
SHADOW_ONLY_STRATEGIES = {"printed_bucket_market_lag_v2"}
PAPER_BUCKET_HOLD_ALERTS = {"bucket_hold_strong"}
EARLY_PAPER_TIMING_STATES = {"entry_window", "too_early_preheat"}
SUPPORTED_WEATHER_FOR_EARLY_NO = {"supports_early_heating_path", "weather_context_watch"}
CHEAP_EARLY_NO_YES_MAX = 0.05
STRICT_SUPPORTED_PERMISSION = "paper_sim_weather_supported"
SOFT_SUPPORTED_PERMISSION = "paper_sim_weather_supported_soft"
TRIAL_SUPPORTED_PERMISSION = "paper_trial_weather_supported"
OBSERVATION_PERMISSION = "paper_observation_candidate"
TRADABLE_PAPER_PERMISSIONS = {STRICT_SUPPORTED_PERMISSION, SOFT_SUPPORTED_PERMISSION}
SCORED_PAPER_PERMISSIONS = TRADABLE_PAPER_PERMISSIONS | {TRIAL_SUPPORTED_PERMISSION}
SIMULATED_PAPER_PERMISSIONS = SCORED_PAPER_PERMISSIONS | {OBSERVATION_PERMISSION}
MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
TRIAL_STRATEGIES = {
    "confirmed_bucket_lag",
    "fast_warm_breakout",
    "printed_bucket_market_lag_v2",
    "yes_ladder_hot",
}
EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS = {
    "candidate_bucket_mismatch_current": "candidate_bucket_mismatch_late_or_historical",
    "core_or_strategy_repair": "core_or_strategy_repair_after_window",
    "core_probability_fragile_review": "core_probability_fragile_review_after_window",
    "fragile_weather_review": "fragile_weather_review_after_window",
    "source_context_replay": "source_context_replay_after_window",
    "strategy_above_candidate_quote_missing_current": "strategy_above_candidate_quote_missing_after_window",
}


def city_timing_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if not local_date:
            local_time = str(row.get("local_time") or "").strip()
            if local_time:
                local_date = local_time.split("T", 1)[0]
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def merge_current_watch_focus(
    rows_: list[dict[str, Any]],
    *,
    telegram_payload: Mapping[str, Any],
    source_drilldown_by_icao: Mapping[str, Mapping[str, Any]],
) -> None:
    telegram_blocker_by_icao: dict[str, list[Mapping[str, Any]]] = {}
    for blocker_row in rows(telegram_payload):
        icao = str(blocker_row.get("icao") or "").strip().upper()
        if not icao:
            continue
        telegram_blocker_by_icao.setdefault(icao, []).append(blocker_row)

    watch_focus = current_money_lane_watchlist(
        rows_,
        MONEY_LANE_STRATEGIES,
        telegram_blocker_by_icao,
        source_drilldown_by_icao,
        limit=max(100, len(rows_)),
    )
    focus_by_key = {
        (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or "").strip(),
            str(item.get("strategy") or "").strip(),
        ): item
        for item in watch_focus
        if str(item.get("icao") or "").strip()
    }
    for row in rows_:
        key = (
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
        )
        focus = focus_by_key.get(key)
        if not isinstance(focus, Mapping):
            continue
        for field in (
            "control_primary_blocker_class",
            "control_primary_next_action",
            "control_secondary_blockers",
            "post_timing_primary_blocker_class",
            "post_timing_primary_next_action",
            "post_timing_secondary_blockers",
            "post_timing_deferred_repair_class",
            "post_timing_deferred_repair_next_action",
            "source_runtime_alert_scope",
            "source_runtime_replay_priority",
            "active_lane_exposure",
            "current_lane_exposure_state",
            "source_first_strategy_without_bucket",
            "source_first_strategy_without_bucket_next_action",
            "current_repair_allowed",
            "post_timing_repair_candidate",
        ):
            if field in focus:
                row[field] = focus.get(field)


def merge_summary_repair_focus(rows_: list[dict[str, Any]], summary: Mapping[str, Any]) -> None:
    focus_details = list(summary.get("paper_money_lane_current_repair_focus_details") or [])
    focus_by_key = {
        (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or "").strip(),
            str(item.get("diagnostic_blocker_class") or "").strip(),
            str(item.get("diagnostic_blocker_reason_group") or "").strip(),
            str(item.get("paper_timing_label") or "").strip(),
        ): str(item.get("current_repair_focus_class") or "").strip()
        for item in focus_details
        if str(item.get("current_repair_focus_class") or "").strip()
    }
    post_window_details = list(summary.get("paper_money_lane_post_window_repair_focus_details") or [])
    post_window_by_key = {
        (
            str(item.get("icao") or "").strip().upper(),
            str(item.get("local_date") or "").strip(),
            str(item.get("diagnostic_blocker_class") or "").strip(),
            str(item.get("diagnostic_blocker_reason_group") or "").strip(),
            str(item.get("paper_timing_label") or "").strip(),
        ): str(item.get("post_window_repair_class") or "").strip()
        for item in post_window_details
        if str(item.get("post_window_repair_class") or "").strip()
    }
    for row in rows_:
        key = (
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("diagnostic_blocker_class") or "").strip(),
            str(row.get("diagnostic_blocker_reason_group") or "").strip(),
            str(row.get("paper_timing_label") or "").strip(),
        )
        current_repair_focus_class = focus_by_key.get(key)
        if current_repair_focus_class:
            row["current_repair_focus_class"] = current_repair_focus_class
        elif row.get("current_repair_allowed") is True:
            explicit_focus_class = str(row.get("price_context_repair_class") or "").strip()
            if explicit_focus_class.endswith("_current") and explicit_focus_class not in {
                "strategy_not_selected_by_preflip_alignment",
            }:
                row["current_repair_focus_class"] = explicit_focus_class
            else:
                fallback_focus_class = str(row.get("control_primary_blocker_class") or "").strip()
                if fallback_focus_class and fallback_focus_class not in {
                    "pure_timing_wait",
                    "timing_after_fact_or_late_context",
                }:
                    row["current_repair_focus_class"] = fallback_focus_class

        post_window_repair_class = post_window_by_key.get(key)
        if post_window_repair_class:
            row["post_window_repair_class"] = post_window_repair_class
            continue
        if (
            row.get("post_timing_repair_candidate") is True
            and str(row.get("paper_timing_label") or "").strip() not in {"entry_window"}
        ):
            explicit_post_window_class = str(row.get("post_timing_primary_blocker_class") or "").strip()
            if explicit_post_window_class and explicit_post_window_class not in {
                "pure_timing_wait",
                "timing_after_fact_or_late_context",
                "source_policy_shadow_wait_after_window",
                "review_only_low_core_bridge_after_window",
            }:
                normalized_post_window_class = EXPLICIT_POST_WINDOW_CLASS_NORMALIZATIONS.get(
                    explicit_post_window_class,
                    explicit_post_window_class,
                )
                row["post_window_repair_class"] = normalized_post_window_class
                row["post_timing_primary_blocker_class"] = normalized_post_window_class


def preflip_signal_status(
    row: Mapping[str, Any],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[str, Mapping[str, Any]]:
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    bucket = bucket_int(row.get("strategy_bucket"))
    preflip = preflip_by_key.get((icao, local_date, bucket)) if bucket is not None and local_date else None
    city_preflip = preflip_by_city_date.get((icao, local_date)) if local_date else None
    if not isinstance(preflip, Mapping) and isinstance(city_preflip, Mapping):
        preflip = city_preflip
    if not isinstance(preflip, Mapping):
        return "not_linked", {}
    state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    status = str(state.get("status") or "")
    if status == "active" and (
        preflip.get("telegram_alert_candidate") is True
        or preflip.get("review_alert_candidate") is True
    ):
        return "active", preflip
    if status in {"cancelled", "weakened"}:
        return status, preflip
    return "not_active", preflip


def bucket_hold_paper_supported(
    row: Mapping[str, Any],
    *,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> bool:
    gate = str(row.get("weather_brain_gate") or "")
    alert_status = str(preflip.get("alert_status") or "")
    timing_state = str(preflip.get("entry_timing_state") or "")
    return (
        gate == "weather_brain_bucket_hold_supported"
        and preflip_status == "active"
        and alert_status in PAPER_BUCKET_HOLD_ALERTS
        and timing_state == "entry_window"
    )


def paper_timing_label(preflip: Mapping[str, Any]) -> str:
    return str(preflip.get("entry_timing_state") or "unknown")


def has_core_market_blocker(preflip: Mapping[str, Any]) -> bool:
    blockers = [str(item) for item in preflip.get("strategy_core_blockers") or []]
    market = preflip_market(preflip)
    return (
        "core_market_not_confirming_strategy" in blockers
        or str(market.get("candidate_market_verdict") or "") == "core_market_edge_unconfirmed"
    )


def signal_reasons(preflip: Mapping[str, Any]) -> list[str]:
    state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    return [str(item) for item in state.get("reasons") or []]


def is_waiting_near_peak(preflip: Mapping[str, Any]) -> bool:
    return (
        str(preflip.get("alert_status") or "") == "bucket_hold_waiting_near_peak"
        or str(preflip.get("entry_timing_state") or "") == "waiting_near_peak_confirmation"
        or any(item.startswith("bucket_hold_waiting_near_peak:") for item in signal_reasons(preflip))
    )


def is_after_fact_market_moved(preflip: Mapping[str, Any]) -> bool:
    market = preflip_market(preflip)
    yes = safe_float(market.get("candidate_market_yes_price"))
    recent_lift = safe_float(market.get("candidate_recent_lift_move"))
    market_verdict = str(market.get("candidate_market_verdict") or "")
    market_status = str(market.get("market_compare_status") or "")
    reasons = signal_reasons(preflip)
    return (
        "market_already_moved" in reasons
        or "market_price_already_high" in reasons
        or market_verdict == "after_fact_price"
        or market_status == "market_already_prices_candidate_high"
        or (yes is not None and yes >= 0.80)
        or (recent_lift is not None and recent_lift >= 0.35)
    )


def is_side_after_fact_market_moved(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    if is_after_fact_market_moved(preflip):
        return True
    if not preflip_bucket_matches_strategy(row, preflip):
        return False
    market = market_for_strategy_bucket(row, preflip)
    no = safe_float(market.get("candidate_market_no_price"))
    side = str(row.get("side") or "").upper()
    return (
        is_pre_peak_upper_no(row)
        and side == "NO"
        and no is not None
        and no >= 0.99
    )


def cheap_early_no_bridge(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    market = preflip_market(preflip)
    yes = safe_float(market.get("candidate_market_yes_price"))
    core_probability = safe_float(market.get("candidate_core_probability"))
    timing = paper_timing_label(preflip)
    weather_trust = str(preflip.get("weather_trust_verdict") or "")
    heating_path = str(preflip.get("heating_path") or "")
    return (
        is_pre_peak_upper_no(row)
        and timing in EARLY_PAPER_TIMING_STATES
        and yes is not None
        and yes <= CHEAP_EARLY_NO_YES_MAX
        and core_probability is not None
        and core_probability > 0
        and (
            weather_trust in SUPPORTED_WEATHER_FOR_EARLY_NO
            or heating_path in {"building", "accelerating"}
        )
    )


def fallback_same_day_telegram_blocker(
    *,
    same_day_blockers: list[Mapping[str, Any]],
    preflip: Mapping[str, Any] | None,
    row: Mapping[str, Any],
) -> Mapping[str, Any]:
    if len(same_day_blockers) != 1:
        return {}
    only = same_day_blockers[0]
    if not isinstance(only, Mapping):
        return {}
    if not any(str(item.get("strategy") or "").strip() for item in same_day_blockers if isinstance(item, Mapping)):
        return only
    if not isinstance(preflip, Mapping):
        return {}
    candidate_bucket_source = str(preflip.get("candidate_bucket_source") or "").strip()
    candidate_next_bucket = preflip.get("candidate_next_bucket")
    primary_bucket = preflip.get("primary_bucket")
    row_strategy_bucket = row.get("strategy_bucket")
    weather_brain_gate = str(row.get("weather_brain_gate") or "").strip()
    signal_state = preflip.get("signal_state")
    signal_status = (
        str(signal_state.get("status") or "").strip()
        if isinstance(signal_state, Mapping)
        else ""
    )
    if candidate_bucket_source != "missing_candidate" and candidate_next_bucket not in (None, ""):
        return {}
    bucket_aligned = (
        primary_bucket not in (None, "")
        and row_strategy_bucket not in (None, "")
        and str(primary_bucket) == str(row_strategy_bucket)
    )
    strategy_without_bucket = weather_brain_gate == "strategy_without_bucket" or row_strategy_bucket in (None, "")
    if not bucket_aligned and not strategy_without_bucket:
        return {}
    if signal_status != "cancelled":
        return {}
    return only


def simulate_row(
    row: Mapping[str, Any],
    truth_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
    city_timing_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    telegram_blocker_by_icao_date_strategy: Mapping[tuple[str, str, str], Mapping[str, Any]],
    telegram_blockers_by_icao_date: Mapping[tuple[str, str], list[Mapping[str, Any]]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    source_drilldown_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    source_clearance_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "").strip()
    current_decision = (decision_by_icao or {}).get(icao, {})
    source_drilldown = (source_drilldown_by_icao or {}).get(icao, {})
    source_clearance = (source_clearance_by_icao or {}).get(icao, {})
    source_clear_to_watch = (
        str(source_clearance.get("clearance_verdict") or "").strip()
        in {"clear_to_watch", "clear_to_watch_with_evidence_note"}
        and str(source_clearance.get("repair_status") or "").strip()
        in {"repair_ready_to_clear_to_watch", "evidence_ready_for_review", "cleared_persisted"}
    )
    current_brain_verdict = current_decision.get("brain_verdict") if isinstance(current_decision, Mapping) else None
    current_source_trust = current_decision.get("source_trust") if isinstance(current_decision, Mapping) else None
    if source_clear_to_watch and current_source_trust == "source_repair_required":
        current_source_trust = "source_repair_cleared_to_watch"
    decision_snapshot_mismatch = bool(current_brain_verdict and current_brain_verdict != row.get("brain_verdict"))
    current_decision_repair_cleared = current_decision_clears_source_repair(row, current_decision)
    historical_repair_snapshot_cleared = bool(
        current_decision_repair_cleared and (has_source_block(row) or has_active_p0_p1(row))
    )
    effective_gap_priority = None if historical_repair_snapshot_cleared else row.get("gap_priority")
    effective_alignment_reason = (
        "historical_repair_snapshot_cleared_by_current_decision"
        if historical_repair_snapshot_cleared
        else row.get("alignment_reason")
    )
    truth = truth_by_icao_date.get((icao, local_date), {}) if local_date else {}
    city_timing = city_timing_by_icao_date.get((icao, local_date), {}) if local_date else {}
    side = str(row.get("side") or "").upper()
    outcome, win = paper_outcome(row, truth)
    base_permission, preflip_status, preflip = sim_permission(row, preflip_by_key, preflip_by_city_date)
    preflip_link = preflip_bucket_link(row, preflip) if isinstance(preflip, Mapping) else {
        "preflip_bucket_used_for_link": None,
        "preflip_bucket_used_source": "missing_preflip_snapshot",
        "preflip_bucket_link_status": "missing_preflip_snapshot",
    }
    diagnostic_strategy_bucket, diagnostic_strategy_bucket_source = strategy_bucket_for_diagnostic(
        row,
        side=side,
        preflip_link=preflip_link,
    )
    price = entry_price(row, preflip)
    raw_price = raw_entry_price(row, preflip)
    price_source = entry_price_source(row, preflip)
    price_untrusted_reason = untrusted_strategy_price_reason(row)
    permission, policy_reason = operational_policy_override(
        row,
        paper_permission=base_permission,
        preflip_status=preflip_status,
        preflip=preflip,
    )
    strategy = str(row.get("strategy") or "").strip()
    telegram_blocker = telegram_blocker_by_icao_date_strategy.get((icao, local_date, strategy), {})
    if not telegram_blocker:
        same_day_blockers = telegram_blockers_by_icao_date.get((icao, local_date), [])
        telegram_blocker = fallback_same_day_telegram_blocker(
            same_day_blockers=same_day_blockers,
            preflip=preflip if isinstance(preflip, Mapping) else None,
            row=row,
        )
    telegram_blockers = [
        str(item.get("blocker"))
        for item in (telegram_blocker.get("blockers") or [])
        if isinstance(item, Mapping) and str(item.get("blocker") or "").strip()
    ]
    if source_clear_to_watch:
        telegram_blockers = [blocker for blocker in telegram_blockers if blocker != "source_repair_required"]
    telegram_blocker_codes = set(telegram_blockers)
    if permission not in SCORED_PAPER_PERMISSIONS and outcome in {"paper_win", "paper_loss"}:
        outcome = "paper_blocked_replay_" + ("would_win" if win else "would_lose")
    signal_state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    diagnostic_market_row: Mapping[str, Any] = row
    if bucket_int(row.get("strategy_bucket")) is None and diagnostic_strategy_bucket is not None:
        diagnostic_market_row = {**row, "strategy_bucket": diagnostic_strategy_bucket}
    if isinstance(preflip, Mapping):
        preflip_market_snapshot = market_for_strategy_bucket(diagnostic_market_row, preflip)
    else:
        preflip_market_snapshot = {}
    diagnostic_class = diagnostic_blocker_class(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision)
    diagnostic_subclass = diagnostic_blocker_subclass(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision)
    trial_reason = None
    if permission == TRIAL_SUPPORTED_PERMISSION:
        trial_reason = policy_reason if str(policy_reason).startswith("paper_trial_") else trial_paper_reason(row, preflip_status=preflip_status, preflip=preflip)
    scored_win = win if price_untrusted_reason is None else None
    scored_outcome = outcome
    if price_untrusted_reason and permission in SCORED_PAPER_PERMISSIONS and outcome in {"paper_win", "paper_loss"}:
        scored_outcome = "paper_untrusted_price"
    simulated_payload = {
        "paper_trade_id": "|".join(
            [
                str(row.get("source_board") or ""),
                icao,
                str(row.get("strategy") or ""),
                side,
                str(row.get("strategy_bucket") or ""),
                str(row.get("weather_brain_gate") or ""),
            ]
        ),
        "icao": icao,
        "city": row.get("city"),
        "local_date": row.get("local_date") or truth.get("local_date"),
        "strategy": row.get("strategy"),
        "source_board": row.get("source_board"),
        "strategy_decision": row.get("strategy_decision"),
        "strategy_decision_reason": row.get("strategy_reason"),
        "strategy_score": row.get("strategy_score"),
        "strategy_blockers": row.get("strategy_blockers") or [],
        "side": side,
        "strategy_bucket": diagnostic_strategy_bucket,
        "original_strategy_bucket": bucket_int(row.get("strategy_bucket")),
        "strategy_bucket_source_for_diagnostic": diagnostic_strategy_bucket_source,
        "strategy_bucket_missing_class": strategy_bucket_missing_class(row),
        "entry_price": price,
        "entry_price_raw": raw_price,
        "entry_price_defaulted": raw_price is None,
        "entry_price_source": price_source,
        "price_trust_status": "untrusted" if price_untrusted_reason else "trusted",
        "price_untrusted_reason": price_untrusted_reason,
        "stake_usd": STAKE_USD,
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "current_brain_verdict": current_brain_verdict,
        "current_source_trust": current_source_trust,
        "source_runtime_flow_block_type": (
            None
            if source_clear_to_watch
            else source_drilldown.get("current_flow_block_type") if isinstance(source_drilldown, Mapping) else None
        ),
        "source_runtime_resolution_class": (
            "clear_to_watch"
            if source_clear_to_watch
            else source_drilldown.get("resolution_class") if isinstance(source_drilldown, Mapping) else None
        ),
        "source_hard_repair_required": (
            False
            if source_clear_to_watch
            else source_drilldown.get("source_hard_repair_required") if isinstance(source_drilldown, Mapping) else None
        ),
        "source_next_evidence_gate": (
            None
            if source_clear_to_watch
            else source_drilldown.get("next_evidence_gate") if isinstance(source_drilldown, Mapping) else None
        ),
        "source_runtime_repair_next_action": (
            source_clearance.get("next_action")
            if source_clear_to_watch
            else source_drilldown.get("runtime_repair_next_action") if isinstance(source_drilldown, Mapping) else None
        ),
        "source_runtime_clearance_verdict": (
            source_clearance.get("clearance_verdict") if isinstance(source_clearance, Mapping) else None
        ),
        "source_runtime_repair_status": (
            source_clearance.get("repair_status") if isinstance(source_clearance, Mapping) else None
        ),
        "decision_snapshot_mismatch": decision_snapshot_mismatch,
        "current_decision_repair_cleared": current_decision_repair_cleared,
        "historical_repair_snapshot_cleared": historical_repair_snapshot_cleared,
        "brain_primary_bucket": row.get("brain_primary_bucket"),
        "brain_runner_buckets": row.get("brain_runner_buckets") or [],
        "gap_priority": row.get("gap_priority"),
        "effective_gap_priority": effective_gap_priority,
        "truth_bucket": truth.get("truth_bucket"),
        "truth_audit_verdict": truth.get("audit_verdict"),
        "truth_source": truth.get("truth_source"),
        "paper_permission": permission,
        "base_paper_permission": base_permission,
        "paper_soft_reason": soft_paper_reason(row, preflip_status, preflip) if permission == SOFT_SUPPORTED_PERMISSION else None,
        "paper_trial_reason": trial_reason,
        "paper_observation_reason": (
            (
                observation_paper_reason(row, preflip_status=preflip_status, preflip=preflip)
                or (
                    "paper_observation_yes_noise_quarantine"
                    if is_yes_noise_quarantined(row)
                    else "paper_observation"
                )
            )
            if permission == OBSERVATION_PERMISSION
            else None
        ),
        "paper_timing_label": paper_timing_label(preflip),
        "city_timing_status": city_timing.get("timing_status") if isinstance(city_timing, Mapping) else None,
        "city_timing_local_date": (
            str(city_timing.get("local_time") or "").split("T", 1)[0]
            if isinstance(city_timing, Mapping) and city_timing.get("local_time")
            else None
        ),
        "city_timing_recommended_action": (
            city_timing.get("recommended_action") if isinstance(city_timing, Mapping) else None
        ),
        "city_timing_tg_allowed": city_timing.get("tg_timing_allowed") if isinstance(city_timing, Mapping) else None,
        "candidate_bucket_source": preflip.get("candidate_bucket_source") if isinstance(preflip, Mapping) else None,
        **preflip_link,
        "diagnostic_blocker_class": diagnostic_class,
        "diagnostic_blocker_subclass": diagnostic_subclass,
        "diagnostic_blocker_reason_group": diagnostic_blocker_reason_group(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision),
        "operational_policy_reason": policy_reason or None,
        "preflip_signal_status": preflip_status,
        "preflip_alert_status": preflip.get("alert_status") if preflip else None,
        "preflip_signal_reasons": signal_state.get("reasons") if isinstance(signal_state, Mapping) else [],
        "preflip_candidate_core_probability": preflip_market_snapshot.get("candidate_core_probability"),
        "preflip_candidate_probability_method": preflip_market_snapshot.get("candidate_probability_method"),
        "preflip_candidate_core_confidence": preflip_market_snapshot.get("candidate_core_confidence"),
        "preflip_candidate_market_verdict": preflip_market_snapshot.get("candidate_market_verdict"),
        "preflip_candidate_market_yes_price": preflip_market_snapshot.get("candidate_market_yes_price"),
        "preflip_candidate_market_no_price": preflip_market_snapshot.get("candidate_market_no_price"),
        "preflip_model_quality_only": preflip.get("model_quality_only") if preflip else None,
        "price_context_candidate_bucket_source": (
            preflip.get("candidate_bucket_source") if isinstance(preflip, Mapping) else None
        ),
        "price_context_market_status": preflip_market_snapshot.get("market_compare_status"),
        "preflip_strategy_core_blockers": list(preflip.get("strategy_core_blockers") or []) if preflip else [],
        "telegram_row_state": telegram_blocker.get("row_state") if isinstance(telegram_blocker, Mapping) else None,
        "telegram_primary_next_action": (
            telegram_blocker.get("primary_next_action") if isinstance(telegram_blocker, Mapping) else None
        ),
        "telegram_blockers": telegram_blockers,
        "telegram_fragile_weather_context": "fragile_weather_context" in telegram_blocker_codes,
        "telegram_fallback_probability_surface": "fallback_probability_surface" in telegram_blocker_codes,
        "telegram_preflip_model_quality_only": (
            telegram_blocker.get("preflip_model_quality_only") if isinstance(telegram_blocker, Mapping) else None
        ),
        "telegram_model_quality_only_upstream": (
            telegram_blocker.get("model_quality_only") if isinstance(telegram_blocker, Mapping) else None
        ),
        "paper_outcome": scored_outcome,
        "paper_win": scored_win if permission in SCORED_PAPER_PERMISSIONS else None,
        "paper_pnl_usd": pnl_for(win=scored_win, price=price, side=side, stake_usd=STAKE_USD) if permission in SCORED_PAPER_PERMISSIONS else None,
        "alignment_reason": row.get("alignment_reason"),
        "effective_alignment_reason": effective_alignment_reason,
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    simulated_payload["price_diagnostic_class"] = strict_price_diagnostic_class(simulated_payload)
    simulated_payload["price_required_for_strict_watch"] = strict_price_required_for_strict_watch(
        simulated_payload
    )
    simulated_payload["price_relevance_class"] = strict_price_relevance_class(simulated_payload)
    simulated_payload["price_context_diagnostic_class"] = strict_price_context_diagnostic_class(
        simulated_payload,
        preflip_by_city_date,
    )
    simulated_payload["effective_flow_blocker_class"] = strict_effective_flow_blocker_class(
        simulated_payload
    )
    simulated_payload["price_context_repair_class"] = strict_price_context_repair_class(
        simulated_payload
    )
    return simulated_payload


def build_payload(
    *,
    alignment_json: Path = ALIGNMENT_JSON,
    truth_json: Path = TRUTH_JSON,
    preflip_json: Path = PREFLIP_JSON,
    decision_json: Path = DECISION_JSON,
    telegram_blocker_json: Path = TELEGRAM_BLOCKER_JSON,
    source_drilldown_json: Path = SOURCE_DRILLDOWN_JSON,
    source_clearance_json: Path = SOURCE_CLEARANCE_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    alignment = read_json(alignment_json)
    truth_payload = read_json(truth_json)
    truth_by_icao_date = latest_truth_by_icao_date(truth_payload)
    preflip_payload = read_json(preflip_json)
    preflip_by_key = preflip_by_icao_date_bucket(preflip_payload)
    preflip_by_city_date = preflip_by_icao_date(preflip_payload)
    city_timing_by_icao_date_map = city_timing_by_icao_date(read_json(city_timing_json))
    telegram_blocker_payload = read_json(telegram_blocker_json)
    telegram_blocker_by_icao_date_strategy: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    telegram_blockers_by_icao_date: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for blocker_row in rows(telegram_blocker_payload):
        icao = str(blocker_row.get("icao") or "").strip().upper()
        local_date = str(blocker_row.get("local_date") or "").strip()
        strategy = str(blocker_row.get("strategy") or "").strip()
        if icao and local_date:
            telegram_blockers_by_icao_date[(icao, local_date)].append(blocker_row)
            if strategy:
                telegram_blocker_by_icao_date_strategy[(icao, local_date, strategy)] = blocker_row
    decision_by_icao = latest_decision_by_icao(read_json(decision_json))
    source_drilldown_by_icao: dict[str, Mapping[str, Any]] = {}
    for source_row in rows(read_json(source_drilldown_json)):
        icao = str(source_row.get("icao") or "").strip().upper()
        if icao:
            source_drilldown_by_icao[icao] = source_row
    source_clearance_by_icao: dict[str, Mapping[str, Any]] = {}
    for source_row in rows(read_json(source_clearance_json)):
        icao = str(source_row.get("icao") or "").strip().upper()
        if icao:
            source_clearance_by_icao[icao] = source_row
    out_rows = [
        simulate_row(
            row,
            truth_by_icao_date,
            preflip_by_key,
            preflip_by_city_date,
            city_timing_by_icao_date_map,
            telegram_blocker_by_icao_date_strategy,
            telegram_blockers_by_icao_date,
            decision_by_icao,
            source_drilldown_by_icao,
            source_clearance_by_icao,
        )
        for row in rows(alignment)
    ]
    merge_current_watch_focus(
        out_rows,
        telegram_payload=telegram_blocker_payload,
        source_drilldown_by_icao=source_drilldown_by_icao,
    )
    out_rows = dedupe_paper_cases(out_rows)
    out_rows.sort(
        key=lambda row: (
            row.get("paper_permission") != "paper_sim_weather_supported",
            row.get("paper_outcome") != "paper_win",
            -(safe_float(row.get("paper_pnl_usd"), -999.0) or -999.0),
            str(row.get("icao")),
        )
    )
    summary = summarize_paper_rows(
        out_rows,
        strict_supported_permission=STRICT_SUPPORTED_PERMISSION,
        soft_supported_permission=SOFT_SUPPORTED_PERMISSION,
        trial_supported_permission=TRIAL_SUPPORTED_PERMISSION,
        observation_permission=OBSERVATION_PERMISSION,
        tradable_paper_permissions=TRADABLE_PAPER_PERMISSIONS,
        simulated_paper_permissions=SIMULATED_PAPER_PERMISSIONS,
        money_lane_strategies=MONEY_LANE_STRATEGIES,
    )
    merge_summary_repair_focus(out_rows, summary)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "generated_at": generated,
        "mode": "weather_brain_paper_trade_simulator",
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "current_rows": summary.get("rows"),
        "strict_supported_rows": summary.get("strict_supported_rows"),
        "soft_supported_rows": summary.get("soft_supported_rows"),
        "trial_supported_rows": summary.get("trial_supported_rows"),
        "observation_candidate_rows": summary.get("paper_observation_candidate_rows"),
        "strict_closed_rows": summary.get("strict_closed_rows"),
        "soft_closed_rows": summary.get("soft_closed_rows"),
        "trial_closed_rows": summary.get("trial_closed_rows"),
        "observation_closed_rows": summary.get("paper_observation_closed_rows"),
        "supported_closed_rows": summary.get("supported_closed_rows"),
        "supported_pnl_usd": summary.get("supported_pnl_usd"),
        "supported_win_rate": summary.get("supported_win_rate"),
        "summary": summary,
        "rows": out_rows,
        "thresholds": {"stake_usd": STAKE_USD, "default_entry_price": DEFAULT_ENTRY_PRICE},
        "policy": {
            "city_level_quarantine_icaos": sorted(CITY_LEVEL_QUARANTINE_ICAOS),
            "shadow_only_strategies": sorted(SHADOW_ONLY_STRATEGIES),
        },
        "source_paths": {
            "alignment_json": str(alignment_json),
            "truth_json": str(truth_json),
            "preflip_json": str(preflip_json),
            "decision_json": str(decision_json),
            "telegram_blocker_json": str(telegram_blocker_json),
            "source_drilldown_json": str(source_drilldown_json),
            "source_clearance_json": str(source_clearance_json),
            "city_timing_json": str(city_timing_json),
        },
    }


def read_history_payload(path: Path = HISTORY_JSON) -> dict[str, Any]:
    return read_paper_trade_history_payload(path)


def build_history_payload(current_payload: Mapping[str, Any], previous_payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return build_paper_trade_history_payload(
        current_payload,
        previous_payload,
        output_json=OUTPUT_JSON,
        history_json=HISTORY_JSON,
    )


def write_outputs(payload: Mapping[str, Any], history_payload: Mapping[str, Any] | None = None) -> None:
    write_paper_trade_outputs(
        payload,
        history_payload,
        output_json=OUTPUT_JSON,
        output_md=OUTPUT_MD,
        output_csv=OUTPUT_CSV,
        history_json=HISTORY_JSON,
        history_md=HISTORY_MD,
        history_csv=HISTORY_CSV,
        csv_fields=CSV_FIELDS,
    )


def run_weather_brain_paper_trade_simulator() -> dict[str, Any]:
    payload = build_payload()
    history_payload = build_history_payload(payload, read_history_payload())
    payload["history_summary"] = history_payload.get("summary")
    write_outputs(payload, history_payload)
    return payload


def main() -> int:
    payload = run_weather_brain_paper_trade_simulator()
    s = payload["summary"]
    print(
        "weather_brain_paper_trade_simulator "
        f"rows={s['rows']} supported={s['paper_supported_rows']} "
        f"blocked_actionable={s['paper_actionable_blocked_rows']} "
        f"money_lane_blocked_actionable={s['paper_money_lane_actionable_blocked_rows']} "
        f"research_blocked_actionable={s['paper_research_actionable_blocked_rows']} "
        f"blocked_no_bucket={s['paper_blocked_strategy_without_bucket_rows']} "
        f"closed={s['paper_closed_rows']} pnl={s['paper_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
