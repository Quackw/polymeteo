#!/usr/bin/env python3
"""Execution-readiness audit for market-inertia raw-watch rows.

This board does not trade. It checks whether paper raw-watch evidence has the
minimum liquidity proof needed before anyone can treat it as real-money ready.
"""

from __future__ import annotations

import csv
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
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_execution_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_execution_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_execution_readiness_board.csv"

MAX_PRICE_DRIFT = 0.0025
MIN_NO_DEPTH_USD = 1.0

ACTIVE_REPAIR_LABELS = {
    "fast_radar_not_current_cheap_no_visible": "wait for a current CLOB best NO ask snapshot",
    "after_fact_timing_not_live_eligible": "capture earlier before the market move",
    "cancelled_signal_not_live_eligible": "capture before the pre-flip signal cancels",
    "live_no_ask_worse_than_paper_entry": "wait for a cheaper NO ask or reject the row",
    "missing_no_orderbook_depth": "capture NO depth with the quote snapshot",
    "missing_live_best_no_ask": "capture live best NO ask",
    "missing_no_token_id": "capture NO token id",
    "thin_no_orderbook_depth": "require deeper NO liquidity",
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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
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


def readiness_for(row: Mapping[str, Any], *, run_date: date) -> tuple[str, list[str]]:
    blockers: list[str] = []
    watch_status = str(row.get("watch_status") or "")
    is_fast_radar = watch_status == "fast_quote_radar_watch" or str(row.get("lane") or "") == "fast_quote_radar"
    entry = safe_float(row.get("entry_no_price"))
    best_no = safe_float(row.get("best_no_ask"))
    no_depth = safe_float(row.get("no_pool_size"))
    quote_capture_status = str(row.get("quote_capture_status") or "")
    if is_fast_radar and quote_capture_status and quote_capture_status != "cheap_no_visible":
        blockers.append("fast_radar_not_current_cheap_no_visible")
    missing_full_book = not row.get("no_token_id") and best_no is None and no_depth is None
    if missing_full_book and historical_local_date(row, run_date):
        blockers.append("historical_book_snapshot_unrecoverable")
    else:
        if not row.get("no_token_id"):
            blockers.append("missing_no_token_id")
        if best_no is None:
            blockers.append("missing_live_best_no_ask")
        if no_depth is None:
            if historical_local_date(row, run_date):
                blockers.append("historical_orderbook_depth_unrecoverable")
            else:
                blockers.append("missing_no_orderbook_depth")
    if no_depth is not None and no_depth < MIN_NO_DEPTH_USD:
        if historical_local_date(row, run_date):
            blockers.append("historical_thin_orderbook_depth_unrecoverable")
        else:
            blockers.append("thin_no_orderbook_depth")
    if entry is not None and best_no is not None and best_no > entry + MAX_PRICE_DRIFT:
        if historical_local_date(row, run_date):
            blockers.append("historical_live_no_ask_worse_than_entry")
        else:
            blockers.append("live_no_ask_worse_than_paper_entry")
    if not is_fast_radar and str(row.get("paper_permission") or "") == "paper_blocked_after_fact_market_moved":
        if historical_local_date(row, run_date):
            blockers.append("historical_after_fact_timing_not_live_eligible")
        else:
            blockers.append("after_fact_timing_not_live_eligible")
    if not is_fast_radar and str(row.get("preflip_signal_status") or "") == "cancelled":
        if historical_local_date(row, run_date):
            blockers.append("historical_cancelled_signal_not_live_eligible")
        else:
            blockers.append("cancelled_signal_not_live_eligible")
    if blockers:
        return "not_execution_ready", blockers
    return "execution_evidence_present", []


def build_rows(raw_payload: Mapping[str, Any], *, run_date: date) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(raw_payload):
        status, blockers = readiness_for(row, run_date=run_date)
        entry = safe_float(row.get("entry_no_price"))
        best_no = safe_float(row.get("best_no_ask"))
        out.append(
            {
                "execution_readiness": status,
                "execution_blockers": blockers,
                "raw_watch_case_key": row.get("raw_watch_case_key"),
                "closeout_status": row.get("closeout_status"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "truth_bucket": row.get("truth_bucket"),
                "entry_no_price": entry,
                "best_no_ask": best_no,
                "no_price_drift": round(best_no - entry, 6) if best_no is not None and entry is not None else None,
                "no_pool_size": safe_float(row.get("no_pool_size")),
                "no_token_id": row.get("no_token_id"),
                "event_url": row.get("event_url"),
                "liquidity_snapshot_status": row.get("liquidity_snapshot_status"),
                "liquidity_snapshot_at_utc": row.get("liquidity_snapshot_at_utc"),
                "paper_permission": row.get("paper_permission"),
                "timing_label": row.get("timing_label"),
                "preflip_signal_status": row.get("preflip_signal_status"),
                "watch_status": row.get("watch_status"),
                "lane": row.get("lane"),
                "fast_quote_radar_target_key": row.get("fast_quote_radar_target_key"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
            }
        )
    out.sort(key=lambda row: (str(row.get("execution_readiness")), str(row.get("icao")), str(row.get("local_date"))))
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    statuses = Counter(str(row.get("execution_readiness")) for row in out_rows)
    readiness_by_watch_status: Counter[str] = Counter()
    blocker_counts: Counter[str] = Counter()
    active_blocker_counts: Counter[str] = Counter()
    active_examples: list[dict[str, Any]] = []
    for row in out_rows:
        watch_status = str(row.get("watch_status") or row.get("lane") or "unknown")
        readiness_by_watch_status[f"{watch_status}:{row.get('execution_readiness')}"] += 1
        blockers = [str(blocker) for blocker in row.get("execution_blockers") or []]
        for blocker in blockers:
            blocker_counts[blocker] += 1
            if not blocker.startswith("historical_"):
                active_blocker_counts[blocker] += 1
        if blockers and any(not blocker.startswith("historical_") for blocker in blockers):
            active_examples.append(
                {
                    "icao": row.get("icao"),
                    "local_date": row.get("local_date"),
                    "entry_no_price": row.get("entry_no_price"),
                    "best_no_ask": row.get("best_no_ask"),
                    "no_pool_size": row.get("no_pool_size"),
                    "blockers": blockers,
                }
            )
    active_repair_queue = [
        {
            "blocker": blocker,
            "rows": count,
            "repair": ACTIVE_REPAIR_LABELS.get(blocker, "review active execution blocker"),
        }
        for blocker, count in active_blocker_counts.most_common()
    ]
    return {
        "rows": len(out_rows),
        "execution_evidence_present_rows": statuses["execution_evidence_present"],
        "not_execution_ready_rows": statuses["not_execution_ready"],
        "rows_with_no_token": sum(1 for row in out_rows if row.get("no_token_id")),
        "rows_with_live_best_no_ask": sum(1 for row in out_rows if safe_float(row.get("best_no_ask")) is not None),
        "rows_with_no_depth": sum(1 for row in out_rows if safe_float(row.get("no_pool_size")) is not None),
        "by_execution_readiness": dict(sorted(statuses.items())),
        "by_watch_status_readiness": dict(sorted(readiness_by_watch_status.items())),
        "top_execution_blockers": dict(blocker_counts.most_common(12)),
        "active_execution_repair_queue": active_repair_queue,
        "active_execution_repair_examples": active_examples[:8],
        "active_execution_blocker_rows": sum(
            1
            for row in out_rows
            if any(not str(blocker).startswith("historical_") for blocker in (row.get("execution_blockers") or []))
        ),
        "historical_only_not_ready_rows": sum(
            1
            for row in out_rows
            if row.get("execution_readiness") == "not_execution_ready"
            and all(str(blocker).startswith("historical_") for blocker in (row.get("execution_blockers") or []))
        ),
        "historical_book_snapshot_unrecoverable_rows": sum(
            1 for row in out_rows if "historical_book_snapshot_unrecoverable" in (row.get("execution_blockers") or [])
        ),
        "historical_orderbook_depth_unrecoverable_rows": sum(
            1 for row in out_rows if "historical_orderbook_depth_unrecoverable" in (row.get("execution_blockers") or [])
        ),
        "historical_live_no_ask_worse_than_entry_rows": sum(
            1 for row in out_rows if "historical_live_no_ask_worse_than_entry" in (row.get("execution_blockers") or [])
        ),
        "historical_thin_orderbook_depth_unrecoverable_rows": sum(
            1 for row in out_rows if "historical_thin_orderbook_depth_unrecoverable" in (row.get("execution_blockers") or [])
        ),
        "historical_after_fact_timing_not_live_eligible_rows": sum(
            1 for row in out_rows if "historical_after_fact_timing_not_live_eligible" in (row.get("execution_blockers") or [])
        ),
        "historical_cancelled_signal_not_live_eligible_rows": sum(
            1 for row in out_rows if "historical_cancelled_signal_not_live_eligible" in (row.get("execution_blockers") or [])
        ),
        "active_missing_full_book_rows": sum(
            1
            for row in out_rows
            if "missing_no_token_id" in (row.get("execution_blockers") or [])
            and "missing_live_best_no_ask" in (row.get("execution_blockers") or [])
            and "missing_no_orderbook_depth" in (row.get("execution_blockers") or [])
        ),
        "active_missing_no_depth_rows": sum(
            1 for row in out_rows if "missing_no_orderbook_depth" in (row.get("execution_blockers") or [])
        ),
        "active_live_no_ask_worse_than_entry_rows": sum(
            1 for row in out_rows if "live_no_ask_worse_than_paper_entry" in (row.get("execution_blockers") or [])
        ),
        "active_thin_no_depth_rows": sum(
            1 for row in out_rows if "thin_no_orderbook_depth" in (row.get("execution_blockers") or [])
        ),
        "active_after_fact_timing_not_live_eligible_rows": sum(
            1 for row in out_rows if "after_fact_timing_not_live_eligible" in (row.get("execution_blockers") or [])
        ),
        "active_cancelled_signal_not_live_eligible_rows": sum(
            1 for row in out_rows if "cancelled_signal_not_live_eligible" in (row.get("execution_blockers") or [])
        ),
        "next_action": "collect token/orderbook/depth proof before treating paper edge as real-money ready",
    }


def build_payload(
    *,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    out_rows = build_rows(read_json(raw_closeout_json), run_date=generated_date(generated))
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_execution_readiness_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "thresholds": {"max_price_drift": MAX_PRICE_DRIFT, "min_no_depth_usd": MIN_NO_DEPTH_USD},
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "orders_sent_by_this_board": 0,
            "real_money_ready_if_blocked": False,
        },
        "source_paths": {"raw_closeout_json": str(raw_closeout_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Execution Readiness",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only execution proof audit**. No orders, no live enablement.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Evidence present / not ready: **{s.get('execution_evidence_present_rows')}/{s.get('not_execution_ready_rows')}**",
        f"- Token / best NO / depth rows: **{s.get('rows_with_no_token')}/{s.get('rows_with_live_best_no_ask')}/{s.get('rows_with_no_depth')}**",
        f"- Top blockers: `{s.get('top_execution_blockers')}`",
        f"- Active blocker rows / historical-only not-ready rows: **{s.get('active_execution_blocker_rows')}/{s.get('historical_only_not_ready_rows')}**",
        f"- Active repair queue: `{s.get('active_execution_repair_queue')}`",
        f"- Active repair examples: `{s.get('active_execution_repair_examples')}`",
        f"- Historical unrecoverable / active full-book missing: **{s.get('historical_book_snapshot_unrecoverable_rows')}/{s.get('active_missing_full_book_rows')}**",
        f"- Historical depth unrecoverable / active depth missing: **{s.get('historical_orderbook_depth_unrecoverable_rows')}/{s.get('active_missing_no_depth_rows')}**",
        f"- Historical worse ask / active worse ask: **{s.get('historical_live_no_ask_worse_than_entry_rows')}/{s.get('active_live_no_ask_worse_than_entry_rows')}**",
        f"- Historical thin depth / active thin depth: **{s.get('historical_thin_orderbook_depth_unrecoverable_rows')}/{s.get('active_thin_no_depth_rows')}**",
        f"- Historical after-fact / active after-fact: **{s.get('historical_after_fact_timing_not_live_eligible_rows')}/{s.get('active_after_fact_timing_not_live_eligible_rows')}**",
        f"- Historical cancelled / active cancelled: **{s.get('historical_cancelled_signal_not_live_eligible_rows')}/{s.get('active_cancelled_signal_not_live_eligible_rows')}**",
        "",
        "| Status | ICAO | Date | Bucket | Entry NO | Best NO | NO depth | Blockers |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('execution_readiness')} | `{row.get('icao')}` | {row.get('local_date')} | "
                f"{row.get('strategy_bucket')} | {row.get('entry_no_price')} | {row.get('best_no_ask')} | "
                f"{row.get('no_pool_size')} | `{row.get('execution_blockers')}` |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "execution_readiness",
    "execution_blockers",
    "raw_watch_case_key",
    "closeout_status",
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "truth_bucket",
    "entry_no_price",
    "best_no_ask",
    "no_price_drift",
    "no_pool_size",
    "no_token_id",
    "event_url",
    "liquidity_snapshot_status",
    "liquidity_snapshot_at_utc",
    "paper_permission",
    "timing_label",
    "preflip_signal_status",
    "watch_status",
    "lane",
    "fast_quote_radar_target_key",
    "paper_pnl_usd",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_execution_readiness_board(
    *,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(raw_closeout_json=raw_closeout_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_execution_readiness_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_execution_readiness_board "
        f"rows={s.get('rows')} ready={s.get('execution_evidence_present_rows')} "
        f"not_ready={s.get('not_execution_ready_rows')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
