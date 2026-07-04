#!/usr/bin/env python3
"""Find cheap upper-NO quotes that only appear after signal cancellation.

This board is diagnostic-only. It reads the fast quote radar history and makes
the late-cheap pattern explicit without promoting rows or touching gates.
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


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
FAST_QUOTE_RADAR_JSONL = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.jsonl"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_cheap_after_cancel_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_cheap_after_cancel_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_cheap_after_cancel_board.csv"

CHEAP_NO_MAX_PRICE = 0.02
RECENT_ROWS_LIMIT = 8000


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_jsonl(path: Path, *, max_lines: int = RECENT_ROWS_LIMIT) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return []
    for line in lines[-max_lines:]:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, Mapping):
            out.append(row)
    return out


def case_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            "NO",
            str(row.get("strategy_bucket") or "").strip(),
        ]
    )


def is_cheap(row: Mapping[str, Any]) -> bool:
    price = safe_float(row.get("entry_no_price") or row.get("best_no_ask"))
    return str(row.get("radar_status") or "") == "cheap_no_visible" or (
        price is not None and price <= CHEAP_NO_MAX_PRICE
    )


def row_price(row: Mapping[str, Any]) -> float | None:
    return safe_float(row.get("entry_no_price") or row.get("best_no_ask"))


def build_case_row(case_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any] | None:
    ordered = sorted(
        [row for row in case_rows if parse_dt(row.get("snapshot_at_utc")) is not None],
        key=lambda row: parse_dt(row.get("snapshot_at_utc")) or datetime.max.replace(tzinfo=timezone.utc),
    )
    if not ordered:
        return None
    cheap_rows = [row for row in ordered if is_cheap(row)]
    if not cheap_rows:
        return None
    first = ordered[0]
    first_cheap = cheap_rows[0]
    first_cheap_dt = parse_dt(first_cheap.get("snapshot_at_utc"))
    before_cheap = [
        row
        for row in ordered
        if first_cheap_dt is not None
        and parse_dt(row.get("snapshot_at_utc")) is not None
        and (parse_dt(row.get("snapshot_at_utc")) or first_cheap_dt) < first_cheap_dt
    ]
    first_signal = str(first.get("seed_signal_status") or "unknown")
    cheap_signal = str(first_cheap.get("seed_signal_status") or "unknown")
    pattern = "cheap_after_signal_cancelled" if cheap_signal == "cancelled" else "cheap_before_or_without_cancel"
    if before_cheap and all(str(row.get("seed_signal_status") or "") == "cancelled" for row in before_cheap):
        pattern = "cheap_after_already_cancelled_sequence"
    first_dt = parse_dt(first.get("snapshot_at_utc"))
    minutes_from_first_to_cheap = (
        round((first_cheap_dt - first_dt).total_seconds() / 60, 2)
        if first_dt is not None and first_cheap_dt is not None
        else None
    )
    min_price_before_cheap = min(
        (price for row in before_cheap if (price := row_price(row)) is not None),
        default=None,
    )
    max_depth_at_cheap = max(
        (safe_float(row.get("no_pool_size"), 0.0) or 0.0 for row in cheap_rows),
        default=0.0,
    )
    return {
        "pattern": pattern,
        "icao": str(first.get("icao") or "").strip().upper(),
        "local_date": first.get("local_date"),
        "strategy": first.get("strategy"),
        "strategy_bucket": first.get("strategy_bucket"),
        "weather_primary_bucket": first.get("weather_primary_bucket"),
        "snapshots": len(ordered),
        "first_snapshot_at_utc": first.get("snapshot_at_utc"),
        "first_snapshot_price": row_price(first),
        "first_snapshot_signal_status": first_signal,
        "first_snapshot_timing_label": first.get("seed_timing_label"),
        "first_cheap_at_utc": first_cheap.get("snapshot_at_utc"),
        "first_cheap_price": row_price(first_cheap),
        "first_cheap_signal_status": cheap_signal,
        "first_cheap_timing_label": first_cheap.get("seed_timing_label"),
        "minutes_from_first_to_cheap": minutes_from_first_to_cheap,
        "min_price_before_cheap": min_price_before_cheap,
        "cheap_snapshot_count": len(cheap_rows),
        "max_no_pool_size_at_cheap": max_depth_at_cheap,
        "target_sources": dict(Counter(str(row.get("radar_target_source") or "unknown") for row in ordered).most_common()),
        "next_action": (
            "audit signal cancellation versus late cheap repricing; keep read-only and do not promote"
            if "cancelled" in pattern
            else "track closeout before any promotion"
        ),
        "read_only": True,
    }


def build_rows(history_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in history_rows:
        if str(row.get("side") or "NO").upper() != "NO":
            continue
        key = case_key(row)
        if key.strip("|"):
            grouped.setdefault(key, []).append(row)
    out = [case for group in grouped.values() if (case := build_case_row(group)) is not None]
    out.sort(
        key=lambda row: (
            0 if str(row.get("pattern")) != "cheap_before_or_without_cancel" else 1,
            str(row.get("first_cheap_at_utc") or ""),
            str(row.get("icao") or ""),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]], history_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    patterns = Counter(str(row.get("pattern") or "unknown") for row in out_rows)
    cancelled_rows = [row for row in out_rows if "cancelled" in str(row.get("pattern") or "")]
    return {
        "history_rows_seen": len(history_rows),
        "rows": len(out_rows),
        "cheap_after_cancel_rows": len(cancelled_rows),
        "by_pattern": dict(patterns.most_common()),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in cancelled_rows).most_common(10)],
        "examples": [dict(row) for row in cancelled_rows[:8]],
        "next_action": "use cheap-after-cancel rows to repair timing/signal logic before any promotion",
    }


def build_payload(
    *,
    fast_quote_radar_jsonl: Path = FAST_QUOTE_RADAR_JSONL,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    history_rows = read_jsonl(fast_quote_radar_jsonl)
    out_rows = build_rows(history_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_cheap_after_cancel_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows, history_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {"fast_quote_radar_jsonl": str(fast_quote_radar_jsonl)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Cheap After Cancel Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only timing diagnostic**. No promotion, Telegram/live eligibility, risk changes, or orders.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Cheap-after-cancel rows: **{summary.get('cheap_after_cancel_rows')}**",
        f"- By pattern: `{summary.get('by_pattern')}`",
        f"- Top ICAOs: `{summary.get('top_icaos')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "| Pattern | ICAO | Date | Strategy | Bucket | First price | First cheap | Minutes | Cheap depth | Next action |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('pattern')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('strategy')} | {row.get('strategy_bucket')} | {row.get('first_snapshot_price')} | "
            f"{row.get('first_cheap_price')} | {row.get('minutes_from_first_to_cheap')} | "
            f"{row.get('max_no_pool_size_at_cheap')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "pattern",
    "icao",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "snapshots",
    "first_snapshot_at_utc",
    "first_snapshot_price",
    "first_snapshot_signal_status",
    "first_snapshot_timing_label",
    "first_cheap_at_utc",
    "first_cheap_price",
    "first_cheap_signal_status",
    "first_cheap_timing_label",
    "minutes_from_first_to_cheap",
    "min_price_before_cheap",
    "cheap_snapshot_count",
    "max_no_pool_size_at_cheap",
    "target_sources",
    "next_action",
    "read_only",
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


def run_weather_market_inertia_cheap_after_cancel_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_cheap_after_cancel_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_cheap_after_cancel_board "
        f"rows={summary.get('rows')} cheap_after_cancel={summary.get('cheap_after_cancel_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
