#!/usr/bin/env python3
"""Realistic-fill board for market-inertia raw NO observations.

This board is diagnostic-only. It joins raw quote-capture and raw closeout rows
to answer one question: do we have direction proof and realistic book depth at
the same time?
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_CAPTURE_JSON = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.json"
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_realistic_fill_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_realistic_fill_board.md"

STAKE_USD = 1.0
MAX_REALISTIC_NO_ASK = 0.02
MAX_ABS_ASK_SLIPPAGE = 0.005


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


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def generated_date(generated_at_utc: str | None) -> date:
    value = generated_at_utc or now_utc()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def historical_local_date(row: Mapping[str, Any], run_date: date) -> bool:
    row_date = parse_date(row.get("local_date"))
    return row_date is not None and row_date < run_date


def case_key(row: Mapping[str, Any]) -> str:
    existing = str(row.get("raw_watch_case_key") or row.get("liquidity_case_key") or "").strip()
    if existing:
        return existing
    return "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
            "NO",
            str(row.get("strategy_bucket") or ""),
        ]
    )


def merge_source_rows(
    *,
    quote_capture_payload: Mapping[str, Any],
    raw_closeout_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in rows(quote_capture_payload):
        if str(row.get("side") or "").upper() != "NO":
            continue
        key = case_key(row)
        if not key:
            continue
        item = dict(row)
        item["realistic_fill_source"] = "quote_capture"
        item["realistic_fill_case_key"] = key
        merged[key] = item
    for row in rows(raw_closeout_payload):
        key = case_key(row)
        if not key:
            continue
        item = {**merged.get(key, {}), **dict(row)}
        item["realistic_fill_source"] = "raw_closeout" if key not in merged else "quote_capture+raw_closeout"
        item["realistic_fill_case_key"] = key
        merged[key] = item
    return list(merged.values())


def classify_fill(row: Mapping[str, Any], *, run_date: date) -> tuple[str, str]:
    entry = safe_float(row.get("entry_no_price"))
    best_no = safe_float(row.get("best_no_ask") or row.get("fresh_no_price") or row.get("no_price"))
    depth = safe_float(row.get("no_pool_size") or row.get("no_depth_usd") or row.get("pool_size"))
    token = str(row.get("no_token_id") or row.get("token_id") or "").strip()
    if entry is None:
        return "missing_entry_price", "entry NO price is missing"
    if best_no is None and depth is None and not token:
        if historical_local_date(row, run_date):
            return "historical_missing_book_unrecoverable", "book was not captured during the historical market window"
        return "missing_book_snapshot", "no token, best NO ask, or depth was captured"
    if best_no is None:
        return "missing_best_no_ask", "book snapshot lacks best NO ask"
    if depth is None:
        if historical_local_date(row, run_date):
            return "historical_missing_depth_unrecoverable", "NO depth was not captured during the historical market window"
        return "missing_no_depth", "book snapshot lacks NO depth"
    if depth < STAKE_USD:
        if historical_local_date(row, run_date):
            return "historical_thin_depth_unrecoverable", "NO depth was too thin during the historical market window"
        return "insufficient_no_depth", "NO depth is below the 1 USD paper stake"
    if best_no > MAX_REALISTIC_NO_ASK:
        if historical_local_date(row, run_date):
            return "historical_repriced_unrecoverable", "NO ask was already expensive during the historical market window"
        return "ask_too_expensive_now", "current/captured NO ask is above the cheap-entry corridor"
    if best_no - entry > MAX_ABS_ASK_SLIPPAGE:
        return "ask_too_far_from_entry", "best NO ask is too far above the paper entry price"
    return "fill_plausible", "best NO ask and depth are close enough to the paper entry"


def direction_status(row: Mapping[str, Any]) -> str:
    closeout = str(row.get("closeout_status") or "")
    if closeout == "raw_watch_win" or row.get("raw_watch_win") is True:
        return "direction_win"
    if closeout == "raw_watch_loss" or row.get("raw_watch_win") is False:
        return "direction_loss"
    if closeout == "pending_truth":
        return "pending_truth"
    return "quote_only_pending_truth"


def evidence_status(*, fill_status: str, direction: str) -> str:
    if fill_status == "fill_plausible" and direction == "direction_win":
        return "proven_direction_and_fill"
    if fill_status == "fill_plausible" and direction in {"pending_truth", "quote_only_pending_truth"}:
        return "fill_plausible_wait_truth"
    if fill_status == "fill_plausible" and direction == "direction_loss":
        return "realistic_fill_loss"
    if direction == "direction_win":
        return "direction_win_fill_unproven"
    if direction == "direction_loss":
        return "direction_loss_fill_unproven"
    return "wait_or_reject_by_fill"


def repair_lane(fill_status: str) -> str:
    if fill_status == "missing_book_snapshot":
        return "capture_full_book_snapshot"
    if fill_status == "historical_missing_book_unrecoverable":
        return "do_not_recover_historical_no_book"
    if fill_status == "missing_no_depth":
        return "capture_no_depth"
    if fill_status == "historical_missing_depth_unrecoverable":
        return "do_not_recover_historical_no_depth"
    if fill_status == "insufficient_no_depth":
        return "avoid_thin_depth_or_capture_deeper_book"
    if fill_status == "historical_thin_depth_unrecoverable":
        return "do_not_recover_historical_thin_depth"
    if fill_status in {"ask_too_expensive_now", "ask_too_far_from_entry"}:
        return "capture_before_market_reprices"
    if fill_status == "historical_repriced_unrecoverable":
        return "do_not_recover_historical_reprice"
    if fill_status == "fill_plausible":
        return "no_repair_needed_for_fill"
    return "review_fill_evidence"


def audit_row(row: Mapping[str, Any], *, run_date: date) -> dict[str, Any]:
    fill_status, fill_reason = classify_fill(row, run_date=run_date)
    direction = direction_status(row)
    entry = safe_float(row.get("entry_no_price"))
    best_no = safe_float(row.get("best_no_ask") or row.get("fresh_no_price") or row.get("no_price"))
    depth = safe_float(row.get("no_pool_size") or row.get("no_depth_usd") or row.get("pool_size"))
    return {
        "realistic_fill_case_key": case_key(row),
        "source": row.get("realistic_fill_source"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": row.get("strategy_bucket"),
        "truth_bucket": row.get("truth_bucket"),
        "capture_status": row.get("capture_status") or row.get("quote_capture_status"),
        "capture_blocker_reason": row.get("capture_blocker_reason") or row.get("quote_capture_blocker_reason"),
        "closeout_status": row.get("closeout_status"),
        "entry_no_price": entry,
        "best_no_ask": best_no,
        "no_depth_usd": depth,
        "ask_slippage": round(best_no - entry, 6) if best_no is not None and entry is not None else None,
        "no_token_id": row.get("no_token_id"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "direction_status": direction,
        "fill_status": fill_status,
        "fill_reason": fill_reason,
        "repair_lane": repair_lane(fill_status),
        "evidence_status": evidence_status(fill_status=fill_status, direction=direction),
        "next_action": next_action(fill_status=fill_status, direction=direction),
        "read_only": True,
    }


def next_action(*, fill_status: str, direction: str) -> str:
    status = evidence_status(fill_status=fill_status, direction=direction)
    if status == "proven_direction_and_fill":
        return "review as strongest paper evidence; still no live promotion from this board"
    if status == "fill_plausible_wait_truth":
        return "wait for truth closeout; this is the current best observation lane"
    if fill_status in {"ask_too_expensive_now", "ask_too_far_from_entry"}:
        return "capture earlier; current book already moved away from paper entry"
    if fill_status == "historical_missing_book_unrecoverable":
        return "treat as direction-only history; do not chase impossible retroactive book proof"
    if fill_status == "historical_missing_depth_unrecoverable":
        return "treat as direction-only history; do not chase impossible retroactive depth proof"
    if fill_status == "historical_repriced_unrecoverable":
        return "treat as late-price history; only use it to schedule earlier future capture"
    if fill_status == "historical_thin_depth_unrecoverable":
        return "treat as thin-depth history; only use it as a future liquidity caution"
    if fill_status.startswith("missing_"):
        return "keep observing until token, ask, and depth are captured"
    return "keep as diagnostic only"


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    evidence_counts = Counter(str(row.get("evidence_status")) for row in out_rows)
    fill_counts = Counter(str(row.get("fill_status")) for row in out_rows)
    repair_counts = Counter(
        str(row.get("repair_lane"))
        for row in out_rows
        if str(row.get("evidence_status")) == "direction_win_fill_unproven"
    )
    strongest = [
        row
        for row in out_rows
        if row.get("evidence_status") in {"proven_direction_and_fill", "fill_plausible_wait_truth"}
    ]
    repair_examples = [
        {
            "repair_lane": row.get("repair_lane"),
            "icao": row.get("icao"),
            "local_date": row.get("local_date"),
            "entry_no_price": row.get("entry_no_price"),
            "best_no_ask": row.get("best_no_ask"),
            "no_depth_usd": row.get("no_depth_usd"),
            "fill_status": row.get("fill_status"),
        }
        for row in out_rows
        if str(row.get("evidence_status")) == "direction_win_fill_unproven"
    ][:8]
    return {
        "rows": len(out_rows),
        "proven_direction_and_fill_rows": evidence_counts["proven_direction_and_fill"],
        "fill_plausible_wait_truth_rows": evidence_counts["fill_plausible_wait_truth"],
        "direction_win_fill_unproven_rows": evidence_counts["direction_win_fill_unproven"],
        "by_evidence_status": dict(sorted(evidence_counts.items())),
        "by_fill_status": dict(sorted(fill_counts.items())),
        "unproven_win_repair_lanes": dict(repair_counts.most_common(12)),
        "historical_no_book_unrecoverable_rows": sum(
            1 for row in out_rows if row.get("fill_status") == "historical_missing_book_unrecoverable"
        ),
        "historical_no_depth_unrecoverable_rows": sum(
            1 for row in out_rows if row.get("fill_status") == "historical_missing_depth_unrecoverable"
        ),
        "historical_repriced_unrecoverable_rows": sum(
            1 for row in out_rows if row.get("fill_status") == "historical_repriced_unrecoverable"
        ),
        "historical_thin_depth_unrecoverable_rows": sum(
            1 for row in out_rows if row.get("fill_status") == "historical_thin_depth_unrecoverable"
        ),
        "active_capture_full_book_rows": sum(
            1 for row in out_rows if row.get("repair_lane") == "capture_full_book_snapshot"
        ),
        "active_capture_no_depth_rows": sum(
            1 for row in out_rows if row.get("repair_lane") == "capture_no_depth"
        ),
        "active_capture_before_reprice_rows": sum(
            1 for row in out_rows if row.get("repair_lane") == "capture_before_market_reprices"
        ),
        "active_thin_depth_rows": sum(
            1 for row in out_rows if row.get("repair_lane") == "avoid_thin_depth_or_capture_deeper_book"
        ),
        "top_unproven_win_repair_examples": repair_examples,
        "strongest_rows": [
            {
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "entry_no_price": row.get("entry_no_price"),
                "best_no_ask": row.get("best_no_ask"),
                "no_depth_usd": row.get("no_depth_usd"),
                "direction_status": row.get("direction_status"),
                "evidence_status": row.get("evidence_status"),
                "capture_status": row.get("capture_status"),
            }
            for row in strongest[:8]
        ],
        "next_action": "turn unproven direction wins into proven fill evidence by fixing the largest repair lane first",
    }


def build_payload(
    *,
    quote_capture_json: Path = QUOTE_CAPTURE_JSON,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    run_date = generated_date(generated)
    quote_payload = read_json(quote_capture_json)
    closeout_payload = read_json(raw_closeout_json)
    out_rows = [
        audit_row(row, run_date=run_date)
        for row in merge_source_rows(quote_capture_payload=quote_payload, raw_closeout_payload=closeout_payload)
    ]
    rank = {
        "proven_direction_and_fill": 0,
        "fill_plausible_wait_truth": 1,
        "direction_win_fill_unproven": 2,
        "wait_or_reject_by_fill": 3,
    }
    out_rows.sort(key=lambda row: (rank.get(str(row.get("evidence_status")), 9), str(row.get("icao")), str(row.get("local_date"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_realistic_fill_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "tg_eligible_by_this_board": False,
        "promotion_allowed_by_this_board": False,
        "stake_usd": STAKE_USD,
        "thresholds": {
            "max_realistic_no_ask": MAX_REALISTIC_NO_ASK,
            "max_abs_ask_slippage": MAX_ABS_ASK_SLIPPAGE,
        },
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "quote_capture_json": str(quote_capture_json),
            "raw_closeout_json": str(raw_closeout_json),
        },
        "policy": {
            "diagnostic_only": True,
            "money_lane_counter_changed": False,
            "treat_as_live_permission": False,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Realistic Fill Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only realistic-fill audit**. No live, no Telegram, no orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Proven direction + fill: **{summary.get('proven_direction_and_fill_rows')}**",
        f"- Fill plausible, waiting truth: **{summary.get('fill_plausible_wait_truth_rows')}**",
        f"- Direction win but fill unproven: **{summary.get('direction_win_fill_unproven_rows')}**",
        f"- By evidence: `{summary.get('by_evidence_status')}`",
        f"- By fill: `{summary.get('by_fill_status')}`",
        f"- Unproven win repair lanes: `{summary.get('unproven_win_repair_lanes')}`",
        f"- Historical no-book unrecoverable / active full-book capture: **{summary.get('historical_no_book_unrecoverable_rows')}/{summary.get('active_capture_full_book_rows')}**",
        f"- Historical no-depth unrecoverable / active depth capture: **{summary.get('historical_no_depth_unrecoverable_rows')}/{summary.get('active_capture_no_depth_rows')}**",
        f"- Historical reprice / active pre-reprice capture: **{summary.get('historical_repriced_unrecoverable_rows')}/{summary.get('active_capture_before_reprice_rows')}**",
        f"- Historical thin depth / active thin depth: **{summary.get('historical_thin_depth_unrecoverable_rows')}/{summary.get('active_thin_depth_rows')}**",
        "",
        "| Evidence | Fill | Repair | Direction | ICAO | Date | Bucket | Entry NO | Best NO | Depth | Reason |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('evidence_status')} | {row.get('fill_status')} | {row.get('repair_lane')} | {row.get('direction_status')} | "
            f"`{row.get('icao')}` | {row.get('local_date')} | {row.get('strategy_bucket')} | "
            f"{row.get('entry_no_price')} | {row.get('best_no_ask')} | {row.get('no_depth_usd')} | {row.get('fill_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_realistic_fill_board(
    *,
    quote_capture_json: Path = QUOTE_CAPTURE_JSON,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(quote_capture_json=quote_capture_json, raw_closeout_json=raw_closeout_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weather_market_inertia_realistic_fill_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_realistic_fill_board "
        f"rows={summary.get('rows')} proven={summary.get('proven_direction_and_fill_rows')} "
        f"wait_truth={summary.get('fill_plausible_wait_truth_rows')} "
        f"win_unproven={summary.get('direction_win_fill_unproven_rows')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
