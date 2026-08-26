#!/usr/bin/env python3
"""Audit whether the current shortlist would pass a narrow live corridor.

Read-only: no orders, no live flag edits.  This answers the operator question:
"if budgets were free, would the bot have any non-junk candidate right now?"
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence


BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from trading.project_auto_paper_executor import DAILY_SHORTLIST_JSON  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
AUTO_BOT_JSON = ANALYSIS_DIR / "polymeteo_2_0_auto_bot.json"
OUTPUT_JSON = ANALYSIS_DIR / "live_corridor_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "live_corridor_audit.md"


STRICT_MIN_EDGE_PCT = 70.0
STRICT_MIN_PRICE = 0.01
STRICT_MAX_PRICE = 0.05
NEAR_MISS_MIN_EDGE_PCT = 60.0
NEAR_MISS_MAX_PRICE = 0.12
GOOD_TRUST = {"medium", "high"}
GOOD_CONFIDENCE = {"medium", "high"}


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


def safe_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def rows_from(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return [dict(row) for row in rows if isinstance(row, Mapping)]


def row_price(row: Mapping[str, Any]) -> float:
    side = str(row.get("side") or "").upper()
    if side == "NO":
        return safe_float(row.get("price"), safe_float(row.get("no_price"), 0.0) or 0.0) or 0.0
    return safe_float(row.get("price"), 0.0) or 0.0


def classify_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    side = str(row.get("side") or "").strip().upper()
    edge = abs(safe_float(row.get("edge_pct"), 0.0) or 0.0)
    price = row_price(row)
    trust = str(row.get("trust_level") or "").strip().lower()
    confidence = str(row.get("confidence") or "").strip().lower()
    quote_status = str(row.get("quote_status") or "").strip().lower()
    source = str(row.get("source") or "").strip()
    strategy_code = str(row.get("strategy_code") or "").strip().upper()
    scanner_live_eligible = safe_bool(row.get("scanner_live_eligible"))
    has_token = bool(row.get("no_token_id") if side == "NO" else row.get("yes_token_id"))

    blockers: list[str] = []
    warnings: list[str] = []

    if side != "NO":
        blockers.append(f"side_not_no:{side or 'missing'}")
    if edge < STRICT_MIN_EDGE_PCT:
        blockers.append(f"edge_below_strict:{edge:.2f}<{STRICT_MIN_EDGE_PCT:.2f}")
    if price < STRICT_MIN_PRICE:
        blockers.append(f"price_below_tick:{price:.3f}<{STRICT_MIN_PRICE:.3f}")
    if price > STRICT_MAX_PRICE:
        blockers.append(f"price_above_strict:{price:.3f}>{STRICT_MAX_PRICE:.3f}")
    if trust not in GOOD_TRUST:
        blockers.append(f"trust_not_good:{trust or 'missing'}")
    if confidence not in GOOD_CONFIDENCE:
        blockers.append(f"confidence_not_good:{confidence or 'missing'}")
    if quote_status and quote_status != "ok":
        blockers.append(f"quote_not_ok:{quote_status}")
    if not has_token:
        blockers.append("missing_token_id")
    if source == "all_city_no_probe_scanner" or strategy_code == "NO_ALL_CITY_PROBE":
        blockers.append("all_city_probe_shadow_only_until_closed_edge_review")
        if not scanner_live_eligible:
            blockers.append("scanner_not_live_eligible")
    else:
        warnings.append(f"non_all_city_source:{source or strategy_code or 'unknown'}")

    near_miss_blockers: list[str] = []
    if side != "NO":
        near_miss_blockers.append(f"side_not_no:{side or 'missing'}")
    if edge < NEAR_MISS_MIN_EDGE_PCT:
        near_miss_blockers.append(f"edge_below_near:{edge:.2f}<{NEAR_MISS_MIN_EDGE_PCT:.2f}")
    if price < STRICT_MIN_PRICE:
        near_miss_blockers.append(f"price_below_tick:{price:.3f}<{STRICT_MIN_PRICE:.3f}")
    if price > NEAR_MISS_MAX_PRICE:
        near_miss_blockers.append(f"price_above_near:{price:.3f}>{NEAR_MISS_MAX_PRICE:.3f}")
    if trust not in GOOD_TRUST:
        near_miss_blockers.append(f"trust_not_good:{trust or 'missing'}")
    if confidence not in GOOD_CONFIDENCE:
        near_miss_blockers.append(f"confidence_not_good:{confidence or 'missing'}")
    if quote_status and quote_status != "ok":
        near_miss_blockers.append(f"quote_not_ok:{quote_status}")
    if not has_token:
        near_miss_blockers.append("missing_token_id")
    if source == "all_city_no_probe_scanner" or strategy_code == "NO_ALL_CITY_PROBE":
        near_miss_blockers.append("all_city_probe_shadow_only_until_closed_edge_review")

    if not blockers:
        status = "strict_pass_budget_free"
    elif not near_miss_blockers:
        status = "near_miss"
    else:
        status = "block"

    return {
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "side": side,
        "bucket_c": row.get("bucket_c"),
        "price": price,
        "edge_pct": row.get("edge_pct"),
        "abs_edge_pct": round(edge, 6),
        "trust_level": row.get("trust_level"),
        "confidence": row.get("confidence"),
        "priority": row.get("priority"),
        "priority_score": row.get("priority_score"),
        "city_status": row.get("city_status"),
        "operator_action": row.get("operator_action"),
        "source": row.get("source"),
        "strategy_code": row.get("strategy_code"),
        "scanner_live_eligible": scanner_live_eligible,
        "quote_status": row.get("quote_status"),
        "has_token": has_token,
        "status": status,
        "blockers": blockers,
        "warnings": warnings,
        "near_miss_blockers": near_miss_blockers,
        "polymarket_url": row.get("polymarket_url"),
    }


def build_payload(
    *,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    auto_bot_json: Path = AUTO_BOT_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    shortlist_payload = read_json(shortlist_json, {})
    auto_bot_payload = read_json(auto_bot_json, {})
    rows = rows_from(shortlist_payload if isinstance(shortlist_payload, Mapping) else {})
    audited = [classify_row(row) for row in rows]
    audited.sort(
        key=lambda row: (
            {"strict_pass_budget_free": 0, "near_miss": 1, "block": 2}.get(str(row.get("status")), 9),
            -float(row.get("abs_edge_pct") or 0.0),
            float(row.get("price") or 99.0),
        )
    )
    blocker_counts: Counter[str] = Counter()
    for row in audited:
        blocker_counts.update(row.get("blockers") or [])
    auto_summary = auto_bot_payload.get("summary") if isinstance(auto_bot_payload.get("summary"), Mapping) else {}
    live_budget_usage = (
        auto_bot_payload.get("live_budget_usage")
        if isinstance(auto_bot_payload.get("live_budget_usage"), Mapping)
        else {}
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "analysis_only_no_orders_no_flag_changes",
        "corridor": {
            "strict_min_edge_pct": STRICT_MIN_EDGE_PCT,
            "strict_price_range": [STRICT_MIN_PRICE, STRICT_MAX_PRICE],
            "near_miss_min_edge_pct": NEAR_MISS_MIN_EDGE_PCT,
            "near_miss_max_price": NEAR_MISS_MAX_PRICE,
            "allowed_side": "NO",
            "required_trust": sorted(GOOD_TRUST),
            "required_confidence": sorted(GOOD_CONFIDENCE),
        },
        "source_paths": {
            "shortlist": str(shortlist_json),
            "auto_bot": str(auto_bot_json),
        },
        "summary": {
            "shortlist_rows": len(audited),
            "no_rows": sum(1 for row in audited if row.get("side") == "NO"),
            "strict_pass_budget_free": sum(1 for row in audited if row.get("status") == "strict_pass_budget_free"),
            "near_miss": sum(1 for row in audited if row.get("status") == "near_miss"),
            "blocked": sum(1 for row in audited if row.get("status") == "block"),
            "by_status": dict(Counter(str(row.get("status")) for row in audited)),
            "top_blockers": dict(blocker_counts.most_common(12)),
            "auto_bot_summary": dict(auto_summary),
            "live_budget_usage": dict(live_budget_usage),
            "budget_is_main_current_blocker": bool(
                auto_summary.get("selected")
                and not auto_summary.get("live_orders")
                and (
                    safe_float(live_budget_usage.get("live_stake_today_usd"), 0.0) or 0.0
                )
                >= 0.95 * (safe_float((auto_bot_payload.get("config") or {}).get("live_daily_budget_usd"), 10.0) or 10.0)
            ),
        },
        "rows": audited,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    corridor = payload.get("corridor") if isinstance(payload.get("corridor"), Mapping) else {}
    lines = [
        "# Live Corridor Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        "- Read-only: no orders, no live flag edits.",
        "",
        "## Corridor",
        "",
        f"- Side: `{corridor.get('allowed_side')}`",
        f"- Edge: `>= {corridor.get('strict_min_edge_pct')}pp`",
        f"- Price: `{corridor.get('strict_price_range')}`",
        f"- Trust/confidence: `{corridor.get('required_trust')}` / `{corridor.get('required_confidence')}`",
        "",
        "## Summary",
        "",
        f"- Shortlist rows: **{summary.get('shortlist_rows', 0)}**",
        f"- NO rows: **{summary.get('no_rows', 0)}**",
        f"- Strict pass if budget-free: **{summary.get('strict_pass_budget_free', 0)}**",
        f"- Near misses: **{summary.get('near_miss', 0)}**",
        f"- Blocked: **{summary.get('blocked', 0)}**",
        f"- Status counts: `{summary.get('by_status')}`",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        "",
        "## Candidates",
        "",
        "| Status | City | Side | Bucket | Price | Edge | Trust | Conf | Source | Blockers |",
        "|---|---|---|---:|---:|---:|---|---|---|---|",
    ]
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in (row.get("blockers") or [])[:4])
        lines.append(
            "| {status} | {city} | {side} | {bucket} | {price:.3f} | {edge} | {trust} | {conf} | {source} | {blockers} |".format(
                status=row.get("status"),
                city=str(row.get("city") or row.get("icao") or "?").replace("|", "/"),
                side=row.get("side") or "",
                bucket=row.get("bucket_c") if row.get("bucket_c") is not None else "",
                price=safe_float(row.get("price"), 0.0) or 0.0,
                edge=row.get("edge_pct") if row.get("edge_pct") is not None else "",
                trust=row.get("trust_level") or "",
                conf=row.get("confidence") or "",
                source=str(row.get("source") or "").replace("|", "/"),
                blockers=blockers.replace("|", "/"),
            )
        )
    lines.append("")
    return "\n".join(lines)


def run_live_corridor_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> Dict[str, Any]:
    payload = build_payload(**kwargs)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_live_corridor_audit()
    summary = payload.get("summary", {})
    print(
        "live_corridor_audit "
        f"shortlist={summary.get('shortlist_rows', 0)} "
        f"strict_pass_budget_free={summary.get('strict_pass_budget_free', 0)} "
        f"near_miss={summary.get('near_miss', 0)} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
