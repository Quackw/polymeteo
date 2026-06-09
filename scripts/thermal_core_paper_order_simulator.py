#!/usr/bin/env python3
"""Simulate thermal-core orders and journal every current core decision.

Read-only: this script never places orders and never changes live flags.  It
creates a paper order ledger from `thermal_core_live_corridor` so the operator
can rehearse launch behavior and collect training rows before real trading.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
SOURCE_AUDIT_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_paper_order_simulator.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_paper_order_simulator.csv"

PAPER_ORDERS_JSONL = data_file("thermal_core_paper_orders.jsonl")
PAPER_JOURNAL_JSONL = data_file("thermal_core_paper_decision_journal.jsonl")
PAPER_STATE_JSON = data_file("thermal_core_paper_order_simulator_state.json")

DEFAULT_STAKE_USD = 1.0
MIN_SHARES = 5.0
MIN_PAPER_PRICE = 0.01
DEFAULT_JOURNAL_MIN_INTERVAL_MIN = 15.0
ENTRY_SNAPSHOT_INTERVAL_MIN = 15
ENTRY_PRICE_BAND = 0.025
RECURRING_PAPER_SNAPSHOT_LABELS = {
    "pre_peak_stall_upper_NO",
}
GLOBAL_STRATEGY_FAMILY_CUTS = {
    "yes_ladder_hot",
    "printed_bucket_market_lag",
}
CITY_LEVEL_QUARANTINE_ICAOS = {
    "EDDM",
    "HKO",
    "ZUUU",
}
PAIR_LEVEL_STRATEGY_BLACKLIST = {
    ("confirmed_bucket_lag", "HKO"),
    ("confirmed_bucket_lag", "ZUUU"),
    ("pre_peak_stall_upper_NO", "EDDM"),
    ("pre_peak_stall_upper_NO", "NZWN"),
    ("pre_peak_stall_upper_NO", "LTAC"),
}
HYPOTHETICAL_SHADOW_PRICE_CAPS = {
    "pre_peak_stall_upper_NO": 0.75,
    "confirmed_bucket_lag": 0.40,
    "printed_bucket_market_lag": 0.35,
    "fast_warm_breakout": 0.12,
    "yes_ladder_hot": 0.55,
}
HARD_HYPOTHETICAL_BLOCKERS = {
    "thermal_source_conflict",
    "city_passport_degraded_actual_bucket_required",
}
HARD_HYPOTHETICAL_BLOCKER_PREFIXES = (
    "actual_temp_stale_for_live",
    "active_window_too_late",
    "price_below_tick",
)
PAPER_ORDER_RULES = {
    "post_peak_upper_NO": {
        "decisions": {"pass_live_corridor"},
        "permissions": {"live_micro_candidate"},
        "paper_trade_mode": "live_rehearsal",
        "would_place_live_if_enabled": True,
        "promotion_required_before_live": False,
    },
    "pre_peak_stall_upper_NO": {
        "decisions": {"pass_shadow_corridor"},
        "permissions": {"shadow_pre_peak_stall"},
        "paper_trade_mode": "pre_peak_stall_shadow_probe",
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
    },
    "confirmed_bucket_lag": {
        "decisions": {"pass_shadow_corridor"},
        "permissions": {"shadow_repricing_exit_candidate", "shadow_priority"},
        "paper_trade_mode": "confirmed_lag_repricing_shadow_probe",
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
    },
    "printed_bucket_market_lag": {
        "decisions": {"pass_shadow_corridor"},
        "permissions": {"shadow_printed_bucket_market_lag"},
        "paper_trade_mode": "printed_bucket_market_lag_repricing_shadow_probe",
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
    },
    "fast_warm_breakout": {
        "decisions": {"pass_touch_exit_corridor"},
        "permissions": {"shadow_touch_exit"},
        "paper_trade_mode": "fast_warm_touch_exit_shadow_probe",
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
    },
    "yes_ladder_hot": {
        "decisions": {"pass_shadow_corridor"},
        "permissions": {"shadow_yes_ladder_hot"},
        "paper_trade_mode": "yes_ladder_hot_repricing_shadow_probe",
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
    },
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    saved: list[Dict[str, Any]] = []
    rows = [dict(row) for row in rows]
    if not rows:
        return saved
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            saved.append(row)
    return saved


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def minutes_since(value: Any, *, now: datetime) -> Optional[float]:
    parsed = parse_time(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds() / 60.0)


def normalize_side(value: Any) -> str:
    text = str(value or "").strip().upper()
    return text if text in {"YES", "NO"} else ""


def side_price(row: Mapping[str, Any]) -> Optional[float]:
    side = normalize_side(row.get("side"))
    if side == "YES":
        return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_price"), safe_float(row.get("price")))))
    if side == "NO":
        return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("fresh_no_price"), safe_float(row.get("no_price"), safe_float(row.get("price")))))
    return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("price")))


def signal_key(row: Mapping[str, Any]) -> str:
    parts = [
        str(row.get("local_date") or ""),
        str(row.get("icao") or "").upper(),
        str(row.get("thermal_core_label") or ""),
        normalize_side(row.get("side")),
        str(row.get("bucket_c") or ""),
        str(row.get("yes_token_id") or row.get("no_token_id") or row.get("condition_id") or ""),
    ]
    return "|".join(parts)


def entry_slot_utc(generated_at_utc: str, *, interval_min: int = ENTRY_SNAPSHOT_INTERVAL_MIN) -> Optional[str]:
    parsed = parse_time(generated_at_utc)
    if parsed is None or interval_min <= 0:
        return None
    minute = (parsed.minute // interval_min) * interval_min
    return parsed.replace(minute=minute, second=0, microsecond=0).isoformat()


def price_band(price: Optional[float], *, step: float = ENTRY_PRICE_BAND) -> Optional[float]:
    if price is None or step <= 0:
        return None
    return round(math.floor(price / step + 0.5) * step, 4)


def simulated_order_key(row: Mapping[str, Any], *, generated_at_utc: str, price: Optional[float]) -> tuple[str, Dict[str, Any]]:
    base_key = signal_key(row)
    label = str(row.get("thermal_core_label") or "")
    metadata: Dict[str, Any] = {
        "base_simulated_order_key": base_key,
        "entry_snapshot_slot_utc": None,
        "entry_price_band": None,
    }
    if label not in RECURRING_PAPER_SNAPSHOT_LABELS:
        return base_key, metadata
    slot = entry_slot_utc(generated_at_utc)
    band = price_band(price)
    if slot is None or band is None:
        return base_key, metadata
    metadata["entry_snapshot_slot_utc"] = slot
    metadata["entry_price_band"] = band
    return "|".join([base_key, f"slot={slot}", f"price_band={band:.2f}"]), metadata


def cut_policy_block_reason(row: Mapping[str, Any]) -> Optional[str]:
    label = str(row.get("thermal_core_label") or "")
    icao = str(row.get("icao") or "").strip().upper()
    if not label or not icao:
        return None
    if label in GLOBAL_STRATEGY_FAMILY_CUTS:
        return f"global_strategy_family_cut:{label}"
    if icao in CITY_LEVEL_QUARANTINE_ICAOS:
        return f"city_quarantine:{icao}"
    if (label, icao) in PAIR_LEVEL_STRATEGY_BLACKLIST:
        return f"pair_blacklist:{label}:{icao}"
    return None


def exact_rule_match(row: Mapping[str, Any], rule: Mapping[str, Any]) -> bool:
    decision = str(row.get("thermal_core_corridor_decision") or "")
    permission = str(row.get("thermal_core_corridor_permission") or "")
    return decision in {str(item) for item in rule.get("decisions", set())} and permission in {
        str(item) for item in rule.get("permissions", set())
    }


def shadow_hypothetical_allowed(row: Mapping[str, Any], *, label: str, price: Optional[float]) -> bool:
    cap = HYPOTHETICAL_SHADOW_PRICE_CAPS.get(label)
    if cap is None or price is None or not (MIN_PAPER_PRICE <= price <= cap):
        return False
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    if any(item in HARD_HYPOTHETICAL_BLOCKERS for item in blockers):
        return False
    if any(item.startswith(HARD_HYPOTHETICAL_BLOCKER_PREFIXES) for item in blockers):
        return False
    return True


def journal_key(row: Mapping[str, Any]) -> str:
    price = side_price(row)
    rounded_price = "" if price is None else f"{price:.3f}"
    parts = [
        signal_key(row),
        str(row.get("thermal_core_corridor_decision") or ""),
        str(row.get("thermal_core_corridor_permission") or ""),
        rounded_price,
        str(row.get("opportunity_timing") or ""),
    ]
    return "|".join(parts)


def load_state(path: Path = PAPER_STATE_JSON) -> Dict[str, Any]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {"simulated_order_keys": [], "journal_state": {}}
    return {
        "simulated_order_keys": list(payload.get("simulated_order_keys") or []),
        "journal_state": dict(payload.get("journal_state") or {}),
    }


def save_state(state: Mapping[str, Any], path: Path = PAPER_STATE_JSON) -> None:
    payload = {
        "updated_at_utc": now_utc(),
        "simulated_order_keys": sorted({str(item) for item in state.get("simulated_order_keys") or []}),
        "journal_state": dict(state.get("journal_state") or {}),
    }
    write_json(path, payload)


def source_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def source_audit_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def simulated_order_from_row(
    row: Mapping[str, Any],
    *,
    generated_at_utc: str,
    stake_usd: float = DEFAULT_STAKE_USD,
) -> Optional[Dict[str, Any]]:
    label = str(row.get("thermal_core_label") or "")
    if cut_policy_block_reason(row):
        return None
    rule = PAPER_ORDER_RULES.get(label)
    if not rule:
        return None
    side = normalize_side(row.get("side"))
    price = side_price(row)
    if side not in {"YES", "NO"} or price is None or not (0.0 < price < 1.0):
        return None
    exact_match = exact_rule_match(row, rule)
    if not exact_match and not shadow_hypothetical_allowed(row, label=label, price=price):
        return None
    min_order_stake = round(price * MIN_SHARES, 4)
    simulated_stake = round(max(float(stake_usd), min_order_stake), 4)
    shares = round(simulated_stake / price, 4) if price else None
    key, key_metadata = simulated_order_key(row, generated_at_utc=generated_at_utc, price=price)
    paper_trade_mode = str(rule["paper_trade_mode"])
    if not exact_match:
        paper_trade_mode = paper_trade_mode.replace("_shadow_probe", "_hypothetical_shadow_probe")
    return {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "simulated_order_key": key,
        **key_metadata,
        "mode": "thermal_core_paper_order",
        "real_polymarket_order_sent": False,
        "paper_execution": True,
        "execution_logged_only": True,
        "paper_trade_mode": paper_trade_mode,
        "would_place_live_if_enabled": bool(rule["would_place_live_if_enabled"]) if exact_match else False,
        "promotion_required_before_live": bool(rule["promotion_required_before_live"]),
        "hypothetical_shadow_entry": not exact_match,
        "order_type": "limit",
        "stake_usd": simulated_stake,
        "base_stake_usd": round(float(stake_usd), 4),
        "min_shares": MIN_SHARES,
        "min_order_stake_usd": min_order_stake,
        "simulated_shares": shares,
        "price": round(price, 6),
        "side": side,
        "bucket_c": safe_float(row.get("bucket_c")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "thermal_core_label": row.get("thermal_core_label"),
        "thermal_core_corridor_permission": row.get("thermal_core_corridor_permission"),
        "thermal_core_corridor_score": row.get("thermal_core_corridor_score"),
        "thermal_core_corridor_reason": row.get("thermal_core_corridor_reason"),
        "opportunity_timing": row.get("opportunity_timing"),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "model_spread_c": row.get("model_spread_c"),
        "thermal_core_actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
        "thermal_core_warm_rate_60m_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "thermal_core_peak_local": row.get("thermal_core_peak_local"),
        "thermal_core_post_peak_stall_h": row.get("thermal_core_post_peak_stall_h"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "polymarket_url": row.get("polymarket_url"),
        "source": "thermal_core_paper_order_simulator",
        "source_signal": "thermal_core_live_corridor",
    }


def journal_row_from_corridor(row: Mapping[str, Any], *, generated_at_utc: str) -> Dict[str, Any]:
    price = side_price(row)
    decision = str(row.get("thermal_core_corridor_decision") or "unknown")
    permission = str(row.get("thermal_core_corridor_permission") or "unknown")
    label = str(row.get("thermal_core_label") or "")
    rule = PAPER_ORDER_RULES.get(label) or {}
    policy_block_reason = cut_policy_block_reason(row)
    would_place_live = (
        decision in {str(item) for item in rule.get("decisions", set())}
        and permission in {str(item) for item in rule.get("permissions", set())}
        and bool(rule.get("would_place_live_if_enabled"))
    )
    if policy_block_reason:
        would_place_live = False
    return {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "journal_key": journal_key(row),
        "signal_key": signal_key(row),
        "mode": "thermal_core_decision_journal",
        "real_polymarket_order_sent": False,
        "would_place_live_if_enabled": would_place_live,
        "paper_trade_mode": rule.get("paper_trade_mode"),
        "promotion_required_before_live": bool(rule.get("promotion_required_before_live", False)),
        "simulation_cut_policy_blocked": bool(policy_block_reason),
        "simulation_cut_policy_reason": policy_block_reason,
        "decision": decision,
        "permission": permission,
        "side": normalize_side(row.get("side")),
        "price": None if price is None else round(price, 6),
        "bucket_c": safe_float(row.get("bucket_c")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "thermal_core_label": row.get("thermal_core_label"),
        "thermal_core_corridor_score": row.get("thermal_core_corridor_score"),
        "thermal_core_corridor_reason": row.get("thermal_core_corridor_reason"),
        "thermal_core_corridor_blockers": row.get("thermal_core_corridor_blockers") or [],
        "opportunity_timing": row.get("opportunity_timing"),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "model_spread_c": row.get("model_spread_c"),
        "model_spread_gate_status": row.get("model_spread_gate_status"),
        "thermal_core_actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
        "thermal_core_warm_rate_60m_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "thermal_core_peak_local": row.get("thermal_core_peak_local"),
        "thermal_core_post_peak_stall_h": row.get("thermal_core_post_peak_stall_h"),
        "quote_status": row.get("quote_status"),
        "polymarket_url": row.get("polymarket_url"),
        "source": "thermal_core_paper_order_simulator",
    }


def journal_row_from_source_audit(row: Mapping[str, Any], *, generated_at_utc: str) -> Dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("canonical_date") or row.get("local_date") or "")
    reason_parts = [
        str(row.get("status") or "unknown"),
        str(row.get("thermal_opportunity") or row.get("preview_action_candidate") or "no_core_candidate"),
    ]
    issues = str(row.get("issues") or "").strip()
    if issues:
        reason_parts.append(issues)
    key = "|".join([local_date, icao, "NO_CORE_CANDIDATE", "|".join(reason_parts)])
    return {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "journal_key": key,
        "signal_key": "|".join([local_date, icao, "NO_CORE_CANDIDATE"]),
        "mode": "thermal_core_decision_journal",
        "real_polymarket_order_sent": False,
        "would_place_live_if_enabled": False,
        "decision": "no_core_candidate",
        "permission": "no_trade",
        "side": "",
        "price": None,
        "bucket_c": safe_float(row.get("actual_bucket")),
        "market_unit": row.get("unit"),
        "icao": icao,
        "city": row.get("city") or icao,
        "local_date": local_date,
        "thermal_core_label": "no_core_candidate",
        "thermal_core_corridor_score": None,
        "thermal_core_corridor_reason": "; ".join(reason_parts),
        "thermal_core_corridor_blockers": issues.split("|") if issues else [],
        "opportunity_timing": "no_core_candidate",
        "actual_market_bucket": safe_float(row.get("actual_bucket")),
        "current_market_bucket": safe_float(row.get("market_bucket")),
        "model_spread_c": None,
        "model_spread_gate_status": None,
        "thermal_core_actual_temp_age_min": safe_float(row.get("fastest_obs_age_min")),
        "thermal_core_warm_rate_60m_c_h": safe_float(row.get("warm60_c_h")),
        "thermal_core_peak_local": row.get("day_max_time_local"),
        "thermal_core_post_peak_stall_h": safe_float(row.get("stall_h")),
        "quote_status": row.get("topology_status"),
        "polymarket_url": None,
        "source": "thermal_core_paper_order_simulator",
    }


def should_append_journal(
    row: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    generated_at: datetime,
    min_interval_min: float,
) -> bool:
    journal_state = state.get("journal_state") if isinstance(state.get("journal_state"), Mapping) else {}
    key = str(row.get("journal_key") or journal_key(row))
    previous = journal_state.get(key) if isinstance(journal_state, Mapping) else None
    if not previous:
        return True
    age = minutes_since(previous, now=generated_at)
    return age is None or age >= min_interval_min


def update_journal_state(rows: Sequence[Mapping[str, Any]], state: Dict[str, Any], *, generated_at_utc: str) -> None:
    journal_state = dict(state.get("journal_state") or {})
    for row in rows:
        journal_state[str(row.get("journal_key") or "")] = generated_at_utc
    state["journal_state"] = journal_state


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    generated_at_utc: Optional[str] = None,
    state: Optional[Dict[str, Any]] = None,
    stake_usd: float = DEFAULT_STAKE_USD,
    journal_min_interval_min: float = DEFAULT_JOURNAL_MIN_INTERVAL_MIN,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_time(generated) or datetime.now(timezone.utc)
    source = read_json(input_json, {})
    rows = source_rows(source if isinstance(source, Mapping) else {})
    source_audit = read_json(source_audit_json, {})
    audit_rows = source_audit_rows(source_audit if isinstance(source_audit, Mapping) else {})
    resolved_state = state if state is not None else load_state()
    seen_orders = {str(item) for item in resolved_state.get("simulated_order_keys") or []}

    all_journal_rows = [journal_row_from_corridor(row, generated_at_utc=generated) for row in rows]
    corridor_icaos = {str(row.get("icao") or "").upper() for row in rows if row.get("icao")}
    missing_city_rows = [
        journal_row_from_source_audit(row, generated_at_utc=generated)
        for row in audit_rows
        if str(row.get("icao") or "").upper() and str(row.get("icao") or "").upper() not in corridor_icaos
    ]
    all_journal_rows.extend(missing_city_rows)
    journal_rows = [
        row
        for row in all_journal_rows
        if should_append_journal(
            row,
            resolved_state,
            generated_at=generated_dt,
            min_interval_min=journal_min_interval_min,
        )
    ]

    simulated_orders: list[Dict[str, Any]] = []
    duplicate_orders: list[Dict[str, Any]] = []
    cut_policy_blocked = Counter()
    for row in rows:
        block_reason = cut_policy_block_reason(row)
        if block_reason:
            cut_policy_blocked[block_reason] += 1
        order = simulated_order_from_row(row, generated_at_utc=generated, stake_usd=stake_usd)
        if not order:
            continue
        key = str(order.get("simulated_order_key") or "")
        if key in seen_orders:
            duplicate_orders.append(order)
            continue
        simulated_orders.append(order)
        seen_orders.add(key)

    decisions = Counter(str(row.get("decision") or "unknown") for row in all_journal_rows)
    labels = Counter(str(row.get("thermal_core_label") or "unknown") for row in all_journal_rows)
    simulated_labels = Counter(str(row.get("thermal_core_label") or "unknown") for row in simulated_orders)
    simulated_modes = Counter(str(row.get("paper_trade_mode") or "unknown") for row in simulated_orders)
    covered_icaos = {str(row.get("icao") or "").upper() for row in all_journal_rows if row.get("icao")}
    runtime_icaos = {str(row.get("icao") or "").upper() for row in audit_rows if row.get("icao")}
    cities_with_live = sorted({str(row.get("icao") or "") for row in simulated_orders if row.get("icao")})
    summary = {
        "source_rows": len(rows),
        "source_audit_rows": len(audit_rows),
        "coverage_rows_added": len(missing_city_rows),
        "runtime_city_count": len(runtime_icaos),
        "covered_city_count": len(covered_icaos),
        "missing_city_count": max(0, len(runtime_icaos - covered_icaos)),
        "missing_icaos": sorted(runtime_icaos - covered_icaos),
        "journal_rows_all": len(all_journal_rows),
        "journal_rows_appended": len(journal_rows),
        "simulated_orders_new": len(simulated_orders),
        "simulated_orders_duplicate": len(duplicate_orders),
        "cut_policy_blocked_rows": int(sum(cut_policy_blocked.values())),
        "cut_policy_blocked_by_reason": dict(cut_policy_blocked),
        "would_place_live_if_enabled": sum(1 for row in all_journal_rows if row.get("would_place_live_if_enabled")),
        "promotion_required_before_live": sum(1 for row in simulated_orders if row.get("promotion_required_before_live")),
        "cities_with_new_simulated_orders": len(cities_with_live),
        "by_decision": dict(decisions),
        "by_label": dict(labels),
        "simulated_orders_by_label": dict(simulated_labels),
        "simulated_orders_by_mode": dict(simulated_modes),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_paper_order_simulator",
        "read_only": True,
        "source_paths": {
        "thermal_core_live_corridor": str(input_json),
        "source_response_integrity_audit": str(source_audit_json),
            "paper_orders_jsonl": str(PAPER_ORDERS_JSONL),
            "paper_decision_journal_jsonl": str(PAPER_JOURNAL_JSONL),
            "state_json": str(PAPER_STATE_JSON),
        },
        "policy": {
            "stake_usd": stake_usd,
            "min_shares": MIN_SHARES,
            "journal_min_interval_min": journal_min_interval_min,
            "global_strategy_family_cuts": sorted(GLOBAL_STRATEGY_FAMILY_CUTS),
            "city_level_quarantine_icaos": sorted(CITY_LEVEL_QUARANTINE_ICAOS),
            "pair_level_strategy_blacklist": [
                {"strategy": strategy, "icao": icao}
                for strategy, icao in sorted(PAIR_LEVEL_STRATEGY_BLACKLIST)
            ],
        },
        "summary": summary,
        "simulated_orders": simulated_orders,
        "duplicate_orders": duplicate_orders[:50],
        "journal_rows": journal_rows[:200],
        "all_current_rows": all_journal_rows,
        "_state_update": {
            "simulated_order_keys": sorted(seen_orders),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Paper Order Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper simulation**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Source rows: **{summary.get('source_rows')}**",
        f"- Would place live if enabled: **{summary.get('would_place_live_if_enabled')}**",
        f"- New simulated orders: **{summary.get('simulated_orders_new')}**",
        f"- Shadow probes needing promotion proof: **{summary.get('promotion_required_before_live')}**",
        f"- Duplicate simulated orders skipped: **{summary.get('simulated_orders_duplicate')}**",
        f"- Journal rows appended this run: **{summary.get('journal_rows_appended')}**",
        f"- Simulated order classes: `{summary.get('simulated_orders_by_label')}`",
        f"- Decisions: `{summary.get('by_decision')}`",
        f"- Classes: `{summary.get('by_label')}`",
        "",
        "## Simulated Orders",
        "",
        "| Side | City | Bucket | Price | Stake | Shares | Class | Reason |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    orders = payload.get("simulated_orders") if isinstance(payload.get("simulated_orders"), list) else []
    if not orders:
        lines.append("| - | - | - | - | - | - | - | No new simulated orders |")
    for row in orders:
        lines.append(
            f"| {row.get('side')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('price')} | {row.get('stake_usd')} | {row.get('simulated_shares')} | "
            f"{row.get('thermal_core_label')} | {row.get('thermal_core_corridor_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Current Core Rows",
            "",
            "| Decision | Side | City | Bucket | Price | Class | Reason |",
            "|---|---|---|---:|---:|---|---|",
        ]
    )
    current_rows = payload.get("all_current_rows") if isinstance(payload.get("all_current_rows"), list) else []
    for row in current_rows:
        reason = str(row.get("thermal_core_corridor_reason") or "")
        if len(reason) > 180:
            reason = reason[:177] + "..."
        lines.append(
            f"| {row.get('decision')} | {row.get('side')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('price')} | "
            f"{row.get('thermal_core_label')} | {reason} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Dict[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    orders_jsonl: Path = PAPER_ORDERS_JSONL,
    journal_jsonl: Path = PAPER_JOURNAL_JSONL,
    state_json: Path = PAPER_STATE_JSON,
    append: bool = True,
) -> Dict[str, Any]:
    state_update = dict(payload.pop("_state_update", {}) or {})
    simulated_orders = list(payload.get("simulated_orders") or [])
    journal_rows = list(payload.get("journal_rows") or [])
    if append:
        append_jsonl(orders_jsonl, simulated_orders)
        append_jsonl(journal_jsonl, journal_rows)
        state = load_state(state_json)
        existing_order_keys = {str(item) for item in state.get("simulated_order_keys") or []}
        existing_order_keys.update(str(item) for item in state_update.get("simulated_order_keys") or [])
        state["simulated_order_keys"] = sorted(existing_order_keys)
        update_journal_state(journal_rows, state, generated_at_utc=str(payload.get("generated_at_utc") or now_utc()))
        save_state(state, state_json)

    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    csv_fields = [
        "timestamp_utc",
        "decision",
        "permission",
        "side",
        "price",
        "bucket_c",
        "market_unit",
        "icao",
        "city",
        "local_date",
        "thermal_core_label",
        "thermal_core_corridor_score",
        "opportunity_timing",
        "thermal_core_corridor_reason",
        "actual_market_bucket",
        "current_market_bucket",
        "model_spread_c",
        "thermal_core_actual_temp_age_min",
    ]
    write_csv(output_csv, payload.get("all_current_rows") or [], csv_fields)
    return payload


def run_thermal_core_paper_order_simulator(
    *,
    input_json: Path = INPUT_JSON,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    append: bool = True,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, source_audit_json=source_audit_json)
    return persist_payload(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        append=append,
    )


def main() -> int:
    payload = run_thermal_core_paper_order_simulator()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_paper_order_simulator "
        f"rows={summary.get('source_rows')} "
        f"new_orders={summary.get('simulated_orders_new')} "
        f"journal_appended={summary.get('journal_rows_appended')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
