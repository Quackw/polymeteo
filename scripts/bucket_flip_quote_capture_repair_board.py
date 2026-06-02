#!/usr/bin/env python3
"""Explain bucket-flip quote-capture gaps by exact market key.

Read-only. This is a repair board for the strongest YES helicopter strategy:
bucket_flip_printed_YES. It turns generic pending_quote_missing rows into a
concrete queue: which city/date/bucket/side is missing, whether the active
topology/cache can see the market, and whether the row is fresh enough to
matter for live quote-capture repair.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
QUOTE_SNAPSHOTS_JSONL = data_file("thermal_core_bucket_flip_quote_snapshots.jsonl")
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "bucket_flip_quote_capture_repair_board.json"
OUTPUT_MD = ANALYSIS_DIR / "bucket_flip_quote_capture_repair_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "bucket_flip_quote_capture_repair_board.csv"

FOCUS_STRATEGY = "bucket_flip_printed_YES"
FRESH_HOURS = 36.0


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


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


def read_jsonl_matching_keys(
    path: Path,
    wanted_keys: set[tuple[str, str, str, str]],
) -> list[Mapping[str, Any]]:
    if not path.exists() or not wanted_keys:
        return []
    out: list[Mapping[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, Mapping):
                continue
            key = quote_key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
            if key in wanted_keys:
                out.append(row)
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def bucket_key(value: Any) -> str:
    parsed = safe_float(value)
    return "" if parsed is None else str(int(round(parsed)))


def quote_key(icao: Any, local_date: Any, side: Any, bucket: Any) -> tuple[str, str, str, str]:
    return (
        str(icao or "").upper(),
        str(local_date or ""),
        str(side or "").upper(),
        bucket_key(bucket),
    )


def key_text(key: tuple[str, str, str, str]) -> str:
    return "|".join(key)


def opposite_side(side: Any) -> str:
    side_text = str(side or "").upper()
    return "NO" if side_text == "YES" else "YES" if side_text == "NO" else ""


def index_rows_by_key(data: list[Mapping[str, Any]]) -> dict[tuple[str, str, str, str], list[Mapping[str, Any]]]:
    index: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in data:
        key = quote_key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
        if all(key):
            index[key].append(row)
    return dict(index)


def topology_indexes(topology_payload: Mapping[str, Any]) -> tuple[set[tuple[str, str]], set[tuple[str, str, str]]]:
    event_keys: set[tuple[str, str]] = set()
    bucket_keys: set[tuple[str, str, str]] = set()
    for event in rows(topology_payload):
        icao = str(event.get("icao") or "").upper()
        local_date = str(event.get("local_date") or "")
        if not icao or not local_date:
            continue
        event_keys.add((icao, local_date))
        for child in event.get("child_markets") or []:
            if not isinstance(child, Mapping):
                continue
            bucket = bucket_key(child.get("bucket_c") or child.get("label") or child.get("raw_title") or child.get("question"))
            if bucket:
                bucket_keys.add((icao, local_date, bucket))
    return event_keys, bucket_keys


def age_hours(row: Mapping[str, Any], generated_dt: datetime) -> float | None:
    created = parse_dt(row.get("timestamp_utc"))
    if created is None:
        return None
    return round((generated_dt - created).total_seconds() / 3600.0, 2)


def parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def classify_cause(
    row: Mapping[str, Any],
    *,
    generated_dt: datetime,
    snapshot_index: Mapping[tuple[str, str, str, str], list[Mapping[str, Any]]],
    cache_index: Mapping[tuple[str, str, str, str], list[Mapping[str, Any]]],
    topology_events: set[tuple[str, str]],
    topology_buckets: set[tuple[str, str, str]],
) -> tuple[str, str, bool]:
    key = quote_key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
    opposite_key = quote_key(row.get("icao"), row.get("local_date"), opposite_side(row.get("side")), row.get("bucket_c"))
    event_key = (key[0], key[1])
    bucket_event_key = (key[0], key[1], key[3])
    age = age_hours(row, generated_dt)
    is_fresh = age is not None and age <= FRESH_HOURS
    local_day = parse_date(key[1])

    if not is_fresh:
        return "legacy_missing_quote", f"older than {FRESH_HOURS:.0f}h; quarantine or historical backfill", False
    if local_day is not None and local_day < generated_dt.date():
        return (
            "recent_expired_market_backfill_or_quarantine",
            "recent market is no longer active; use closeout backfill or quarantine, not live-capture repair",
            False,
        )
    if snapshot_index.get(key):
        return "snapshot_exists_but_not_after_plan", "quote exists in history, but not in usable sequence after plan timestamp", True
    if cache_index.get(key):
        return "exit_monitor_snapshot_lag", "current cache has exact key; monitor snapshot/match needs refresh", True
    if cache_index.get(opposite_key):
        return "side_missing_but_opposite_exists", "same bucket exists for opposite side only", True
    if bucket_event_key in topology_buckets:
        return "topology_bucket_exists_but_price_missing", "market bucket exists in topology but usable side price is missing", True
    if event_key in topology_events:
        return "bucket_not_in_active_topology", "event is active, but this bucket is not in active child markets", True
    return "market_not_in_active_topology", "event/date not visible in active topology now", True


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    generated_dt = parse_dt(generated) or now_dt()
    missing_rows = [
        row
        for row in rows(read_json(EXIT_MONITOR_JSON))
        if row.get("strategy") == FOCUS_STRATEGY and row.get("exit_status") == "pending_quote_missing"
    ]
    wanted_keys = {
        quote_key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
        for row in missing_rows
    }
    wanted_keys |= {
        quote_key(row.get("icao"), row.get("local_date"), opposite_side(row.get("side")), row.get("bucket_c"))
        for row in missing_rows
    }
    wanted_keys = {key for key in wanted_keys if all(key)}
    snapshots = read_jsonl_matching_keys(QUOTE_SNAPSHOTS_JSONL, wanted_keys)
    cache_rows = rows(read_json(CONNECTION_QUOTE_CACHE_JSON))
    topology_payload = read_json(TOPOLOGY_JSON)
    topology_events, topology_buckets = topology_indexes(topology_payload)
    snapshot_index = index_rows_by_key(snapshots)
    cache_index = index_rows_by_key(cache_rows)

    grouped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in missing_rows:
        key = quote_key(row.get("icao"), row.get("local_date"), row.get("side"), row.get("bucket_c"))
        if not all(key):
            continue
        cause, action_detail, money_relevant = classify_cause(
            row,
            generated_dt=generated_dt,
            snapshot_index=snapshot_index,
            cache_index=cache_index,
            topology_events=topology_events,
            topology_buckets=topology_buckets,
        )
        age = age_hours(row, generated_dt)
        group = grouped.setdefault(
            key,
            {
                "quote_key": key_text(key),
                "icao": key[0],
                "city": row.get("city"),
                "local_date": key[1],
                "side": key[2],
                "bucket": key[3],
                "market_unit": row.get("market_unit"),
                "missing_rows": 0,
                "fresh_missing_rows": 0,
                "legacy_missing_rows": 0,
                "min_entry_price": safe_float(row.get("entry_price")),
                "max_entry_price": safe_float(row.get("entry_price")),
                "newest_plan_age_hours": age,
                "oldest_plan_age_hours": age,
                "cause": cause,
                "repair_action": action_detail,
                "money_relevant_repair": money_relevant,
            },
        )
        group["missing_rows"] += 1
        if money_relevant:
            group["fresh_missing_rows"] += 1
        else:
            group["legacy_missing_rows"] += 1
        entry = safe_float(row.get("entry_price"))
        if entry is not None:
            current_min = safe_float(group.get("min_entry_price"), entry)
            current_max = safe_float(group.get("max_entry_price"), entry)
            group["min_entry_price"] = min(current_min, entry) if current_min is not None else entry
            group["max_entry_price"] = max(current_max, entry) if current_max is not None else entry
        if age is not None:
            newest = safe_float(group.get("newest_plan_age_hours"), age)
            oldest = safe_float(group.get("oldest_plan_age_hours"), age)
            group["newest_plan_age_hours"] = min(newest, age) if newest is not None else age
            group["oldest_plan_age_hours"] = max(oldest, age) if oldest is not None else age

    out_rows = list(grouped.values())
    out_rows.sort(
        key=lambda row: (
            0 if row.get("money_relevant_repair") else 1,
            -int(row.get("fresh_missing_rows") or 0),
            safe_float(row.get("newest_plan_age_hours"), 999999.0) or 999999.0,
            str(row.get("quote_key") or ""),
        )
    )
    by_cause = Counter(str(row.get("cause") or "unknown") for row in out_rows)
    fresh_by_icao = Counter()
    for row in out_rows:
        if row.get("money_relevant_repair"):
            fresh_by_icao[str(row.get("icao"))] += int(row.get("fresh_missing_rows") or 0)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "bucket_flip_quote_capture_repair_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "focus_strategy": FOCUS_STRATEGY,
        "summary": {
            "missing_rows": len(missing_rows),
            "missing_keys": len(out_rows),
            "fresh_missing_rows": sum(int(row.get("fresh_missing_rows") or 0) for row in out_rows),
            "legacy_missing_rows": sum(int(row.get("legacy_missing_rows") or 0) for row in out_rows),
            "money_relevant_keys": sum(1 for row in out_rows if row.get("money_relevant_repair")),
            "by_cause": dict(by_cause),
            "top_fresh_icaos": dict(fresh_by_icao.most_common(8)),
            "top_repairs": [
                {
                    "quote_key": row.get("quote_key"),
                    "city": row.get("city"),
                    "fresh_missing_rows": row.get("fresh_missing_rows"),
                    "cause": row.get("cause"),
                    "repair_action": row.get("repair_action"),
                }
                for row in out_rows[:8]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "exit_monitor": str(EXIT_MONITOR_JSON),
            "quote_snapshots": str(QUOTE_SNAPSHOTS_JSONL),
            "connection_quote_cache": str(CONNECTION_QUOTE_CACHE_JSON),
            "topology": str(TOPOLOGY_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Bucket Flip Quote Capture Repair Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"Focus strategy: **{payload.get('focus_strategy')}**",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Missing rows: **{s.get('missing_rows')}**",
        f"- Missing keys: **{s.get('missing_keys')}**",
        f"- Fresh missing rows: **{s.get('fresh_missing_rows')}**",
        f"- Legacy missing rows: **{s.get('legacy_missing_rows')}**",
        f"- Money-relevant keys: **{s.get('money_relevant_keys')}**",
        f"- By cause: `{s.get('by_cause')}`",
        f"- Top fresh ICAOs: `{s.get('top_fresh_icaos')}`",
        "",
        "| Key | City | Fresh | Legacy | Cause | Repair action |",
        "|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {key} | {city} | {fresh} | {legacy} | {cause} | {action} |".format(
                key=row.get("quote_key"),
                city=row.get("city") or row.get("icao"),
                fresh=row.get("fresh_missing_rows"),
                legacy=row.get("legacy_missing_rows"),
                cause=row.get("cause"),
                action=row.get("repair_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "quote_key",
    "icao",
    "city",
    "local_date",
    "side",
    "bucket",
    "market_unit",
    "missing_rows",
    "fresh_missing_rows",
    "legacy_missing_rows",
    "min_entry_price",
    "max_entry_price",
    "newest_plan_age_hours",
    "oldest_plan_age_hours",
    "cause",
    "repair_action",
    "money_relevant_repair",
]


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path, output_csv: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_bucket_flip_quote_capture_repair_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_bucket_flip_quote_capture_repair_board()
    s = payload["summary"]
    print(
        "bucket_flip_quote_capture_repair_board "
        f"missing_rows={s['missing_rows']} "
        f"fresh_missing={s['fresh_missing_rows']} "
        f"money_keys={s['money_relevant_keys']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
