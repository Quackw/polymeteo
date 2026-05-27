#!/usr/bin/env python3
"""Audit the bridge from thermal-core live corridor to auto-bot execution.

Read-only guardrail for Ankara-like regressions: if the corridor emits a
`pass_live_corridor` row, the same trade key must reach daily shortlist and
then appear in the auto-bot report as an order attempt.
"""

from __future__ import annotations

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
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
SHORTLIST_JSON = ANALYSIS_DIR / "polymeteo_2_0_daily_shortlist.json"
AUTO_BOT_JSON = ANALYSIS_DIR / "polymeteo_2_0_auto_bot.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_live_bridge_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_live_bridge_audit.md"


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


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, Mapping)]
    if isinstance(payload, Mapping):
        raw = payload.get("rows") or payload.get("orders") or payload.get("cards") or payload.get("items") or []
        if isinstance(raw, list):
            return [row for row in raw if isinstance(row, Mapping)]
    return []


def trade_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    bucket = row.get("bucket_c")
    try:
        bucket_text = f"{float(bucket):g}"
    except (TypeError, ValueError):
        bucket_text = str(bucket or "")
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        bucket_text,
        str(row.get("side") or "").strip().upper(),
    )


def is_corridor_pass(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("thermal_core_corridor_decision") or row.get("corridor_decision") or "")
        == "pass_live_corridor"
    )


def block_reason(order: Mapping[str, Any]) -> str:
    execution = order.get("execution") if isinstance(order.get("execution"), Mapping) else {}
    return str(
        order.get("block_reason")
        or execution.get("block_reason")
        or order.get("reason")
        or ""
    )


def status_for(
    *,
    corridor_row: Mapping[str, Any],
    shortlist_row: Optional[Mapping[str, Any]],
    order_row: Optional[Mapping[str, Any]],
    skipped_row: Optional[Mapping[str, Any]],
) -> str:
    if shortlist_row is None:
        return "missing_from_daily_shortlist"
    if order_row is None:
        if skipped_row is not None:
            return "skipped_by_auto_bot"
        return "missing_from_auto_bot"
    execution_status = str(order_row.get("execution_status") or "")
    if bool(order_row.get("real_polymarket_order_sent")):
        return "sent_to_polymarket"
    if execution_status == "live_blocked":
        return "auto_bot_live_blocked"
    if execution_status == "live_error":
        return "auto_bot_live_error"
    if execution_status:
        return f"auto_bot_{execution_status}"
    return "auto_bot_order_seen"


def build_payload(
    *,
    corridor_json: Path = CORRIDOR_JSON,
    shortlist_json: Path = SHORTLIST_JSON,
    auto_bot_json: Path = AUTO_BOT_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    generated_at = generated_at_utc or now_utc()
    corridor_payload = read_json(corridor_json, {})
    shortlist_payload = read_json(shortlist_json, {})
    auto_payload = read_json(auto_bot_json, {})

    corridor_rows = rows(corridor_payload)
    shortlist_rows = rows(shortlist_payload)
    order_rows = rows(auto_payload)
    skipped_rows = [
        row
        for row in (auto_payload.get("skipped") if isinstance(auto_payload, Mapping) else []) or []
        if isinstance(row, Mapping)
    ]

    shortlist_index = {trade_key(row): row for row in shortlist_rows}
    order_index = {trade_key(row): row for row in order_rows}
    skipped_index = {trade_key(row): row for row in skipped_rows}
    pass_rows = [row for row in corridor_rows if is_corridor_pass(row)]

    audit_rows: list[Dict[str, Any]] = []
    for row in pass_rows:
        key = trade_key(row)
        shortlist_row = shortlist_index.get(key)
        order_row = order_index.get(key)
        skipped_row = skipped_index.get(key)
        status = status_for(
            corridor_row=row,
            shortlist_row=shortlist_row,
            order_row=order_row,
            skipped_row=skipped_row,
        )
        execution = order_row.get("execution") if isinstance(order_row, Mapping) else {}
        audit_rows.append(
            {
                "status": status,
                "city": row.get("city"),
                "icao": key[0],
                "local_date": key[1],
                "bucket_c": row.get("bucket_c"),
                "side": key[3],
                "thermal_core_label": row.get("thermal_core_label"),
                "corridor_price": row.get("thermal_core_corridor_price")
                or row.get("fresh_price")
                or row.get("price"),
                "corridor_score": row.get("thermal_core_live_review_score")
                or row.get("priority_score"),
                "in_daily_shortlist": shortlist_row is not None,
                "in_auto_bot_orders": order_row is not None,
                "auto_bot_execution_status": order_row.get("execution_status") if order_row else None,
                "auto_bot_real_order_sent": bool(order_row.get("real_polymarket_order_sent")) if order_row else False,
                "auto_bot_block_reason": block_reason(order_row) if order_row else "",
                "auto_bot_skip_reason": skipped_row.get("reason") if skipped_row else "",
                "polymarket_response_status": (
                    execution.get("polymarket_response", {}).get("status")
                    if isinstance(execution, Mapping)
                    and isinstance(execution.get("polymarket_response"), Mapping)
                    else None
                ),
            }
        )

    status_counts = Counter(row["status"] for row in audit_rows)
    has_regression = any(
        row["status"]
        in {
            "missing_from_daily_shortlist",
            "missing_from_auto_bot",
            "skipped_by_auto_bot",
            "auto_bot_live_blocked",
            "auto_bot_live_error",
        }
        for row in audit_rows
    )
    payload = {
        "generated_at_utc": generated_at,
        "mode": "thermal_core_live_bridge_audit_read_only",
        "summary": {
            "corridor_pass_rows": len(pass_rows),
            "audit_rows": len(audit_rows),
            "status_counts": dict(status_counts),
            "has_bridge_regression": has_regression,
        },
        "rows": audit_rows,
        "source_paths": {
            "thermal_core_live_corridor": str(corridor_json),
            "daily_shortlist": str(shortlist_json),
            "auto_bot": str(auto_bot_json),
        },
    }
    return payload


def write_markdown(path: Path, payload: Mapping[str, Any]) -> None:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Live Bridge Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Corridor pass rows: `{summary.get('corridor_pass_rows')}`",
        f"- Status counts: `{summary.get('status_counts')}`",
        f"- Bridge regression: `{summary.get('has_bridge_regression')}`",
        "",
    ]
    rows_payload = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if rows_payload:
        lines.extend(
            [
                "| City | Side | Bucket | Status | Price | Auto status | Block/skip |",
                "|---|---:|---:|---|---:|---|---|",
            ]
        )
        for row in rows_payload:
            reason = row.get("auto_bot_block_reason") or row.get("auto_bot_skip_reason") or ""
            lines.append(
                "| {city} | {side} | {bucket} | `{status}` | {price} | `{auto}` | {reason} |".format(
                    city=str(row.get("city") or row.get("icao") or "").replace("|", "/"),
                    side=row.get("side") or "",
                    bucket=row.get("bucket_c") if row.get("bucket_c") is not None else "",
                    status=row.get("status") or "",
                    price=row.get("corridor_price") if row.get("corridor_price") is not None else "",
                    auto=row.get("auto_bot_execution_status") or "",
                    reason=str(reason).replace("|", "/")[:180],
                )
            )
    else:
        lines.append("No `pass_live_corridor` rows right now.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    payload = build_payload()
    write_json(OUTPUT_JSON, payload)
    write_markdown(OUTPUT_MD, payload)
    summary = payload.get("summary", {})
    print(
        "thermal_core_live_bridge_audit "
        f"pass_rows={summary.get('corridor_pass_rows')} "
        f"regression={summary.get('has_bridge_regression')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
