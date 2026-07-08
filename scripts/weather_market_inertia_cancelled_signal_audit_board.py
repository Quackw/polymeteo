#!/usr/bin/env python3
"""Cancelled-signal audit for market-inertia upper-NO rows.

This board keeps cancelled rows out of promotion, but makes the failure mode
visible: did we see price/book only after cancellation, or did the signal die
before the quote could be proven?
"""

from __future__ import annotations

import csv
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
from scripts.quant_intel.liquidity_universe import group_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
FAST_QUOTE_RADAR_JSON = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.json"
NO_ENTRY_JSON = ANALYSIS_DIR / "weather_brain_no_entry_pnl_frontier_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_cancelled_signal_audit_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_cancelled_signal_audit_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_cancelled_signal_audit_board.csv"

LOCAL_WATCH_START_HOUR = 8
LOCAL_WATCH_END_HOUR = 14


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


def kyiv_hour_for_local(hour: int, kyiv_offset_hours: Any) -> tuple[int, str]:
    try:
        offset = int(kyiv_offset_hours)
    except (TypeError, ValueError):
        offset = 0
    raw_hour = hour - offset
    day_shift = "same_kyiv_day"
    if raw_hour < 0:
        day_shift = "previous_kyiv_day"
    elif raw_hour >= 24:
        day_shift = "next_kyiv_day"
    return raw_hour % 24, day_shift


def watch_window_hint(icao: Any) -> dict[str, Any]:
    group_name, kyiv_offset = group_for_icao(str(icao or ""))
    start_hour, start_shift = kyiv_hour_for_local(LOCAL_WATCH_START_HOUR, kyiv_offset)
    end_hour, end_shift = kyiv_hour_for_local(LOCAL_WATCH_END_HOUR, kyiv_offset)
    return {
        "timezone_group": group_name,
        "kyiv_offset_hours": kyiv_offset,
        "recommended_local_watch_window": f"{LOCAL_WATCH_START_HOUR:02d}:00-{LOCAL_WATCH_END_HOUR:02d}:00 local",
        "recommended_kyiv_watch_window": f"{start_hour:02d}:00-{end_hour:02d}:00 Kyiv",
        "recommended_kyiv_watch_day_shift": start_shift if start_shift == end_shift else f"{start_shift}_to_{end_shift}",
    }


def base_row(row: Mapping[str, Any], *, source: str, audit_reason: str) -> dict[str, Any]:
    hint = watch_window_hint(row.get("icao"))
    return {
        "audit_source": source,
        "audit_reason": audit_reason,
        "icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": str(row.get("side") or "NO").upper(),
        "strategy_bucket": bucket_int(row.get("strategy_bucket") or row.get("bucket")),
        "weather_primary_bucket": bucket_int(row.get("weather_primary_bucket") or row.get("primary_bucket")),
        "entry_no_price": safe_float(row.get("entry_no_price") or row.get("seed_no_price")),
        "best_no_ask": safe_float(row.get("best_no_ask")),
        "no_pool_size": safe_float(row.get("no_pool_size")),
        "no_token_id": row.get("no_token_id"),
        "signal_status": row.get("preflip_signal_status") or row.get("seed_signal_status"),
        "timing_label": row.get("timing_label") or row.get("seed_timing_label") or row.get("paper_timing_label"),
        "paper_permission": row.get("paper_permission") or row.get("seed_paper_permission"),
        "watch_status": row.get("watch_status"),
        "lane": row.get("lane"),
        "radar_status": row.get("radar_status"),
        "quote_capture_status": row.get("quote_capture_status"),
        "snapshot_at_utc": row.get("snapshot_at_utc") or row.get("liquidity_snapshot_at_utc"),
        "has_book": bool(row.get("no_token_id")) and safe_float(row.get("best_no_ask")) is not None,
        "has_depth": safe_float(row.get("no_pool_size")) is not None,
        "read_only": True,
        **hint,
    }


def early_cancelled_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        status = str(row.get("watch_status") or "")
        signal = str(row.get("preflip_signal_status") or "")
        if status == "pre_cancelled_reprice_focus" or signal == "cancelled":
            out.append(base_row(row, source="early_watch", audit_reason="cancelled_visible_in_watch_surface"))
    return out


def radar_cancelled_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if str(row.get("seed_signal_status") or "") != "cancelled":
            continue
        audit_reason = "cheap_after_cancel" if str(row.get("radar_status") or "") == "cheap_no_visible" else "repriced_after_cancel"
        out.append(base_row(row, source="fast_quote_radar", audit_reason=audit_reason))
    return out


def no_entry_cancelled_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if str(row.get("frontier_blocker") or "") != "signal_cancelled_or_not_active":
            continue
        out.append(base_row(row, source="no_entry_frontier", audit_reason="frontier_signal_cancelled_or_not_active"))
    return out


def dedupe(rows_in: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for row in rows_in:
        key = "|".join(
            [
                str(row.get("audit_source") or ""),
                str(row.get("icao") or ""),
                str(row.get("local_date") or ""),
                str(row.get("strategy") or ""),
                str(row.get("strategy_bucket") or ""),
                str(row.get("audit_reason") or ""),
            ]
        )
        merged[key] = dict(row)
    out = list(merged.values())
    out.sort(
        key=lambda row: (
            str(row.get("recommended_kyiv_watch_window") or ""),
            str(row.get("icao") or ""),
            safe_float(row.get("entry_no_price"), 999.0) or 999.0,
        )
    )
    return out


def window_plan(out_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = {}
    for row in out_rows:
        key = (
            str(row.get("timezone_group") or "UNKNOWN"),
            str(row.get("recommended_kyiv_watch_window") or "unknown"),
            str(row.get("recommended_local_watch_window") or "unknown"),
            str(row.get("recommended_kyiv_watch_day_shift") or "unknown"),
        )
        grouped.setdefault(key, []).append(row)
    plan: list[dict[str, Any]] = []
    for (group_name, kyiv_window, local_window, day_shift), group_rows in grouped.items():
        ordered = sorted(
            group_rows,
            key=lambda row: (
                safe_float(row.get("entry_no_price"), 999.0) or 999.0,
                -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
                str(row.get("icao") or ""),
            ),
        )
        plan.append(
            {
                "timezone_group": group_name,
                "recommended_kyiv_watch_window": kyiv_window,
                "recommended_local_watch_window": local_window,
                "recommended_kyiv_watch_day_shift": day_shift,
                "rows": len(group_rows),
                "top_icaos": [str(row.get("icao")) for row in ordered[:8] if row.get("icao")],
                "book_rows": sum(1 for row in group_rows if row.get("has_book")),
                "depth_rows": sum(1 for row in group_rows if row.get("has_depth")),
                "min_no_price": safe_float(ordered[0].get("entry_no_price")) if ordered else None,
                "next_action": "run bounded read-only capture before this local window reaches signal cancellation",
            }
        )
    return sorted(
        plan,
        key=lambda item: (
            safe_float(item.get("min_no_price"), 999.0) or 999.0,
            -int(item.get("book_rows") or 0),
            str(item.get("timezone_group") or ""),
        ),
    )


def build_rows(
    *,
    early_watch_payload: Mapping[str, Any],
    fast_quote_radar_payload: Mapping[str, Any],
    no_entry_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    return dedupe(
        [
            *early_cancelled_rows(early_watch_payload),
            *radar_cancelled_rows(fast_quote_radar_payload),
            *no_entry_cancelled_rows(no_entry_payload),
        ]
    )


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    sources = Counter(str(row.get("audit_source")) for row in out_rows)
    reasons = Counter(str(row.get("audit_reason")) for row in out_rows)
    groups = Counter(str(row.get("timezone_group") or "UNKNOWN") for row in out_rows)
    return {
        "rows": len(out_rows),
        "book_rows": sum(1 for row in out_rows if row.get("has_book")),
        "depth_rows": sum(1 for row in out_rows if row.get("has_depth")),
        "cheap_or_book_after_cancel_rows": sum(
            1
            for row in out_rows
            if row.get("has_book") or str(row.get("audit_reason")) == "cheap_after_cancel"
        ),
        "by_source": dict(sorted(sources.items())),
        "by_reason": dict(reasons.most_common(12)),
        "by_timezone_group": dict(groups.most_common(12)),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(12)],
        "window_plan": window_plan(out_rows),
        "next_action": "audit cancellation timing before changing model thresholds",
    }


def build_payload(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    fast_quote_radar_json: Path = FAST_QUOTE_RADAR_JSON,
    no_entry_json: Path = NO_ENTRY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    out_rows = build_rows(
        early_watch_payload=read_json(early_watch_json),
        fast_quote_radar_payload=read_json(fast_quote_radar_json),
        no_entry_payload=read_json(no_entry_json),
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_cancelled_signal_audit_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "thresholds_changed_by_this_board": False,
        },
        "source_paths": {
            "early_watch_json": str(early_watch_json),
            "fast_quote_radar_json": str(fast_quote_radar_json),
            "no_entry_json": str(no_entry_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Cancelled Signal Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only cancelled-signal audit**. No promotion, no TG/live, no orders.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Book / depth rows: **{s.get('book_rows')}/{s.get('depth_rows')}**",
        f"- Cheap/book after cancel rows: **{s.get('cheap_or_book_after_cancel_rows')}**",
        f"- By reason: `{s.get('by_reason')}`",
        f"- By group: `{s.get('by_timezone_group')}`",
        f"- Window plan: `{s.get('window_plan')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Source | Reason | ICAO | Date | Bucket | NO | Best NO | Depth | Window |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('audit_source')} | {row.get('audit_reason')} | `{row.get('icao')}` | "
                f"{row.get('local_date')} | {row.get('strategy_bucket')} | {row.get('entry_no_price')} | "
                f"{row.get('best_no_ask')} | {row.get('no_pool_size')} | {row.get('recommended_kyiv_watch_window')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "audit_source",
    "audit_reason",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "entry_no_price",
    "best_no_ask",
    "no_pool_size",
    "no_token_id",
    "signal_status",
    "timing_label",
    "paper_permission",
    "watch_status",
    "lane",
    "radar_status",
    "quote_capture_status",
    "snapshot_at_utc",
    "has_book",
    "has_depth",
    "timezone_group",
    "recommended_kyiv_watch_window",
    "recommended_local_watch_window",
    "recommended_kyiv_watch_day_shift",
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


def run_weather_market_inertia_cancelled_signal_audit_board(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    fast_quote_radar_json: Path = FAST_QUOTE_RADAR_JSON,
    no_entry_json: Path = NO_ENTRY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        early_watch_json=early_watch_json,
        fast_quote_radar_json=fast_quote_radar_json,
        no_entry_json=no_entry_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_cancelled_signal_audit_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_cancelled_signal_audit_board "
        f"rows={s.get('rows')} book={s.get('book_rows')} depth={s.get('depth_rows')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
