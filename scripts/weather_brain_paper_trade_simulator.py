#!/usr/bin/env python3
"""Paper trade simulator gated by the updated weather brain.

This simulator replays strategy bucket candidates only after they pass through
weather_brain_strategy_alignment_board. It is paper-only and read-only: no real
orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.csv"
HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"
HISTORY_MD = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.md"
HISTORY_CSV = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.csv"

STAKE_USD = 1.0
DEFAULT_ENTRY_PRICE = 0.50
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
TRADABLE_PAPER_PERMISSIONS = {STRICT_SUPPORTED_PERMISSION, SOFT_SUPPORTED_PERMISSION}
SIMULATED_PAPER_PERMISSIONS = TRADABLE_PAPER_PERMISSIONS | {TRIAL_SUPPORTED_PERMISSION}
TRIAL_STRATEGIES = {
    "confirmed_bucket_lag",
    "fast_warm_breakout",
    "printed_bucket_market_lag_v2",
    "yes_ladder_hot",
}
PERMISSION_RANK = {
    "paper_blocked_missing_local_date": 0,
    "paper_review_only_city_quarantine": 1,
    "paper_blocked_by_signal_state": 2,
    "paper_blocked_waiting_near_peak": 2,
    "paper_blocked_after_fact_market_moved": 2,
    "paper_blocked_by_weather_brain": 3,
    "paper_shadow_only_strategy_policy": 4,
    "paper_watch_only_brain_uncertain": 5,
    TRIAL_SUPPORTED_PERMISSION: 6,
    SOFT_SUPPORTED_PERMISSION: 6,
    STRICT_SUPPORTED_PERMISSION: 7,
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


def parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def latest_truth_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if not icao or not local_date:
            continue
        key_tuple = (icao, local_date)
        key = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_key = str((out.get(key_tuple) or {}).get("detected_at_utc") or (out.get(key_tuple) or {}).get("snapshot_hour_utc") or "")
        if key_tuple not in out or key >= old_key:
            out[key_tuple] = row
    return out


def preflip_by_icao_date_bucket(payload: Mapping[str, Any]) -> dict[tuple[str, str, int], Mapping[str, Any]]:
    out: dict[tuple[str, str, int], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        bucket = bucket_int(row.get("candidate_next_bucket"))
        if bucket is None and str(row.get("candidate_bucket_source") or "") == "bucket_hold_primary":
            bucket = bucket_int(row.get("primary_bucket"))
        if icao and local_date and bucket is not None:
            out[(icao, local_date, bucket)] = row
    return out


def preflip_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def latest_decision_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        old_key = str((out.get(icao) or {}).get("generated_at_utc") or (out.get(icao) or {}).get("snapshot_hour_utc") or "")
        key = str(row.get("generated_at_utc") or row.get("snapshot_hour_utc") or "")
        if icao not in out or key >= old_key:
            out[icao] = row
    return out


def raw_strategy_price(row: Mapping[str, Any]) -> float | None:
    price = safe_float(row.get("strategy_price"))
    if price is None or price <= 0 or price >= 1:
        return None
    return price


def market_price_from_preflip(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> tuple[float | None, str]:
    if not preflip_bucket_matches_strategy(row, preflip):
        return None, ""
    market = preflip_market(preflip)
    side = str(row.get("side") or "").upper()
    yes = safe_float(market.get("candidate_market_yes_price"))
    no = safe_float(market.get("candidate_market_no_price"))
    if side == "YES" and yes is not None and 0 < yes < 1:
        return yes, "preflip_market_yes"
    if side == "NO":
        if no is not None and 0 < no < 1:
            return no, "preflip_market_no"
        if yes is not None and 0 < yes < 1:
            return round(1.0 - yes, 6), "preflip_market_no_from_yes_complement"
    return None, ""


def raw_entry_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> float | None:
    price = raw_strategy_price(row)
    if price is not None:
        return price
    if isinstance(preflip, Mapping):
        price, _source = market_price_from_preflip(row, preflip)
        if price is not None:
            return price
    return None


def entry_price_source(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> str:
    if raw_strategy_price(row) is not None:
        return "strategy_price"
    if isinstance(preflip, Mapping):
        price, source = market_price_from_preflip(row, preflip)
        if price is not None:
            return source
    return "default_entry_price"


def entry_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> float:
    price = raw_entry_price(row, preflip)
    return price if price is not None else DEFAULT_ENTRY_PRICE


def has_fresh_bucket_and_price(row: Mapping[str, Any], preflip: Mapping[str, Any] | None = None) -> bool:
    return bucket_int(row.get("strategy_bucket")) is not None and raw_entry_price(row, preflip) is not None and bool(str(row.get("local_date") or "").strip())


def preflip_bucket_matches_strategy(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    link = preflip_bucket_link(row, preflip)
    return (
        link["preflip_bucket_used_for_link"] is not None
        and link["preflip_bucket_used_for_link"] == bucket_int(row.get("strategy_bucket"))
        and str(link["preflip_bucket_link_status"]) in {"candidate_aligned", "bucket_hold_primary_aligned"}
    )


def preflip_bucket_link(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> dict[str, Any]:
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    candidate_bucket = bucket_int(preflip.get("candidate_next_bucket"))
    primary_bucket = bucket_int(preflip.get("primary_bucket"))
    source = str(preflip.get("candidate_bucket_source") or "")
    status = str(preflip.get("candidate_bucket_link_status") or "")

    if candidate_bucket is not None:
        used_bucket = candidate_bucket
        used_source = source or "candidate_next_bucket"
    elif source == "bucket_hold_primary" and primary_bucket is not None:
        used_bucket = primary_bucket
        used_source = "bucket_hold_primary"
    elif primary_bucket is not None:
        used_bucket = primary_bucket
        used_source = "primary_fallback"
    else:
        used_bucket = None
        used_source = "missing_candidate"

    if not status:
        if strategy_bucket is None:
            status = "missing_strategy_bucket"
        elif candidate_bucket is not None and candidate_bucket == strategy_bucket:
            status = "candidate_aligned"
        elif source == "bucket_hold_primary" and primary_bucket is not None and primary_bucket == strategy_bucket:
            status = "bucket_hold_primary_aligned"
        elif candidate_bucket is not None and strategy_bucket > candidate_bucket:
            status = "strategy_above_candidate"
        elif candidate_bucket is not None:
            status = "primary_fallback_mismatch"
        elif primary_bucket is not None and primary_bucket == strategy_bucket:
            status = "primary_fallback_aligned"
        elif primary_bucket is not None:
            status = "primary_fallback_mismatch"
        else:
            status = "missing_candidate"

    return {
        "preflip_bucket_used_for_link": used_bucket,
        "preflip_bucket_used_source": used_source,
        "preflip_bucket_link_status": status,
    }


def strategy_bucket_for_diagnostic(
    row: Mapping[str, Any],
    *,
    side: str,
    preflip_link: Mapping[str, Any],
) -> tuple[int | None, str]:
    explicit_bucket = bucket_int(row.get("strategy_bucket"))
    if explicit_bucket is not None:
        return explicit_bucket, "strategy_alignment"
    if side not in {"YES", "NO"}:
        return None, "missing_non_trade_diagnostic"
    linked_bucket = bucket_int(preflip_link.get("preflip_bucket_used_for_link"))
    if linked_bucket is not None:
        return linked_bucket, f"recovered_from_preflip:{preflip_link.get('preflip_bucket_link_status') or 'unknown'}"
    return None, "missing_trade_gap"


def has_source_block(row: Mapping[str, Any]) -> bool:
    text = "|".join(
        str(item)
        for item in (
            [
                row.get("weather_brain_gate"),
                row.get("strategy"),
                row.get("alignment_reason"),
                row.get("strategy_decision"),
            ]
            + list(row.get("strategy_blockers") or [])
        )
        if item
    ).lower()
    return any(
        token in text
        for token in (
            "source_conflict",
            "source_block",
            "source_repair_required",
            "blocked_by_source",
            "blocked_by_weather_brain_repair",
        )
    )


def current_decision_clears_source_repair(
    row: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None,
) -> bool:
    if not isinstance(current_decision, Mapping) or not current_decision:
        return False
    current_brain = str(current_decision.get("brain_verdict") or "")
    current_source = str(current_decision.get("source_trust") or "")
    current_gate_repaired = (
        current_brain != "brain_blocked_source"
        and current_source != "source_repair_required"
    )
    return has_source_block(row) and current_gate_repaired


def has_active_p0_p1(row: Mapping[str, Any]) -> bool:
    return str(row.get("gap_priority") or "").upper() in {"P0", "P1"}


def is_pre_peak_upper_no(row: Mapping[str, Any]) -> bool:
    return str(row.get("strategy") or "") == "pre_peak_stall_upper_NO" and str(row.get("side") or "").upper() == "NO"


def paper_outcome(row: Mapping[str, Any], truth: Mapping[str, Any]) -> tuple[str, bool | None]:
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    side = str(row.get("side") or "").upper()
    if strategy_bucket is None:
        return "paper_not_simulated_no_bucket", None
    if not truth or truth_bucket is None or str(truth.get("audit_verdict") or "") == "pending_truth":
        return "paper_pending_truth", None
    if side == "YES":
        win = truth_bucket == strategy_bucket
    elif side == "NO":
        win = truth_bucket != strategy_bucket
    else:
        return "paper_not_simulated_no_side", None
    return ("paper_win" if win else "paper_loss", win)


def pnl_for(*, win: bool | None, price: float, side: str) -> float | None:
    if win is None:
        return None
    if side not in {"YES", "NO"}:
        return None
    shares = STAKE_USD / price
    exit_price = 1.0 if win else 0.0
    return round(shares * (exit_price - price), 4)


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


def preflip_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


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
        or market_verdict == "after_fact_price"
        or market_status == "market_already_prices_candidate_high"
        or (yes is not None and yes >= 0.80)
        or (recent_lift is not None and recent_lift >= 0.35)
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


def safe_soft_paper_candidate(row: Mapping[str, Any], preflip: Mapping[str, Any]) -> bool:
    return (
        is_pre_peak_upper_no(row)
        and has_fresh_bucket_and_price(row, preflip)
        and not has_source_block(row)
        and not has_active_p0_p1(row)
    )


def exploratory_soft_support(
    row: Mapping[str, Any],
    *,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> bool:
    gate = str(row.get("weather_brain_gate") or "")
    if not safe_soft_paper_candidate(row, preflip):
        return False
    if gate in WATCH_ONLY_GATES:
        return True
    if preflip_status in {"cancelled", "weakened", "not_active"} and has_core_market_blocker(preflip):
        return paper_timing_label(preflip) in EARLY_PAPER_TIMING_STATES
    if cheap_early_no_bridge(row, preflip):
        return True
    return (
        gate == "runner_visible_but_brain_uncertain"
        and preflip_status == "not_linked"
    )


def soft_paper_reason(row: Mapping[str, Any], preflip_status: str, preflip: Mapping[str, Any]) -> str:
    gate = str(row.get("weather_brain_gate") or "")
    if gate in WATCH_ONLY_GATES:
        return f"watch_only_uncertain_gate:{gate}"
    if has_core_market_blocker(preflip):
        return "core_market_not_confirming_strategy_paper_soft"
    if cheap_early_no_bridge(row, preflip):
        return "cheap_early_no_paper_soft_bridge"
    return f"exploratory_soft_support:{preflip_status}"


def trial_paper_reason(row: Mapping[str, Any], *, preflip_status: str, preflip: Mapping[str, Any]) -> str:
    strategy = str(row.get("strategy") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("brain_verdict") or "")
    if gate in RUNNER_REVIEW_GATES:
        return f"paper_trial_runner_supported_review:{strategy or 'unknown_strategy'}"
    if strategy not in TRIAL_STRATEGIES:
        return ""
    if not has_fresh_bucket_and_price(row, preflip):
        return ""
    if has_source_block(row) or has_active_p0_p1(row):
        return ""
    if is_waiting_near_peak(preflip) or is_after_fact_market_moved(preflip):
        return ""
    if strategy == "confirmed_bucket_lag" and gate in SUPPORTED_GATES and brain not in {"brain_late_context", "brain_blocked_source"}:
        return f"paper_trial_confirmed_bucket_lag:{gate}"
    if strategy == "confirmed_bucket_lag" and gate in WATCH_ONLY_GATES and brain == "brain_uncertain":
        return f"paper_trial_confirmed_bucket_lag_watch:{gate}"
    if strategy == "fast_warm_breakout" and gate in {"weather_brain_runner_supported", "runner_visible_but_brain_uncertain"} and brain not in {"brain_late_context", "brain_blocked_source"}:
        return f"paper_trial_fast_warm_breakout:{gate}"
    if strategy == "yes_ladder_hot" and gate in WATCH_ONLY_GATES:
        return f"paper_trial_yes_ladder_hot_watch:{gate}"
    return ""


def diagnostic_blocker_class(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    if permission in SIMULATED_PAPER_PERMISSIONS:
        return "passed"
    timing = paper_timing_label(preflip)
    stale_source_repair_cleared = current_decision_clears_source_repair(row, current_decision)
    if permission == "paper_blocked_waiting_near_peak":
        return "timing"
    if permission == "paper_blocked_after_fact_market_moved":
        return "timing"
    if preflip_status in {"cancelled", "weakened", "not_active"} and timing not in {"entry_window", "unknown"}:
        return "timing"
    if has_source_block(row) and not stale_source_repair_cleared:
        return "source"
    if has_active_p0_p1(row) and not stale_source_repair_cleared:
        return "brain"
    if permission == "paper_shadow_only_strategy_policy":
        return "policy"
    if permission == "paper_watch_only_brain_uncertain":
        return "brain"
    if "no_strategy_bucket_alignment" in preflip_reasons(preflip):
        return "bucket_alignment"
    if has_core_market_blocker(preflip):
        return "core_market"
    if str(row.get("weather_brain_gate") or "") == "strategy_without_bucket":
        return "bucket_alignment"
    if permission == "paper_blocked_by_weather_brain":
        return "brain"
    if raw_entry_price(row, preflip) is None:
        return "price"
    if permission == "paper_blocked_by_signal_state":
        return "signal_state"
    return "other"


def diagnostic_blocker_subclass(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    blocker = diagnostic_blocker_class(
        row,
        permission=permission,
        preflip_status=preflip_status,
        preflip=preflip,
        current_decision=current_decision,
    )
    if blocker == "passed":
        return "passed"
    gate = str(row.get("weather_brain_gate") or "")
    timing = paper_timing_label(preflip)
    if blocker == "timing":
        if permission == "paper_blocked_waiting_near_peak" or timing == "waiting_near_peak_confirmation":
            return "timing_waiting_near_peak_confirmation"
        if permission == "paper_blocked_after_fact_market_moved":
            return "timing_after_fact_market_moved"
        if timing == "too_early_preheat":
            return f"timing_too_early_preheat:{preflip_status or 'unknown_signal'}"
        if timing == "late_hold":
            return f"timing_late_hold:{preflip_status or 'unknown_signal'}"
        return f"timing_{timing or 'unknown'}:{preflip_status or 'unknown_signal'}"
    if blocker == "brain":
        if has_active_p0_p1(row):
            return "brain_active_p0_p1"
        if permission == "paper_watch_only_brain_uncertain":
            return f"watch_only_brain_uncertain:{gate or 'unknown'}"
        if gate == "strategy_contradicts_weather_brain":
            return "brain_strategy_contradicts_weather_brain"
        if gate == "strategy_without_bucket":
            return "brain_strategy_without_bucket"
        if gate in WATCH_ONLY_GATES:
            return f"brain_uncertain_watch_gate:{gate}"
        return f"brain_gate:{gate or 'unknown'}"
    if blocker == "signal_state":
        return f"signal_state:{preflip_status or 'unknown'}"
    if blocker == "bucket_alignment":
        if gate == "strategy_without_bucket":
            return "strategy_without_bucket"
        return f"bucket_alignment:{preflip_status or 'unknown'}"
    if blocker == "core_market":
        return "core_market_not_confirming_strategy"
    if blocker == "price":
        return "price_missing_or_defaulted"
    if blocker == "source":
        return "source_block_or_repair_required"
    if blocker == "policy":
        return "policy_shadow_only_strategy"
    if permission == "paper_watch_only_brain_uncertain":
        return f"watch_only_brain_uncertain:{gate or 'unknown'}"
    return f"{blocker}:{permission or 'unknown_permission'}"


def preflip_reasons(preflip: Mapping[str, Any]) -> list[str]:
    signal_state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    reasons = signal_state.get("reasons") if isinstance(signal_state, Mapping) else []
    if isinstance(reasons, list):
        return [str(reason) for reason in reasons if str(reason)]
    return []


def diagnostic_blocker_reason_group(
    row: Mapping[str, Any],
    *,
    permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
    current_decision: Mapping[str, Any] | None = None,
) -> str:
    subclass = diagnostic_blocker_subclass(
        row,
        permission=permission,
        preflip_status=preflip_status,
        preflip=preflip,
        current_decision=current_decision,
    )
    reasons = set(preflip_reasons(preflip))
    if subclass == "passed":
        return "passed"
    if subclass == "timing_after_fact_market_moved" or "market_already_moved" in reasons:
        return "after_fact_market_already_moved"
    if subclass == "timing_waiting_near_peak_confirmation":
        return "waiting_near_peak_confirmation"
    if {"no_strategy_bucket_alignment", "core_market_not_confirming_strategy"} <= reasons:
        return "no_strategy_bucket_alignment_and_core_market_not_confirming"
    if (
        "late_context" in reasons
        or any(reason.startswith("brain_context:brain_late_context") for reason in reasons)
        or "core_not_bucket_hold_ready:core_blocked_late" in reasons
    ):
        return "late_context_core_blocked"
    if "core_market_not_confirming_strategy" in reasons:
        return "core_market_not_confirming_strategy"
    if "no_strategy_bucket_alignment" in reasons:
        return "no_strategy_bucket_alignment"
    if subclass == "brain_strategy_contradicts_weather_brain":
        return "strategy_bucket_not_primary_or_runner"
    if subclass.startswith("watch_only_brain_uncertain"):
        return "watch_only_brain_uncertain"
    if subclass.startswith("brain_gate:weather_brain_bucket_hold_supported"):
        return "bucket_hold_supported_not_strict_paper"
    if subclass == "price_missing_or_defaulted":
        return "missing_or_defaulted_entry_price"
    if subclass == "source_block_or_repair_required":
        return "source_block_or_repair_required"
    return subclass


def sim_permission(
    row: Mapping[str, Any],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
) -> tuple[str, str, Mapping[str, Any]]:
    gate = str(row.get("weather_brain_gate") or "")
    preflip_status, preflip = preflip_signal_status(row, preflip_by_key, preflip_by_city_date)
    city_preflip = preflip if preflip else preflip_by_city_date.get((str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip()), {})
    if is_waiting_near_peak(city_preflip):
        return "paper_blocked_waiting_near_peak", preflip_status, city_preflip
    if is_after_fact_market_moved(city_preflip):
        return "paper_blocked_after_fact_market_moved", preflip_status, city_preflip
    if exploratory_soft_support(row, preflip_status=preflip_status, preflip=city_preflip):
        return SOFT_SUPPORTED_PERMISSION, preflip_status, city_preflip
    if preflip_status in {"cancelled", "weakened", "not_active"}:
        return "paper_blocked_by_signal_state", preflip_status, city_preflip
    if bucket_hold_paper_supported(row, preflip_status=preflip_status, preflip=preflip):
        return STRICT_SUPPORTED_PERMISSION, preflip_status, preflip
    if gate in STRICT_SUPPORTED_GATES:
        return STRICT_SUPPORTED_PERMISSION, preflip_status, preflip
    if gate in RUNNER_REVIEW_GATES:
        return TRIAL_SUPPORTED_PERMISSION, preflip_status, preflip
    trial_reason = trial_paper_reason(row, preflip_status=preflip_status, preflip=city_preflip)
    if trial_reason:
        return TRIAL_SUPPORTED_PERMISSION, preflip_status, city_preflip
    if gate in WATCH_ONLY_GATES:
        return "paper_watch_only_brain_uncertain", preflip_status, city_preflip
    return "paper_blocked_by_weather_brain", preflip_status, city_preflip


def operational_policy_override(
    row: Mapping[str, Any],
    *,
    paper_permission: str,
    preflip_status: str,
    preflip: Mapping[str, Any],
) -> tuple[str, str]:
    if paper_permission not in TRADABLE_PAPER_PERMISSIONS:
        return paper_permission, ""
    if not str(row.get("local_date") or "").strip():
        return "paper_blocked_missing_local_date", "missing_local_date"
    icao = str(row.get("icao") or "").strip().upper()
    strategy = str(row.get("strategy") or "").strip()
    if icao in CITY_LEVEL_QUARANTINE_ICAOS:
        return "paper_review_only_city_quarantine", f"city_quarantine:{icao}"
    if bucket_hold_paper_supported(row, preflip_status=preflip_status, preflip=preflip):
        return paper_permission, ""
    if strategy in SHADOW_ONLY_STRATEGIES:
        gate = str(row.get("weather_brain_gate") or "")
        return TRIAL_SUPPORTED_PERMISSION, f"paper_trial_printed_bucket_market_lag_v2:{gate}"
    return paper_permission, ""


def simulate_row(
    row: Mapping[str, Any],
    truth_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    preflip_by_key: Mapping[tuple[str, str, int], Mapping[str, Any]],
    preflip_by_city_date: Mapping[tuple[str, str], Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "").strip()
    current_decision = (decision_by_icao or {}).get(icao, {})
    current_brain_verdict = current_decision.get("brain_verdict") if isinstance(current_decision, Mapping) else None
    current_source_trust = current_decision.get("source_trust") if isinstance(current_decision, Mapping) else None
    decision_snapshot_mismatch = bool(current_brain_verdict and current_brain_verdict != row.get("brain_verdict"))
    current_decision_repair_cleared = current_decision_clears_source_repair(row, current_decision)
    truth = truth_by_icao_date.get((icao, local_date), {}) if local_date else {}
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
    permission, policy_reason = operational_policy_override(
        row,
        paper_permission=base_permission,
        preflip_status=preflip_status,
        preflip=preflip,
    )
    if permission not in SIMULATED_PAPER_PERMISSIONS and outcome in {"paper_win", "paper_loss"}:
        outcome = "paper_blocked_replay_" + ("would_win" if win else "would_lose")
    signal_state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    diagnostic_class = diagnostic_blocker_class(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision)
    diagnostic_subclass = diagnostic_blocker_subclass(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision)
    trial_reason = None
    if permission == TRIAL_SUPPORTED_PERMISSION:
        trial_reason = policy_reason if str(policy_reason).startswith("paper_trial_") else trial_paper_reason(row, preflip_status=preflip_status, preflip=preflip)
    return {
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
        "side": side,
        "strategy_bucket": diagnostic_strategy_bucket,
        "original_strategy_bucket": bucket_int(row.get("strategy_bucket")),
        "strategy_bucket_source_for_diagnostic": diagnostic_strategy_bucket_source,
        "strategy_bucket_missing_class": strategy_bucket_missing_class(row),
        "entry_price": price,
        "entry_price_raw": raw_price,
        "entry_price_defaulted": raw_price is None,
        "entry_price_source": price_source,
        "stake_usd": STAKE_USD,
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "current_brain_verdict": current_brain_verdict,
        "current_source_trust": current_source_trust,
        "decision_snapshot_mismatch": decision_snapshot_mismatch,
        "current_decision_repair_cleared": current_decision_repair_cleared,
        "brain_primary_bucket": row.get("brain_primary_bucket"),
        "brain_runner_buckets": row.get("brain_runner_buckets") or [],
        "gap_priority": row.get("gap_priority"),
        "truth_bucket": truth.get("truth_bucket"),
        "truth_audit_verdict": truth.get("audit_verdict"),
        "truth_source": truth.get("truth_source"),
        "paper_permission": permission,
        "base_paper_permission": base_permission,
        "paper_soft_reason": soft_paper_reason(row, preflip_status, preflip) if permission == SOFT_SUPPORTED_PERMISSION else None,
        "paper_trial_reason": trial_reason,
        "paper_timing_label": paper_timing_label(preflip),
        "candidate_bucket_source": preflip.get("candidate_bucket_source") if isinstance(preflip, Mapping) else None,
        **preflip_link,
        "diagnostic_blocker_class": diagnostic_class,
        "diagnostic_blocker_subclass": diagnostic_subclass,
        "diagnostic_blocker_reason_group": diagnostic_blocker_reason_group(row, permission=permission, preflip_status=preflip_status, preflip=preflip, current_decision=current_decision),
        "operational_policy_reason": policy_reason or None,
        "preflip_signal_status": preflip_status,
        "preflip_alert_status": preflip.get("alert_status") if preflip else None,
        "preflip_signal_reasons": signal_state.get("reasons") if isinstance(signal_state, Mapping) else [],
        "paper_outcome": outcome,
        "paper_win": win if permission in SIMULATED_PAPER_PERMISSIONS else None,
        "paper_pnl_usd": pnl_for(win=win, price=price, side=side) if permission in SIMULATED_PAPER_PERMISSIONS else None,
        "alignment_reason": row.get("alignment_reason"),
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def paper_case_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, int | None]:
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
        bucket_int(row.get("strategy_bucket")),
    )


def paper_case_key_text(row: Mapping[str, Any]) -> str:
    return "|".join("" if item is None else str(item) for item in paper_case_key(row))


def paper_case_rank(row: Mapping[str, Any]) -> tuple[int, int, float, str]:
    permission = str(row.get("paper_permission") or "")
    outcome = str(row.get("paper_outcome") or "")
    closed = 1 if outcome in {"paper_win", "paper_loss", "paper_blocked_replay_would_win", "paper_blocked_replay_would_lose"} else 0
    pnl = safe_float(row.get("paper_pnl_usd"), -999.0)
    return (
        PERMISSION_RANK.get(permission, 3),
        closed,
        pnl if pnl is not None else -999.0,
        str(row.get("source_board") or ""),
    )


def conservative_permission_seen(items: list[Mapping[str, Any]]) -> str | None:
    permissions = [str(item.get("paper_permission") or "") for item in items if str(item.get("paper_permission") or "")]
    if not permissions:
        return None
    return min(permissions, key=lambda permission: PERMISSION_RANK.get(permission, 3))


def dedupe_paper_cases(rows_to_score: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, str, int | None], list[Mapping[str, Any]]] = {}
    order: list[tuple[str, str, str, str, int | None]] = []
    for row in rows_to_score:
        key = paper_case_key(row)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(row)

    deduped: list[dict[str, Any]] = []
    for key in order:
        items = groups[key]
        representative = max(items, key=paper_case_rank)
        merged = dict(representative)
        history_key = paper_case_key_text(merged)
        merged["paper_case_duplicate_count"] = len(items)
        merged["paper_case_history_key"] = history_key
        merged["paper_case_source_boards"] = sorted({str(item.get("source_board") or "") for item in items if item.get("source_board")})
        merged["paper_case_permissions_seen"] = sorted({str(item.get("paper_permission") or "") for item in items if item.get("paper_permission")})
        merged["paper_case_outcomes_seen"] = sorted({str(item.get("paper_outcome") or "") for item in items if item.get("paper_outcome")})
        merged["most_conservative_permission_seen"] = conservative_permission_seen(items)
        merged["paper_case_canonical_selection"] = "highest_evidence_permission"
        deduped.append(merged)
    return deduped


REQUIRED_LINEAGE_FIELDS = [
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "paper_case_history_key",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "candidate_bucket_source",
    "truth_source",
]


def lineage_value(row: Mapping[str, Any], field: str) -> Any:
    if field == "candidate_bucket_source":
        return row.get("candidate_bucket_source") or row.get("preflip_bucket_used_source")
    return row.get(field)


def strategy_bucket_missing_class(row: Mapping[str, Any]) -> str | None:
    if row.get("strategy_bucket") not in (None, "", [], {}):
        return None
    side = str(row.get("side") or "").strip().upper()
    if side in {"WAIT", "DO_NOT_TOUCH", "OBSERVE", "WATCH"}:
        return "strategy_bucket_missing_non_trade_diagnostic"
    if side in {"YES", "NO"}:
        return "strategy_bucket_missing_trade_gap"
    return "strategy_bucket_missing_unknown_side"


def lineage_summary(rows_to_score: list[Mapping[str, Any]], *, run_today: date) -> dict[str, Any]:
    missing_by_field: Counter[str] = Counter()
    missing_strategy_bucket_by_class: Counter[str] = Counter()
    unjoinable = 0
    stale_local_date = 0
    for row in rows_to_score:
        missing_fields = []
        bucket_missing_class = strategy_bucket_missing_class(row)
        if bucket_missing_class:
            missing_strategy_bucket_by_class[bucket_missing_class] += 1
        for field in REQUIRED_LINEAGE_FIELDS:
            value = lineage_value(row, field)
            if value in (None, "", [], {}):
                missing_by_field[field] += 1
                missing_fields.append(field)
        critical_missing = set(missing_fields) & {"icao", "local_date", "strategy", "side"}
        if "strategy_bucket" in missing_fields and bucket_missing_class != "strategy_bucket_missing_non_trade_diagnostic":
            critical_missing.add("strategy_bucket")
        if critical_missing:
            unjoinable += 1
        local_date = parse_date(row.get("local_date"))
        if local_date is not None and local_date < run_today:
            stale_local_date += 1
    return {
        "lineage_missing_by_field": dict(missing_by_field),
        "missing_strategy_bucket_by_class": dict(missing_strategy_bucket_by_class),
        "joinable_rows": max(0, len(rows_to_score) - unjoinable),
        "unjoinable_rows": unjoinable,
        "stale_local_date_rows": stale_local_date,
    }


def summarize(rows_to_score: list[Mapping[str, Any]]) -> dict[str, Any]:
    supported = [row for row in rows_to_score if row.get("paper_permission") == STRICT_SUPPORTED_PERMISSION]
    soft_supported = [row for row in rows_to_score if row.get("paper_permission") == SOFT_SUPPORTED_PERMISSION]
    trial_supported = [row for row in rows_to_score if row.get("paper_permission") == TRIAL_SUPPORTED_PERMISSION]
    all_supported = [row for row in rows_to_score if row.get("paper_permission") in TRADABLE_PAPER_PERMISSIONS]
    all_simulated = [row for row in rows_to_score if row.get("paper_permission") in SIMULATED_PAPER_PERMISSIONS]
    closed = [row for row in supported if row.get("paper_pnl_usd") is not None]
    soft_closed = [row for row in soft_supported if row.get("paper_pnl_usd") is not None]
    trial_closed = [row for row in trial_supported if row.get("paper_pnl_usd") is not None]
    all_closed = [row for row in all_supported if row.get("paper_pnl_usd") is not None]
    all_simulated_closed = [row for row in all_simulated if row.get("paper_pnl_usd") is not None]
    wins = sum(1 for row in closed if row.get("paper_win") is True)
    losses = sum(1 for row in closed if row.get("paper_win") is False)
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    soft_wins = sum(1 for row in soft_closed if row.get("paper_win") is True)
    soft_losses = sum(1 for row in soft_closed if row.get("paper_win") is False)
    soft_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in soft_closed), 4)
    trial_wins = sum(1 for row in trial_closed if row.get("paper_win") is True)
    trial_losses = sum(1 for row in trial_closed if row.get("paper_win") is False)
    trial_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in trial_closed), 4)
    all_wins = sum(1 for row in all_closed if row.get("paper_win") is True)
    all_losses = sum(1 for row in all_closed if row.get("paper_win") is False)
    all_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in all_closed), 4)
    all_simulated_wins = sum(1 for row in all_simulated_closed if row.get("paper_win") is True)
    all_simulated_losses = sum(1 for row in all_simulated_closed if row.get("paper_win") is False)
    all_simulated_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in all_simulated_closed), 4)
    by_preflip_bucket_used_source = Counter(str(row.get("preflip_bucket_used_source") or "unknown") for row in rows_to_score)
    by_preflip_bucket_link_status = Counter(str(row.get("preflip_bucket_link_status") or "unknown") for row in rows_to_score)
    lineage = lineage_summary(rows_to_score, run_today=datetime.now(timezone.utc).date())
    return {
        "rows": len(rows_to_score),
        "raw_rows_before_dedup": sum(int(row.get("paper_case_duplicate_count") or 1) for row in rows_to_score),
        "duplicate_paper_cases": sum(1 for row in rows_to_score if int(row.get("paper_case_duplicate_count") or 1) > 1),
        "duplicate_rows_removed": sum(max(0, int(row.get("paper_case_duplicate_count") or 1) - 1) for row in rows_to_score),
        "paper_supported_rows": len(supported),
        "paper_soft_supported_rows": len(soft_supported),
        "paper_trial_supported_rows": len(trial_supported),
        "paper_supported_rows_all": len(all_supported),
        "paper_simulated_rows_all": len(all_simulated),
        "paper_closed_rows": len(closed),
        "paper_soft_closed_rows": len(soft_closed),
        "paper_trial_closed_rows": len(trial_closed),
        "paper_closed_rows_all": len(all_closed),
        "paper_simulated_closed_rows_all": len(all_simulated_closed),
        "paper_pending_truth_rows": sum(1 for row in supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_soft_pending_truth_rows": sum(1 for row in soft_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_trial_pending_truth_rows": sum(1 for row in trial_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_pending_truth_rows_all": sum(1 for row in all_supported if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_simulated_pending_truth_rows_all": sum(1 for row in all_simulated if row.get("paper_outcome") == "paper_pending_truth"),
        "paper_wins": wins,
        "paper_losses": losses,
        "paper_win_rate": round(wins / len(closed), 4) if closed else None,
        "paper_pnl_usd": pnl,
        "paper_soft_wins": soft_wins,
        "paper_soft_losses": soft_losses,
        "paper_soft_win_rate": round(soft_wins / len(soft_closed), 4) if soft_closed else None,
        "paper_soft_pnl_usd": soft_pnl,
        "paper_trial_wins": trial_wins,
        "paper_trial_losses": trial_losses,
        "paper_trial_win_rate": round(trial_wins / len(trial_closed), 4) if trial_closed else None,
        "paper_trial_pnl_usd": trial_pnl,
        "paper_wins_all": all_wins,
        "paper_losses_all": all_losses,
        "paper_win_rate_all": round(all_wins / len(all_closed), 4) if all_closed else None,
        "paper_pnl_usd_all": all_pnl,
        "paper_simulated_wins_all": all_simulated_wins,
        "paper_simulated_losses_all": all_simulated_losses,
        "paper_simulated_win_rate_all": round(all_simulated_wins / len(all_simulated_closed), 4) if all_simulated_closed else None,
        "paper_simulated_pnl_usd_all": all_simulated_pnl,
        "by_preflip_bucket_used_source": dict(by_preflip_bucket_used_source),
        "by_preflip_bucket_link_status": dict(by_preflip_bucket_link_status),
        "by_permission": dict(Counter(str(row.get("paper_permission")) for row in rows_to_score)),
        "by_base_permission": dict(Counter(str(row.get("base_paper_permission")) for row in rows_to_score)),
        "by_outcome": dict(Counter(str(row.get("paper_outcome")) for row in rows_to_score)),
        "by_gate": dict(Counter(str(row.get("weather_brain_gate")) for row in rows_to_score)),
        "by_strategy": dict(Counter(str(row.get("strategy")) for row in supported)),
        "by_strategy_all_supported": dict(Counter(str(row.get("strategy")) for row in all_supported)),
        "by_strategy_trial_supported": dict(Counter(str(row.get("strategy")) for row in trial_supported)),
        "by_strategy_all_simulated": dict(Counter(str(row.get("strategy")) for row in all_simulated)),
        "by_soft_reason": dict(Counter(str(row.get("paper_soft_reason")) for row in soft_supported if row.get("paper_soft_reason"))),
        "by_trial_reason": dict(Counter(str(row.get("paper_trial_reason")) for row in trial_supported if row.get("paper_trial_reason"))),
        "by_timing_label": dict(Counter(str(row.get("paper_timing_label")) for row in rows_to_score)),
        "by_diagnostic_blocker_class": dict(Counter(str(row.get("diagnostic_blocker_class")) for row in rows_to_score)),
        "by_diagnostic_blocker_subclass": dict(Counter(str(row.get("diagnostic_blocker_subclass")) for row in rows_to_score)),
        "by_diagnostic_blocker_reason_group": dict(Counter(str(row.get("diagnostic_blocker_reason_group")) for row in rows_to_score)),
        "policy_overrides": dict(Counter(str(row.get("operational_policy_reason")) for row in rows_to_score if row.get("operational_policy_reason"))),
        **lineage,
    }


def build_payload(
    *,
    alignment_json: Path = ALIGNMENT_JSON,
    truth_json: Path = TRUTH_JSON,
    preflip_json: Path = PREFLIP_JSON,
    decision_json: Path = DECISION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    alignment = read_json(alignment_json)
    truth_payload = read_json(truth_json)
    truth_by_icao_date = latest_truth_by_icao_date(truth_payload)
    preflip_payload = read_json(preflip_json)
    preflip_by_key = preflip_by_icao_date_bucket(preflip_payload)
    preflip_by_city_date = preflip_by_icao_date(preflip_payload)
    decision_by_icao = latest_decision_by_icao(read_json(decision_json))
    out_rows = [
        simulate_row(row, truth_by_icao_date, preflip_by_key, preflip_by_city_date, decision_by_icao)
        for row in rows(alignment)
    ]
    out_rows = dedupe_paper_cases(out_rows)
    out_rows.sort(
        key=lambda row: (
            row.get("paper_permission") != "paper_sim_weather_supported",
            row.get("paper_outcome") != "paper_win",
            -(safe_float(row.get("paper_pnl_usd"), -999.0) or -999.0),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_paper_trade_simulator",
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "thresholds": {"stake_usd": STAKE_USD, "default_entry_price": DEFAULT_ENTRY_PRICE},
        "policy": {
            "city_level_quarantine_icaos": sorted(CITY_LEVEL_QUARANTINE_ICAOS),
            "shadow_only_strategies": sorted(SHADOW_ONLY_STRATEGIES),
        },
        "source_paths": {"alignment_json": str(alignment_json), "truth_json": str(truth_json), "preflip_json": str(preflip_json), "decision_json": str(decision_json)},
    }


def read_history_payload(path: Path = HISTORY_JSON) -> dict[str, Any]:
    if not path.exists():
        return {"rows": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"rows": []}
    return payload if isinstance(payload, dict) else {"rows": []}


def merge_seen_values(previous: Mapping[str, Any], current: Mapping[str, Any], key: str) -> list[str]:
    seen = set()
    for value in previous.get(key) or []:
        if str(value):
            seen.add(str(value))
    value = current.get(key)
    if value not in (None, ""):
        seen.add(str(value))
    return sorted(seen)


def has_closed_outcome(row: Mapping[str, Any]) -> bool:
    return str(row.get("paper_outcome") or "") in {"paper_win", "paper_loss"}


def merge_history_rows(
    *,
    current_rows: list[Mapping[str, Any]],
    previous_rows: list[Mapping[str, Any]],
    generated_at_utc: str,
) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for row in previous_rows:
        if not isinstance(row, Mapping):
            continue
        key = str(row.get("paper_case_history_key") or paper_case_key_text(row))
        if key:
            by_key[key] = dict(row)

    for current in current_rows:
        key = paper_case_key_text(current)
        previous = by_key.get(key, {})
        merged = dict(current)
        first_seen = previous.get("first_seen_at_utc") or generated_at_utc
        seen_count = int(safe_float(previous.get("history_seen_count"), 0) or 0) + 1
        permissions_seen = merge_seen_values(previous, current, "paper_permissions_seen_history")
        outcomes_seen = merge_seen_values(previous, current, "paper_outcomes_seen_history")

        current_permission = str(current.get("paper_permission") or "")
        current_outcome = str(current.get("paper_outcome") or "")
        if current_permission:
            permissions_seen = sorted(set(permissions_seen) | {current_permission})
        if current_outcome:
            outcomes_seen = sorted(set(outcomes_seen) | {current_outcome})

        previous_closed = bool(previous.get("ever_closed"))
        current_closed = has_closed_outcome(current)
        if current_closed:
            historical_outcome = current.get("paper_outcome")
            historical_win = current.get("paper_win")
            historical_pnl = current.get("paper_pnl_usd")
            historical_truth = current.get("truth_bucket")
            historical_closed_at = generated_at_utc
        else:
            historical_outcome = previous.get("historical_paper_outcome")
            historical_win = previous.get("historical_paper_win")
            historical_pnl = previous.get("historical_paper_pnl_usd")
            historical_truth = previous.get("historical_truth_bucket")
            historical_closed_at = previous.get("historical_closed_at_utc")

        merged.update(
            {
                "paper_case_history_key": key,
                "first_seen_at_utc": first_seen,
                "last_seen_at_utc": generated_at_utc,
                "history_seen_count": seen_count,
                "current_paper_permission": current_permission,
                "current_paper_outcome": current_outcome,
                "paper_permissions_seen_history": permissions_seen,
                "paper_outcomes_seen_history": outcomes_seen,
                "ever_strict_supported": previous.get("ever_strict_supported") is True or current_permission == STRICT_SUPPORTED_PERMISSION,
                "ever_soft_supported": previous.get("ever_soft_supported") is True or current_permission == SOFT_SUPPORTED_PERMISSION,
                "ever_trial_supported": previous.get("ever_trial_supported") is True or current_permission == TRIAL_SUPPORTED_PERMISSION,
                "ever_simulated": previous.get("ever_simulated") is True or current_permission in SIMULATED_PAPER_PERMISSIONS,
                "ever_closed": previous_closed or current_closed,
                "historical_paper_outcome": historical_outcome,
                "historical_paper_win": historical_win,
                "historical_paper_pnl_usd": historical_pnl,
                "historical_truth_bucket": historical_truth,
                "historical_closed_at_utc": historical_closed_at,
            }
        )
        by_key[key] = merged

    return sorted(
        by_key.values(),
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
            str(row.get("side") or ""),
            str(row.get("strategy_bucket") or ""),
        ),
    )


def summarize_history(history_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in history_rows if row.get("ever_closed") is True]
    strict = [row for row in history_rows if row.get("ever_strict_supported") is True]
    soft = [row for row in history_rows if row.get("ever_soft_supported") is True]
    trial = [row for row in history_rows if row.get("ever_trial_supported") is True]
    strict_closed = [row for row in strict if row.get("ever_closed") is True]
    soft_closed = [row for row in soft if row.get("ever_closed") is True]
    trial_closed = [row for row in trial if row.get("ever_closed") is True]

    def perf(rows_in: list[Mapping[str, Any]]) -> dict[str, Any]:
        wins = sum(1 for row in rows_in if row.get("historical_paper_win") is True)
        losses = sum(1 for row in rows_in if row.get("historical_paper_win") is False)
        pnl = round(sum(safe_float(row.get("historical_paper_pnl_usd"), 0.0) or 0.0 for row in rows_in), 4)
        return {
            "closed_rows": len(rows_in),
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / len(rows_in), 4) if rows_in else None,
            "pnl_usd": pnl,
        }

    return {
        "history_rows": len(history_rows),
        "history_ever_simulated_rows": sum(1 for row in history_rows if row.get("ever_simulated") is True),
        "history_ever_strict_supported_rows": len(strict),
        "history_ever_soft_supported_rows": len(soft),
        "history_ever_trial_supported_rows": len(trial),
        "history_ever_closed_rows": len(closed),
        "history_strict_performance": perf(strict_closed),
        "history_soft_performance": perf(soft_closed),
        "history_trial_performance": perf(trial_closed),
        "history_by_current_permission": dict(Counter(str(row.get("current_paper_permission")) for row in history_rows)),
        "history_by_permission_seen": dict(
            Counter(
                permission
                for row in history_rows
                for permission in (row.get("paper_permissions_seen_history") or [])
            )
        ),
    }


def build_history_payload(current_payload: Mapping[str, Any], previous_payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
    generated = str(current_payload.get("generated_at_utc") or now_utc())
    current_rows = [row for row in current_payload.get("rows") or [] if isinstance(row, Mapping)]
    previous_rows = [row for row in (previous_payload or {}).get("rows") or [] if isinstance(row, Mapping)]
    history_rows = merge_history_rows(
        current_rows=current_rows,
        previous_rows=previous_rows,
        generated_at_utc=generated,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_paper_trade_simulator_history",
        "read_only": True,
        "paper_only": True,
        "summary": summarize_history(history_rows),
        "rows": history_rows,
        "source_paths": {
            "current_snapshot": str(OUTPUT_JSON),
            "previous_history": str(HISTORY_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Paper Trade Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only simulation gated by weather brain**. No real orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Raw rows before dedup: **{s.get('raw_rows_before_dedup')}**",
        f"- Duplicate paper cases / rows removed: **{s.get('duplicate_paper_cases')} / {s.get('duplicate_rows_removed')}**",
        f"- Weather-supported paper rows: **{s.get('paper_supported_rows')}**",
        f"- Soft-supported paper rows: **{s.get('paper_soft_supported_rows')}**",
        f"- Trial-supported paper rows: **{s.get('paper_trial_supported_rows')}**",
        f"- All tradable paper rows: **{s.get('paper_supported_rows_all')}**",
        f"- All simulated paper rows: **{s.get('paper_simulated_rows_all')}**",
        f"- Closed paper rows: **{s.get('paper_closed_rows')}**",
        f"- Soft-closed paper rows: **{s.get('paper_soft_closed_rows')}**",
        f"- Trial-closed paper rows: **{s.get('paper_trial_closed_rows')}**",
        f"- Pending truth rows: **{s.get('paper_pending_truth_rows')}**",
        f"- Soft pending truth rows: **{s.get('paper_soft_pending_truth_rows')}**",
        f"- Trial pending truth rows: **{s.get('paper_trial_pending_truth_rows')}**",
        f"- Paper wins/losses: **{s.get('paper_wins')} / {s.get('paper_losses')}**",
        f"- Paper PnL: **{s.get('paper_pnl_usd')}**",
        f"- Soft paper PnL: **{s.get('paper_soft_pnl_usd')}**",
        f"- Trial paper PnL: **{s.get('paper_trial_pnl_usd')}**",
        f"- Preflip bucket sources: `{s.get('by_preflip_bucket_used_source')}`",
        f"- Preflip bucket link status: `{s.get('by_preflip_bucket_link_status')}`",
        "",
        "| Permission | Outcome | ICAO | Strategy | Side | Bucket | Gate | Truth | PnL |",
        "|---|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {perm} | {outcome} | `{icao}` | {strategy} | {side} | {bucket} | {gate} | {truth} | {pnl} |".format(
                perm=row.get("paper_permission"),
                outcome=row.get("paper_outcome"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                gate=row.get("weather_brain_gate"),
                truth=row.get("truth_bucket"),
                pnl=row.get("paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"


def render_history_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    strict = s.get("history_strict_performance") if isinstance(s.get("history_strict_performance"), Mapping) else {}
    soft = s.get("history_soft_performance") if isinstance(s.get("history_soft_performance"), Mapping) else {}
    trial = s.get("history_trial_performance") if isinstance(s.get("history_trial_performance"), Mapping) else {}
    lines = [
        "# Weather Brain Paper Trade Simulator History",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **persistent paper simulation history**. This accumulates paper cases across snapshot rebuilds. No real orders, no live flags.",
        "",
        f"- History rows: **{s.get('history_rows')}**",
        f"- Ever strict / soft / trial: **{s.get('history_ever_strict_supported_rows')} / {s.get('history_ever_soft_supported_rows')} / {s.get('history_ever_trial_supported_rows')}**",
        f"- Ever closed rows: **{s.get('history_ever_closed_rows')}**",
        f"- Strict closed W/L/PnL: **{strict.get('wins')} / {strict.get('losses')} / {strict.get('pnl_usd')}**",
        f"- Soft closed W/L/PnL: **{soft.get('wins')} / {soft.get('losses')} / {soft.get('pnl_usd')}**",
        f"- Trial closed W/L/PnL: **{trial.get('wins')} / {trial.get('losses')} / {trial.get('pnl_usd')}**",
        "",
        "| First seen | Last seen | ICAO | Strategy | Side | Bucket | Current permission | Historical outcome | PnL |",
        "|---|---|---:|---|---:|---:|---|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {first} | {last} | `{icao}` | {strategy} | {side} | {bucket} | {perm} | {outcome} | {pnl} |".format(
                first=row.get("first_seen_at_utc"),
                last=row.get("last_seen_at_utc"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                perm=row.get("current_paper_permission"),
                outcome=row.get("historical_paper_outcome"),
                pnl=row.get("historical_paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "paper_permission",
    "base_paper_permission",
    "paper_soft_reason",
    "paper_trial_reason",
    "paper_timing_label",
    "preflip_bucket_used_for_link",
    "preflip_bucket_used_source",
    "preflip_bucket_link_status",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
    "diagnostic_blocker_reason_group",
    "operational_policy_reason",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "paper_case_duplicate_count",
    "paper_case_source_boards",
    "paper_case_permissions_seen",
    "paper_case_outcomes_seen",
    "icao",
    "city",
    "local_date",
    "strategy",
    "source_board",
    "side",
    "strategy_bucket",
    "entry_price",
    "entry_price_raw",
    "entry_price_defaulted",
    "entry_price_source",
    "weather_brain_gate",
    "brain_verdict",
    "current_brain_verdict",
    "current_source_trust",
    "decision_snapshot_mismatch",
    "current_decision_repair_cleared",
    "brain_primary_bucket",
    "gap_priority",
    "truth_bucket",
    "truth_audit_verdict",
    "alignment_reason",
    "paper_case_history_key",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "history_seen_count",
    "current_paper_permission",
    "current_paper_outcome",
    "paper_permissions_seen_history",
    "paper_outcomes_seen_history",
    "ever_strict_supported",
    "ever_soft_supported",
    "ever_trial_supported",
    "ever_simulated",
    "ever_closed",
    "historical_paper_outcome",
    "historical_paper_win",
    "historical_paper_pnl_usd",
    "historical_truth_bucket",
    "historical_closed_at_utc",
]


def write_outputs(payload: Mapping[str, Any], history_payload: Mapping[str, Any] | None = None) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))
    if history_payload is not None:
        HISTORY_JSON.write_text(json.dumps(history_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        HISTORY_MD.write_text(render_history_markdown(history_payload), encoding="utf-8")
        with HISTORY_CSV.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
            writer.writeheader()
            for row in history_payload.get("rows") or []:
                if isinstance(row, Mapping):
                    writer.writerow(dict(row))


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
        f"closed={s['paper_closed_rows']} pnl={s['paper_pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
