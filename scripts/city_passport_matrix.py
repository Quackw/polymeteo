#!/usr/bin/env python3
"""Build one per-city passport matrix for thermal-core decisioning.

Read-only. This report joins city source health, Polymarket coverage, thermal
phase/profile, strategy router state, and the next operator action into one
stable table for model orientation.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.thermal_core_city_profile_audit import city_profile  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STABILIZATION_JSON = ANALYSIS_DIR / "stabilization_day_audit.json"
SOURCE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_BACKFILL_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_sensitivity_audit.json"
THERMAL_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
ROUTER_JSON = ANALYSIS_DIR / "thermal_core_strategy_router.json"
ASSIGNMENT_JSON = ANALYSIS_DIR / "city_strategy_assignment_worklist.json"
D_GROUP_JSON = ANALYSIS_DIR / "d_group_repair_worklist.json"
PROFILE_JSON = ANALYSIS_DIR / "thermal_core_city_profile_audit.json"
UNBLOCK_JSON = ANALYSIS_DIR / "degraded_city_live_unblock_audit.json"
LIVE_GAP_JSON = ANALYSIS_DIR / "thermal_core_live_gap_audit.json"
HUB_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
OUTPUT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
OUTPUT_MD = ANALYSIS_DIR / "city_passport_matrix.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_passport_matrix.csv"


GRADE_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 9}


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


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping):
        return payload["summary"]
    return {}


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


def add_if_present(target: Dict[str, Any], key: str, value: Any) -> None:
    if value not in (None, "", [], {}):
        target[key] = value


def merge_stabilization(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "stabilization_status", row.get("status"))
        add_if_present(item, "stabilization_reasons", row.get("reasons"))
        add_if_present(item, "candidate_labels", row.get("candidate_labels"))
        add_if_present(item, "actual_bucket", row.get("actual_bucket"))
        add_if_present(item, "actual_bucket_scanned", row.get("actual_bucket_scanned"))
        add_if_present(item, "paper_coverage", row.get("paper_coverage"))
        add_if_present(item, "quote_rows", row.get("quote_rows"))
        add_if_present(item, "token_quote_rows", row.get("token_quote_rows"))
        add_if_present(item, "market_units", row.get("market_units"))


def merge_source(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "source_status", row.get("status"))
        add_if_present(item, "source_grade", row.get("source_grade"))
        add_if_present(item, "source_issues", row.get("issues"))
        add_if_present(item, "source_flags", row.get("source_flags"))
        add_if_present(item, "fastest_obs_age_min", row.get("fastest_obs_age_min"))
        add_if_present(item, "fastest_obs_source", row.get("fastest_obs_source"))
        add_if_present(item, "actual_bucket", row.get("actual_bucket"))
        add_if_present(item, "actual_bucket_scanned", row.get("actual_bucket_scanned"))
        add_if_present(item, "day_state", row.get("day_state"))
        add_if_present(item, "temperature_phase", row.get("temperature_phase"))
        add_if_present(item, "day_max_c", row.get("day_max_c"))
        add_if_present(item, "day_max_time_local", row.get("day_max_time_local"))
        add_if_present(item, "warm60_c_h", row.get("warm60_c_h"))
        add_if_present(item, "stall_h", row.get("stall_h"))
        add_if_present(item, "trading_bias", row.get("trading_bias"))
        add_if_present(item, "open_child_market_count", row.get("open_child_market_count"))
        add_if_present(item, "topology_status", row.get("topology_status"))


def merge_source_backfill(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        for key, value in {
            "source_status": row.get("source_status"),
            "source_grade": row.get("source_grade"),
            "fastest_obs_source": row.get("fastest_obs_source") or row.get("primary_fact_source"),
            "source_policy": row.get("source_policy"),
            "settlement_source_family": row.get("settlement_source_family"),
            "settlement_station": row.get("settlement_station"),
            "source_contract_action": row.get("next_action"),
        }.items():
            if item.get(key) in (None, "", "unknown", "UNKNOWN", [], {}):
                add_if_present(item, key, value)
        if str(item.get("source_status") or "").lower() in {"critical", "unknown"} and row.get("source_status"):
            item["source_status"] = row.get("source_status")
        item["source_passport_backfill_status"] = row.get("source_status")
        item["source_passport_backfill_grade"] = row.get("source_grade")


def merge_source_conflict(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.get(icao)
        if item is None:
            continue
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "source_conflict_classification", row.get("classification"))
        add_if_present(item, "source_conflict_unblock_lane", row.get("unblock_lane"))
        add_if_present(item, "source_conflict_next_action", row.get("next_action"))


def active_market_icaos(payload: Mapping[str, Any]) -> set[str]:
    return {
        norm_icao(row)
        for row in rows(payload)
        if norm_icao(row) and row.get("polymarket_city") is not False
    }


def merge_thermal(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "local_date", row.get("local_date"))
        add_if_present(item, "thermal_movement", row.get("movement_status") or row.get("thermal_movement"))
        add_if_present(item, "thermal_class", row.get("thermal_class"))
        add_if_present(item, "thermal_opportunity", row.get("opportunity_class") or row.get("thermal_opportunity"))
        add_if_present(item, "current_c", row.get("current_c"))
        add_if_present(item, "expected_remaining_gain_c", row.get("expected_remaining_gain_c"))
        add_if_present(item, "peak_local", row.get("peak_local"))
        add_if_present(item, "warm30_c_h", row.get("warm30_c_h"))
        add_if_present(item, "warm120_c_h", row.get("warm120_c_h"))
        add_if_present(item, "source_consistency_score", row.get("source_consistency_score"))
        add_if_present(item, "source_freshness_score", row.get("source_freshness_score"))


def merge_router(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "router_permission", row.get("permission"))
        add_if_present(item, "router_phase", row.get("phase"))
        add_if_present(item, "router_strategy", row.get("selected_strategy"))
        add_if_present(item, "router_side", row.get("selected_side"))
        add_if_present(item, "router_bucket_c", row.get("selected_bucket_c"))
        add_if_present(item, "router_price", row.get("selected_price"))
        add_if_present(item, "router_reason", row.get("reason"))
        add_if_present(item, "corridor_decision", row.get("corridor_decision"))
        add_if_present(item, "corridor_blockers", row.get("corridor_blockers"))


def merge_assignment(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        if str(item.get("router_strategy") or "").strip().lower() in {"", "none", "unknown"}:
            add_if_present(item, "router_strategy", row.get("suggested_strategy"))
            item["router_permission"] = "watch_strategy"
            item["router_phase"] = row.get("thermal_phase") or item.get("router_phase")
            item["router_reason"] = (
                "watch fallback from city_strategy_assignment_worklist: "
                f"{row.get('assignment_confidence')} confidence; {row.get('promotion_bucket')}"
            )
            item["strategy_assignment_confidence"] = row.get("assignment_confidence")
            item["strategy_assignment_score"] = row.get("assignment_score")
            item["strategy_assignment_next_action"] = row.get("next_action")


def merge_d_group_repair(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "d_group_repair_lane", row.get("repair_lane"))
        add_if_present(item, "d_group_target_level", row.get("target_level"))
        add_if_present(item, "d_group_repair_priority", row.get("priority"))
        add_if_present(item, "d_group_repair_next_action", row.get("next_action"))
        add_if_present(item, "d_group_hard_source_live_blocked", row.get("hard_source_live_blocked"))


def merge_profile(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "profile", row.get("profile"))
        add_if_present(item, "thermal_phase", row.get("phase"))
        add_if_present(item, "plateau_proof", row.get("plateau_proof"))
        add_if_present(item, "weather_posture", row.get("weather_posture"))
        add_if_present(item, "weather_modifiers", row.get("weather_modifiers"))
        add_if_present(item, "profile_action", row.get("action"))


def merge_unblock(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "promotion_lane", row.get("promotion_lane") or row.get("lane"))
        add_if_present(item, "next_action", row.get("next_action") or row.get("operator_action"))
        add_if_present(item, "source_blockers", row.get("source_blockers"))
        add_if_present(item, "market_blockers", row.get("market_blockers"))
        add_if_present(item, "mechanics_blockers", row.get("mechanics_blockers"))
        add_if_present(item, "strategy_blockers", row.get("strategy_blockers"))


def merge_hub(target: Dict[str, Dict[str, Any]], payload: Mapping[str, Any]) -> None:
    counts: Counter[str] = Counter()
    accepting: Counter[str] = Counter()
    min_ticks: dict[str, float] = {}
    max_liquidity: dict[str, float] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        item = target.setdefault(icao, {"icao": icao})
        add_if_present(item, "city", row.get("city"))
        add_if_present(item, "market_unit", row.get("market_unit"))
        counts[icao] += 1
        if row.get("accepting_orders"):
            accepting[icao] += 1
        tick = safe_float(row.get("min_tick"))
        if tick is not None:
            min_ticks[icao] = min(tick, min_ticks.get(icao, tick))
        liquidity = safe_float(row.get("liquidity"))
        if liquidity is not None:
            max_liquidity[icao] = max(liquidity, max_liquidity.get(icao, liquidity))
    for icao, count in counts.items():
        item = target.setdefault(icao, {"icao": icao})
        item["hub_quote_rows"] = count
        item["hub_accepting_rows"] = accepting.get(icao, 0)
        add_if_present(item, "hub_min_tick", min_ticks.get(icao))
        add_if_present(item, "hub_max_liquidity", max_liquidity.get(icao))


def rating_for(row: Mapping[str, Any]) -> str:
    status = str(row.get("stabilization_status") or "").lower()
    source_status = str(row.get("source_status") or "").lower()
    issues = "|".join(str(row.get(key) or "") for key in ("source_issues", "stabilization_reasons"))
    permission = str(row.get("router_permission") or "")
    lane = str(row.get("promotion_lane") or "")
    d_target = str(row.get("d_group_target_level") or "")
    d_hard_blocked = row.get("d_group_hard_source_live_blocked") is True
    conflict_classification = str(row.get("source_conflict_classification") or "")
    conflict_unblock_lane = str(row.get("source_conflict_unblock_lane") or "")
    source_grade = str(
        row.get("source_passport_backfill_grade")
        if d_target.startswith("C/watch") and row.get("source_passport_backfill_grade")
        else row.get("source_grade") or ""
    ).upper()
    backfill_grade = str(row.get("source_passport_backfill_grade") or "").upper()
    backfill_status = str(row.get("source_passport_backfill_status") or "").lower()
    if permission == "live_candidate":
        return "A"
    if permission in {"manual_review", "shadow"}:
        return "B"
    if (
        d_target.startswith("C/watch")
        and not d_hard_blocked
        and source_grade in {"A", "B"}
        and (row.get("hub_quote_rows") or row.get("quote_rows"))
    ):
        return "C"
    if (
        conflict_unblock_lane == "watch"
        and backfill_status == "contract_ok"
        and backfill_grade in {"A", "B"}
        and (row.get("hub_quote_rows") or row.get("quote_rows"))
    ):
        return "C"
    if (
        conflict_classification.startswith("advisory_")
        and backfill_status == "contract_ok"
        and backfill_grade in {"A", "B"}
        and row.get("actual_bucket_scanned") is True
        and (row.get("hub_quote_rows") or row.get("quote_rows"))
    ):
        return "C"
    if status == "blocked" or source_status == "critical" or "actual_bucket_not_scanned" in issues:
        return "D"
    if status == "degraded" or source_grade in {"D", "F"} or "source_conflict" in issues:
        return "D"
    if lane in {"source_degraded", "mechanics_blocked"}:
        return "D"
    if status == "shadow" and (row.get("hub_quote_rows") or row.get("quote_rows")):
        return "C"
    if source_grade in {"A", "B", "C"} and (row.get("hub_quote_rows") or row.get("quote_rows")):
        return "C"
    return "U"


def readiness_for(row: Mapping[str, Any]) -> str:
    rating = str(row.get("rating") or "U")
    if rating == "A":
        return "live_candidate"
    if rating == "B":
        return "shadow_candidate"
    if rating == "C":
        return "watch_shadow"
    if rating == "D":
        return "degraded_or_blocked"
    return "needs_data"


def fill_defaults(row: Dict[str, Any]) -> Dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    row.setdefault("city", icao)
    row.setdefault("profile", city_profile(icao))
    row.setdefault("thermal_phase", row.get("router_phase") or row.get("temperature_phase") or "unknown")
    row.setdefault("plateau_proof", "missing")
    row.setdefault("weather_posture", "missing")
    row.setdefault("router_permission", "none")
    row.setdefault("router_strategy", "none")
    row.setdefault("promotion_lane", "none")
    row.setdefault("next_action", "fill missing passport data")
    row["rating"] = rating_for(row)
    row["readiness"] = readiness_for(row)
    return row


def build_rows(payloads: Mapping[str, Mapping[str, Any]]) -> list[Dict[str, Any]]:
    target: Dict[str, Dict[str, Any]] = {}
    merge_hub(target, payloads.get("hub", {}))
    merge_stabilization(target, payloads.get("stabilization", {}))
    merge_source(target, payloads.get("source", {}))
    merge_source_backfill(target, payloads.get("source_backfill", {}))
    merge_source_conflict(target, payloads.get("source_conflict", {}))
    merge_thermal(target, payloads.get("thermal", {}))
    merge_router(target, payloads.get("router", {}))
    merge_assignment(target, payloads.get("assignment", {}))
    merge_d_group_repair(target, payloads.get("d_group", {}))
    merge_profile(target, payloads.get("profile", {}))
    merge_unblock(target, payloads.get("unblock", {}))
    active_icaos = active_market_icaos(payloads.get("source_backfill", {}))
    values = target.values()
    if active_icaos:
        values = [row for row in values if norm_icao(row) in active_icaos]
    return sorted((fill_defaults(row) for row in values), key=lambda row: (GRADE_ORDER.get(row["rating"], 9), row["icao"]))


def summarize(passport_rows: Sequence[Mapping[str, Any]], payloads: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    hub_summary = summary(payloads.get("hub", {}))
    active_icaos = active_market_icaos(payloads.get("source_backfill", {}))
    return {
        "cities": len(passport_rows),
        "active_market_cities": len(active_icaos) if active_icaos else None,
        "by_rating": dict(Counter(str(row.get("rating")) for row in passport_rows)),
        "by_readiness": dict(Counter(str(row.get("readiness")) for row in passport_rows)),
        "by_profile": dict(Counter(str(row.get("profile")) for row in passport_rows)),
        "by_thermal_phase": dict(Counter(str(row.get("thermal_phase")) for row in passport_rows)),
        "by_router_strategy": dict(Counter(str(row.get("router_strategy")) for row in passport_rows)),
        "polymarket_status": hub_summary.get("status"),
        "hub_quote_rows": hub_summary.get("quote_rows"),
        "open_child_markets": hub_summary.get("open_child_markets"),
    }


def build_payload(
    *,
    stabilization_json: Path = STABILIZATION_JSON,
    source_json: Path = SOURCE_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    thermal_json: Path = THERMAL_JSON,
    router_json: Path = ROUTER_JSON,
    assignment_json: Path = ASSIGNMENT_JSON,
    d_group_json: Path = D_GROUP_JSON,
    profile_json: Path = PROFILE_JSON,
    unblock_json: Path = UNBLOCK_JSON,
    live_gap_json: Path = LIVE_GAP_JSON,
    hub_json: Path = HUB_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    payloads = {
        "stabilization": read_json(stabilization_json, {}),
        "source": read_json(source_json, {}),
        "source_backfill": read_json(source_backfill_json, {}),
        "source_conflict": read_json(source_conflict_json, {}),
        "thermal": read_json(thermal_json, {}),
        "router": read_json(router_json, {}),
        "assignment": read_json(assignment_json, {}),
        "d_group": read_json(d_group_json, {}),
        "profile": read_json(profile_json, {}),
        "unblock": read_json(unblock_json, {}),
        "live_gap": read_json(live_gap_json, {}),
        "hub": read_json(hub_json, {}),
    }
    passport_rows = build_rows(payloads)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_passport_matrix",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "stabilization_day_audit": str(stabilization_json),
            "source_response_integrity_audit": str(source_json),
            "source_passport_backfill": str(source_backfill_json),
            "source_conflict_sensitivity_audit": str(source_conflict_json),
            "source_thermal_movement_audit": str(thermal_json),
            "thermal_core_strategy_router": str(router_json),
            "city_strategy_assignment_worklist": str(assignment_json),
            "d_group_repair_worklist": str(d_group_json),
            "thermal_core_city_profile_audit": str(profile_json),
            "degraded_city_live_unblock_audit": str(unblock_json),
            "thermal_core_live_gap_audit": str(live_gap_json),
            "polymarket_connection_hub": str(hub_json),
        },
        "summary": summarize(passport_rows, payloads),
        "rows": passport_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_value = summary(payload)
    lines = [
        "# City Passport Matrix",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only city passport matrix. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary_value.get('cities')}**",
        f"- Ratings: `{summary_value.get('by_rating')}`",
        f"- Readiness: `{summary_value.get('by_readiness')}`",
        f"- Profiles: `{summary_value.get('by_profile')}`",
        f"- Polymarket: **{summary_value.get('polymarket_status')}**, quotes={summary_value.get('hub_quote_rows')}, open_child={summary_value.get('open_child_markets')}",
        "",
        "| Rating | ICAO | City | Profile | Phase | Proof | Source | Market | Strategy | Action |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        market = f"quotes={row.get('hub_quote_rows', row.get('quote_rows'))}, price={row.get('router_price')}"
        strategy = f"{row.get('router_strategy')} / {row.get('router_permission')}"
        source = f"{row.get('source_grade', '?')} {row.get('source_status', '')}"
        lines.append(
            f"| {row.get('rating')} | `{row.get('icao')}` | {row.get('city')} | {row.get('profile')} | "
            f"{row.get('thermal_phase')} | {row.get('plateau_proof')} | {source} | {market} | "
            f"{strategy} | {row.get('next_action') or row.get('profile_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "rating",
    "readiness",
    "icao",
    "city",
    "local_date",
    "profile",
    "thermal_phase",
    "plateau_proof",
    "weather_posture",
    "source_status",
    "source_grade",
    "source_issues",
    "source_conflict_classification",
    "source_conflict_unblock_lane",
    "fastest_obs_age_min",
    "day_state",
    "temperature_phase",
    "day_max_c",
    "current_c",
    "actual_bucket",
    "actual_bucket_scanned",
    "peak_local",
    "day_max_time_local",
    "stall_h",
    "warm30_c_h",
    "warm60_c_h",
    "warm120_c_h",
    "expected_remaining_gain_c",
    "trading_bias",
    "hub_quote_rows",
    "hub_accepting_rows",
    "hub_min_tick",
    "hub_max_liquidity",
    "router_permission",
    "router_phase",
    "router_strategy",
    "router_side",
    "router_bucket_c",
    "router_price",
    "strategy_assignment_confidence",
    "strategy_assignment_score",
    "d_group_repair_lane",
    "d_group_target_level",
    "d_group_repair_priority",
    "d_group_hard_source_live_blocked",
    "corridor_decision",
    "promotion_lane",
    "candidate_labels",
    "next_action",
    "source_blockers",
    "market_blockers",
    "mechanics_blockers",
    "strategy_blockers",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, passport_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in passport_rows:
            flat = dict(row)
            for key in ("weather_modifiers", "corridor_blockers"):
                if isinstance(flat.get(key), list):
                    flat[key] = "|".join(str(item) for item in flat[key])
            writer.writerow(flat)


def run_city_passport_matrix(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_city_passport_matrix()
    summary_value = payload.get("summary") or {}
    print(
        "city_passport_matrix "
        f"cities={summary_value.get('cities')} "
        f"ratings={summary_value.get('by_rating')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
