#!/usr/bin/env python3
"""Build an explicit live/shadow/paper pool from city+strategy evidence.

Read-only. This layer does not place orders or enable live flags. It turns the
city passport, upgrade path, strategy registry, and Upper-NO micro corridor into
one operator-facing allowlist/denylist for city+strategy pairs.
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
UPGRADE_JSON = ANALYSIS_DIR / "city_upgrade_path.json"
STRATEGY_REGISTRY_JSON = ANALYSIS_DIR / "strategy_registry_status.json"
UPPER_NO_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.json"
SOURCE_BACKFILL_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
OUTPUT_JSON = ANALYSIS_DIR / "live_pool_builder.json"
OUTPUT_MD = ANALYSIS_DIR / "live_pool_builder.md"
OUTPUT_CSV = ANALYSIS_DIR / "live_pool_builder.csv"

UPPER_NO = "post_peak_upper_NO"
BASE_LIVE_CAP = 0.18
GOLD_LIVE_CAP = 0.25
GOLD_MAX_PER_DAY = 1
DEFAULT_MAX_PER_DAY = 2
RATING_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 4}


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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_codes(value: Any) -> list[str]:
    if value in (None, "", [], {}):
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    return [part for part in str(value).replace(",", "|").split("|") if part]


def keyed(rows_: Sequence[Mapping[str, Any]], key: str = "icao") -> dict[str, Mapping[str, Any]]:
    return {str(row.get(key) or "").upper(): row for row in rows_ if row.get(key)}


def strategy_status_map(registry_rows: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    return {
        str(row.get("strategy") or ""): str(row.get("status") or "unknown")
        for row in registry_rows
        if row.get("strategy")
    }


def active_market_icaos(source_backfill_rows: Sequence[Mapping[str, Any]]) -> set[str]:
    return {
        str(row.get("icao") or "").upper()
        for row in source_backfill_rows
        if row.get("icao") and row.get("polymarket_city") is not False
    }


def corridor_allowed_map(corridor_rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    allowed: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in corridor_rows:
        gate = str(row.get("corridor_gate") or "")
        if gate not in {"ready_live", "ready_manual_only"}:
            continue
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("label") or UPPER_NO),
            str(row.get("side") or "").upper(),
        )
        allowed[key] = row
    return allowed


def source_ok(row: Mapping[str, Any]) -> bool:
    grade = str(row.get("source_grade") or "").upper()
    status = str(row.get("source_status") or "").lower()
    issues = "|".join(split_codes(row.get("source_issues")) + split_codes(row.get("stabilization_reasons")))
    if grade in {"D", "F"} or status == "critical":
        return False
    hard_codes = (
        "source_conflict",
        "actual_bucket_not_scanned",
        "missing_actual_bucket",
        "settlement_source_unknown",
    )
    return not any(code in issues for code in hard_codes)


def market_ok(row: Mapping[str, Any]) -> bool:
    quote_rows = int(safe_float(row.get("hub_quote_rows"), safe_float(row.get("quote_rows"), 0)) or 0)
    accepting = int(safe_float(row.get("hub_accepting_rows"), 0) or 0)
    topology = str(row.get("topology_status") or "").lower()
    if topology and topology not in {"child_market_open", "ok"}:
        return False
    return quote_rows > 0 and accepting > 0


def clean_base(row: Mapping[str, Any]) -> tuple[bool, list[str]]:
    blockers: list[str] = []
    rating = str(row.get("rating") or "U")
    if rating in {"D", "U"}:
        blockers.append(f"rating_not_live:{rating}")
    if not source_ok(row):
        blockers.append("source_not_clean")
    if not market_ok(row):
        blockers.append("market_quotes_not_clean")
    if row.get("actual_bucket_scanned") is False:
        blockers.append("actual_bucket_not_scanned")
    if str(row.get("readiness") or "") == "degraded_or_blocked":
        blockers.append("city_degraded_or_blocked")
    return not blockers, blockers


def decide_upper_no(
    passport_row: Mapping[str, Any],
    corridor_row: Optional[Mapping[str, Any]],
    base_blockers: Sequence[str],
) -> tuple[str, str, list[str], str, int]:
    blockers = list(base_blockers)
    tier = "blocked"
    price = safe_float(
        corridor_row.get("candidate_no_price") if corridor_row else None,
        safe_float(passport_row.get("router_price")),
    )
    if corridor_row is None:
        blockers.append("upper_no_corridor_not_allowed")
    elif str(corridor_row.get("token_bridge_status") or "") != "quote_tokens_present":
        blockers.append("token_bridge_not_ready")
    elif corridor_row.get("quote_review_eligible") is False:
        blockers.append("quote_review_not_eligible")

    if price is None:
        blockers.append("missing_entry_price")
    elif price <= BASE_LIVE_CAP:
        tier = "base"
    elif price <= GOLD_LIVE_CAP:
        tier = "gold"
    else:
        tier = "blocked"
        blockers.append(f"entry_price_above_gold_cap:{price:.3f}>{GOLD_LIVE_CAP:.2f}")

    spread = safe_float(corridor_row.get("model_spread_c") if corridor_row else None)
    if tier == "gold":
        if spread is None or spread > 2.5:
            blockers.append("gold_tier_model_spread_too_wide")
        if str(passport_row.get("rating") or "") not in {"A", "B"}:
            blockers.append("gold_tier_requires_A_or_B_city")

    if blockers:
        if "upper_no_corridor_not_allowed" in blockers and source_ok(passport_row) and market_ok(passport_row):
            return "shadow_only", "upper_no_waiting_for_clean_corridor", blockers, "none", 0
        return "blocked", "upper_no_blocked_by_live_pool", blockers, "none", 0
    if tier == "gold":
        return "gold_tier_allowed", "upper_no_gold_tier_allowed", blockers, "gold", GOLD_MAX_PER_DAY
    return "auto_live_allowed", "upper_no_base_live_allowed", blockers, "base", DEFAULT_MAX_PER_DAY


def decide_non_upper(
    passport_row: Mapping[str, Any],
    strategy_status: str,
    base_blockers: Sequence[str],
) -> tuple[str, str, list[str], str, int]:
    strategy = str(passport_row.get("router_strategy") or "none")
    blockers = list(base_blockers)
    if strategy_status in {"blocked", "unknown"}:
        blockers.append(f"strategy_status:{strategy_status}")
    if strategy in {"yes_ladder_hot", "printed_bucket_market_lag", "confirmed_bucket_lag"}:
        blockers.append("exit_rule_not_live_proven")
    if blockers:
        if source_ok(passport_row) and market_ok(passport_row) and strategy_status in {"active_dispatcher", "shadow", "research"}:
            return "shadow_only", "collect_exit_or_closeout_proof", blockers, "none", 0
        return "blocked", "non_upper_blocked_by_live_pool", blockers, "none", 0
    if strategy_status == "research":
        return "paper_only", "research_strategy_collect_paper", ["research_strategy_not_live"], "none", 0
    return "shadow_only", "non_upper_kept_shadow_until_live_proof", ["non_upper_live_not_enabled"], "none", 0


def build_row(
    passport_row: Mapping[str, Any],
    upgrade_row: Optional[Mapping[str, Any]],
    strategy_statuses: Mapping[str, str],
    allowed_corridor: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> Dict[str, Any]:
    strategy = str(passport_row.get("router_strategy") or "none")
    side = str(passport_row.get("router_side") or "").upper()
    base_ok, base_blockers = clean_base(passport_row)
    strategy_status = strategy_statuses.get(strategy, "unknown")
    corridor_row = allowed_corridor.get((str(passport_row.get("icao") or "").upper(), strategy, side))

    if strategy == UPPER_NO:
        permission, reason, blockers, live_tier, max_per_day = decide_upper_no(passport_row, corridor_row, base_blockers)
    elif strategy == "none":
        permission, reason, blockers, live_tier, max_per_day = (
            "watch_only",
            "no_current_dispatcher_strategy",
            base_blockers + ["no_selected_strategy"],
            "none",
            0,
        )
    else:
        permission, reason, blockers, live_tier, max_per_day = decide_non_upper(
            passport_row, strategy_status, base_blockers
        )

    if permission in {"blocked", "watch_only"} and base_ok and strategy != "none":
        permission = "paper_only" if strategy_status == "research" else permission

    priority = 0
    if permission == "auto_live_allowed":
        priority += 1000
    elif permission == "gold_tier_allowed":
        priority += 900
    elif permission == "shadow_only":
        priority += 500
    elif permission == "paper_only":
        priority += 300
    priority += max(0, 40 - RATING_ORDER.get(str(passport_row.get("rating") or "U"), 9) * 10)
    if strategy == UPPER_NO:
        priority += 50
    if source_ok(passport_row):
        priority += 20
    if market_ok(passport_row):
        priority += 20

    return {
        "icao": passport_row.get("icao"),
        "city": passport_row.get("city"),
        "local_date": passport_row.get("local_date"),
        "rating": passport_row.get("rating"),
        "readiness": passport_row.get("readiness"),
        "profile": passport_row.get("profile"),
        "thermal_phase": passport_row.get("thermal_phase"),
        "strategy": strategy,
        "strategy_status": strategy_status,
        "side": side,
        "bucket": passport_row.get("router_bucket_c"),
        "entry_price": (
            corridor_row.get("candidate_no_price")
            if corridor_row and corridor_row.get("candidate_no_price") is not None
            else passport_row.get("router_price")
        ),
        "permission": permission,
        "reason": reason,
        "blockers": blockers,
        "live_tier": live_tier,
        "max_orders_per_day": max_per_day,
        "source_grade": passport_row.get("source_grade"),
        "source_status": passport_row.get("source_status"),
        "topology_status": passport_row.get("topology_status"),
        "hub_quote_rows": passport_row.get("hub_quote_rows"),
        "hub_accepting_rows": passport_row.get("hub_accepting_rows"),
        "upgrade_action": upgrade_row.get("upgrade_action") if upgrade_row else None,
        "next_step": upgrade_row.get("next_step") if upgrade_row else None,
        "priority": priority,
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    upgrade_json: Path = UPGRADE_JSON,
    strategy_registry_json: Path = STRATEGY_REGISTRY_JSON,
    upper_no_corridor_json: Path = UPPER_NO_CORRIDOR_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    passport_payload = read_json(passport_json, {})
    upgrade_payload = read_json(upgrade_json, {})
    registry_payload = read_json(strategy_registry_json, {})
    corridor_payload = read_json(upper_no_corridor_json, {})
    source_backfill_payload = read_json(source_backfill_json, {})

    upgrade_by_icao = keyed(rows(upgrade_payload))
    statuses = strategy_status_map(rows(registry_payload))
    allowed_corridor = corridor_allowed_map(rows(corridor_payload))
    active_icaos = active_market_icaos(rows(source_backfill_payload))
    passport_rows = rows(passport_payload)
    if active_icaos:
        passport_rows = [row for row in passport_rows if str(row.get("icao") or "").upper() in active_icaos]
    pool_rows = [
        build_row(row, upgrade_by_icao.get(str(row.get("icao") or "").upper()), statuses, allowed_corridor)
        for row in passport_rows
    ]
    pool_rows.sort(
        key=lambda row: (
            -int(row.get("priority") or 0),
            RATING_ORDER.get(str(row.get("rating") or "U"), 9),
            str(row.get("icao") or ""),
        )
    )
    permissions = Counter(str(row.get("permission") or "unknown") for row in pool_rows)
    strategies = Counter(str(row.get("strategy") or "unknown") for row in pool_rows)
    tiers = Counter(str(row.get("live_tier") or "none") for row in pool_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "live_pool_builder",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "policy": {
            "base_live_cap": BASE_LIVE_CAP,
            "gold_live_cap": GOLD_LIVE_CAP,
            "gold_max_orders_per_day": GOLD_MAX_PER_DAY,
            "default_max_orders_per_day": DEFAULT_MAX_PER_DAY,
            "broad_live_enabled": False,
            "upper_no_micro_live_only": True,
        },
        "source_paths": {
            "city_passport_matrix": str(passport_json),
            "city_upgrade_path": str(upgrade_json),
            "strategy_registry_status": str(strategy_registry_json),
            "upper_no_micro_live_corridor": str(upper_no_corridor_json),
            "source_passport_backfill": str(source_backfill_json),
        },
        "summary": {
            "cities": len(pool_rows),
            "active_market_cities": len(active_icaos) if active_icaos else None,
            "by_permission": dict(permissions),
            "by_strategy": dict(strategies),
            "by_live_tier": dict(tiers),
            "auto_live_allowed": permissions.get("auto_live_allowed", 0),
            "gold_tier_allowed": permissions.get("gold_tier_allowed", 0),
            "shadow_only": permissions.get("shadow_only", 0),
            "paper_only": permissions.get("paper_only", 0),
            "blocked": permissions.get("blocked", 0),
            "watch_only": permissions.get("watch_only", 0),
            "live_pool_icaos": [
                row.get("icao")
                for row in pool_rows
                if row.get("permission") in {"auto_live_allowed", "gold_tier_allowed"}
            ],
        },
        "rows": pool_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    policy = payload.get("policy") if isinstance(payload.get("policy"), Mapping) else {}
    lines = [
        "# Live Pool Builder",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only city+strategy live pool. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Permissions: `{summary.get('by_permission')}`",
        f"- Strategies: `{summary.get('by_strategy')}`",
        f"- Live tiers: `{summary.get('by_live_tier')}`",
        f"- Base cap: **{policy.get('base_live_cap')}**",
        f"- Gold cap: **{policy.get('gold_live_cap')}**",
        f"- Live pool ICAOs: `{summary.get('live_pool_icaos')}`",
        "",
        "| Priority | Permission | ICAO | Rating | Strategy | Side | Price | Tier | Reason | Blockers |",
        "| ---: | --- | --- | --- | --- | --- | ---: | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        blockers = ",".join(str(item) for item in row.get("blockers") or [])
        lines.append(
            f"| {row.get('priority')} | {row.get('permission')} | `{row.get('icao')}` | "
            f"{row.get('rating')} | {row.get('strategy')} | {row.get('side')} | "
            f"{row.get('entry_price')} | {row.get('live_tier')} | {row.get('reason')} | {blockers} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "priority",
    "permission",
    "icao",
    "city",
    "local_date",
    "rating",
    "readiness",
    "profile",
    "thermal_phase",
    "strategy",
    "strategy_status",
    "side",
    "bucket",
    "entry_price",
    "live_tier",
    "max_orders_per_day",
    "reason",
    "blockers",
    "source_grade",
    "source_status",
    "topology_status",
    "hub_quote_rows",
    "hub_accepting_rows",
    "upgrade_action",
    "next_step",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, pool_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in pool_rows:
            flat = dict(row)
            if isinstance(flat.get("blockers"), list):
                flat["blockers"] = "|".join(str(item) for item in flat["blockers"])
            writer.writerow(flat)


def run_live_pool_builder(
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
    payload = run_live_pool_builder()
    summary = payload.get("summary") or {}
    print(
        "live_pool_builder "
        f"cities={summary.get('cities')} "
        f"auto_live={summary.get('auto_live_allowed')} "
        f"gold={summary.get('gold_tier_allowed')} "
        f"shadow={summary.get('shadow_only')} "
        f"blocked={summary.get('blocked')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
