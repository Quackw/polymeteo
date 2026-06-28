#!/usr/bin/env python3
"""Liquidity reality check for raw market-inertia micro-price NO paper PnL.

This board is diagnostic-only. It does not fetch live books by default, does not
promote rows, and never changes Telegram/live/risk/order state.
"""

from __future__ import annotations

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
CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_micro_price_liquidity_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_micro_price_liquidity_board.md"

MICRO_PRICE_CEILING = 0.005
STAKE_USD = 1.0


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
    if value in (None, "", "n/a", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_ratio(numerator: float, denominator: float) -> float | None:
    if denominator <= 0:
        return None
    return round(numerator / denominator, 4)


def row_key(row: Mapping[str, Any]) -> str:
    return str(row.get("raw_watch_case_key") or "").strip() or "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
            "NO",
            str(row.get("strategy_bucket") or ""),
        ]
    )


def classify_row(row: Mapping[str, Any]) -> tuple[str, str]:
    entry = safe_float(row.get("entry_no_price"))
    token = str(row.get("no_token_id") or row.get("token_id") or "").strip()
    best_no_ask = safe_float(row.get("best_no_ask") or row.get("fresh_no_price") or row.get("no_price"))
    no_depth = safe_float(row.get("no_pool_size") or row.get("pool_size") or row.get("liquidity"))
    closeout = str(row.get("closeout_status") or "")

    if entry is None:
        return "missing_entry_price", "entry NO price is absent; paper PnL cannot be liquidity-checked"
    if entry > MICRO_PRICE_CEILING:
        return "normal_price_not_micro", "entry NO price is above the micro-price audit ceiling"
    if closeout == "pending_truth":
        return "pending_truth_micro_price", "truth is still pending; keep as observation only"
    if not token and best_no_ask is None and no_depth is None:
        return (
            "micro_price_unverified_no_book",
            "paper PnL is based on a micro entry price, but no token/order-book depth was captured",
        )
    if best_no_ask is None:
        return "micro_price_missing_best_ask", "NO token/depth context exists, but best NO ask is missing"
    if no_depth is None:
        return "micro_price_missing_depth", "best NO ask exists, but available dollar depth is missing"
    if best_no_ask > entry:
        return "micro_price_worse_current_ask", "captured/current NO ask is worse than the paper entry price"
    if no_depth < STAKE_USD:
        return "micro_price_insufficient_depth", "captured/current NO depth is below the paper stake"
    return "micro_price_liquidity_plausible", "best ask and depth can support the paper stake"


def audit_row(row: Mapping[str, Any]) -> dict[str, Any]:
    entry = safe_float(row.get("entry_no_price"))
    paper_pnl = safe_float(row.get("paper_pnl_usd"))
    best_no_ask = safe_float(row.get("best_no_ask") or row.get("fresh_no_price") or row.get("no_price"))
    no_depth = safe_float(row.get("no_pool_size") or row.get("pool_size") or row.get("liquidity"))
    shares = round(STAKE_USD / entry, 4) if entry and entry > 0 else None
    status, reason = classify_row(row)
    verified = status == "micro_price_liquidity_plausible"
    return {
        "liquidity_case_key": row_key(row),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": row.get("strategy_bucket"),
        "truth_bucket": row.get("truth_bucket"),
        "closeout_status": row.get("closeout_status"),
        "entry_no_price": entry,
        "is_micro_price": bool(entry is not None and entry <= MICRO_PRICE_CEILING),
        "shares_for_one_usd": shares,
        "paper_pnl_usd": paper_pnl,
        "best_no_ask": best_no_ask,
        "no_depth_usd": no_depth,
        "depth_to_stake_ratio": safe_ratio(no_depth, STAKE_USD) if no_depth is not None else None,
        "no_token_id": row.get("no_token_id"),
        "liquidity_status": status,
        "liquidity_reason": reason,
        "paper_pnl_liquidity_verified": verified,
        "verified_pnl_usd": paper_pnl if verified else 0.0,
        "unverified_pnl_usd": paper_pnl if not verified else 0.0,
        "next_action": next_action(status),
        "read_only": True,
    }


def next_action(status: str) -> str:
    if status == "micro_price_liquidity_plausible":
        return "keep row as liquidity-plausible evidence; still separate from live"
    if status.startswith("micro_price_"):
        return "capture read-only token/order-book snapshot before treating this PnL as real"
    if status == "pending_truth_micro_price":
        return "wait for truth, then require liquidity proof before promotion discussion"
    return "keep outside micro-price liquidity promotion review"


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    statuses = Counter(str(row.get("liquidity_status")) for row in out_rows)
    micro_rows = [row for row in out_rows if row.get("is_micro_price")]
    unverified_micro = [
        row for row in micro_rows if not row.get("paper_pnl_liquidity_verified")
    ]
    verified_pnl = round(sum(safe_float(row.get("verified_pnl_usd"), 0.0) or 0.0 for row in out_rows), 4)
    unverified_pnl = round(sum(safe_float(row.get("unverified_pnl_usd"), 0.0) or 0.0 for row in out_rows), 4)
    return {
        "rows": len(out_rows),
        "micro_price_rows": len(micro_rows),
        "liquidity_verified_rows": sum(1 for row in out_rows if row.get("paper_pnl_liquidity_verified")),
        "unverified_micro_price_rows": len(unverified_micro),
        "verified_pnl_usd": verified_pnl,
        "unverified_pnl_usd": unverified_pnl,
        "paper_pnl_trust_state": "unverified" if unverified_micro else "liquidity_plausible_or_not_micro",
        "by_liquidity_status": dict(sorted(statuses.items())),
        "top_unverified": [
            {
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "entry_no_price": row.get("entry_no_price"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "reason": row.get("liquidity_reason"),
            }
            for row in sorted(
                unverified_micro,
                key=lambda item: abs(safe_float(item.get("paper_pnl_usd"), 0.0) or 0.0),
                reverse=True,
            )[:8]
        ],
        "next_action": "do not use micro-price paper PnL for promotion until read-only book depth is captured",
    }


def build_payload(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    closeout_payload = read_json(closeout_json)
    out_rows = [audit_row(row) for row in rows(closeout_payload)]
    out_rows.sort(
        key=lambda row: (
            0 if row.get("is_micro_price") else 1,
            str(row.get("liquidity_status")),
            str(row.get("icao")),
            str(row.get("local_date")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_micro_price_liquidity_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "tg_eligible_by_this_board": False,
        "promotion_allowed_by_this_board": False,
        "micro_price_ceiling": MICRO_PRICE_CEILING,
        "stake_usd": STAKE_USD,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {"closeout_json": str(closeout_json)},
        "policy": {
            "diagnostic_only": True,
            "network_fetch_by_default": False,
            "money_lane_counter_changed": False,
            "treat_unverified_micro_pnl_as_zero_for_promotion": True,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Micro-Price Liquidity Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only liquidity reality check**. No live, no Telegram, no orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Micro-price rows: **{summary.get('micro_price_rows')}**",
        f"- Verified / unverified micro rows: **{summary.get('liquidity_verified_rows')}/{summary.get('unverified_micro_price_rows')}**",
        f"- Verified PnL / unverified PnL: **{summary.get('verified_pnl_usd')}/{summary.get('unverified_pnl_usd')}**",
        f"- Trust state: **{summary.get('paper_pnl_trust_state')}**",
        f"- By status: `{summary.get('by_liquidity_status')}`",
        "",
        "| Status | ICAO | Date | Bucket | Entry NO | Shares/$1 | Paper PnL | Depth | Reason |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('liquidity_status')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('strategy_bucket')} | {row.get('entry_no_price')} | {row.get('shares_for_one_usd')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('no_depth_usd')} | {row.get('liquidity_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_micro_price_liquidity_board(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(closeout_json=closeout_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weather_market_inertia_micro_price_liquidity_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_micro_price_liquidity_board "
        f"rows={s.get('rows')} micro={s.get('micro_price_rows')} "
        f"verified={s.get('liquidity_verified_rows')} "
        f"unverified_micro={s.get('unverified_micro_price_rows')} "
        f"verified_pnl={s.get('verified_pnl_usd')} "
        f"unverified_pnl={s.get('unverified_pnl_usd')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
