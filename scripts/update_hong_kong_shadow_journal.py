#!/usr/bin/env python3
from __future__ import annotations

"""Build Hong Kong HKO closeout shadow journal.

This journal joins settled Polymarket buckets to the HKO Daily Extract
settlement series and HKA airport comparator. It is evidence-only.
"""

import argparse
import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
HKO_DAILY_PATH = ANALYSIS_DIR / "HKO_daily_max_series.csv"
HKA_DAILY_PATH = ANALYSIS_DIR / "HKA_daily_max_series.csv"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "hong_kong" / "hong_kong_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "hong_kong_shadow_journal.csv"
JOURNAL_REPORT_PATH = ANALYSIS_DIR / "hong_kong_shadow_journal.md"

CITY = "Hong Kong"
STATION = "HKO"
SETTLEMENT_SOURCE = "HKO_DAILY_EXTRACT_ABSOLUTE_DAILY_MAX"

JOURNAL_FIELDS = [
    "local_date",
    "city",
    "station",
    "journal_phase",
    "trade_permission",
    "settlement_source",
    "market_source_hints",
    "market_winning_bucket",
    "winning_label_mode",
    "winning_slug",
    "winning_position",
    "hko_daily_extract_max_c",
    "hko_bucket",
    "hko_data_status",
    "hka_airport_max_c",
    "hka_bucket",
    "delta_hko_minus_hka_c",
    "market_matches_hko_daily_extract",
    "market_matches_hka_airport",
    "hko_matches_hka_airport",
    "closeout_status",
    "forecast_snapshot_status",
    "live_snapshot_status",
    "market_snapshot_status",
    "manual_review_status",
    "updated_at_utc",
    "operator_notes",
]

PRESERVE_ON_MERGE = {
    "forecast_snapshot_status",
    "live_snapshot_status",
    "market_snapshot_status",
    "manual_review_status",
    "operator_notes",
}


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null"}:
        return None
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def settlement_bucket(temp_c: Optional[float]) -> Optional[int]:
    if temp_c is None:
        return None
    return int(math.floor(float(temp_c)))


def bucket_from_label(label: Any) -> Optional[int]:
    digits = ""
    for char in str(label or ""):
        if char == "-" or char.isdigit():
            digits += char
        elif digits:
            break
    try:
        return int(digits)
    except ValueError:
        return None


def bucket_label_mode(label: Any) -> str:
    text = str(label or "").lower()
    if "or higher" in text:
        return "or_higher"
    if "or below" in text:
        return "or_below"
    return "exact"


def bucket_matches_label(label: Any, source_bucket: Optional[float]) -> Optional[bool]:
    market_bucket = bucket_from_label(label)
    if market_bucket is None or source_bucket is None:
        return None
    source_int = int(source_bucket)
    mode = bucket_label_mode(label)
    if mode == "or_higher":
        return source_int >= market_bucket
    if mode == "or_below":
        return source_int <= market_bucket
    return source_int == market_bucket


def truth_value(value: Optional[bool]) -> str:
    return "" if value is None else str(bool(value)).lower()


def format_float(value: Any, digits: int = 1) -> str:
    number = safe_float(value)
    return "" if number is None else f"{number:.{digits}f}"


def format_int(value: Any) -> str:
    number = safe_float(value)
    return "" if number is None else str(int(number))


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def write_jsonl(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=JOURNAL_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in JOURNAL_FIELDS})


def market_rows_by_date() -> Dict[str, Dict[str, Any]]:
    return {
        str(row.get("contract_date_iso") or ""): row
        for row in read_jsonl(MARKET_RESEARCH_PATH)
        if str(row.get("city") or row.get("raw_city") or "") == CITY and row.get("contract_date_iso")
    }


def csv_rows_by_date(path: Path) -> Dict[str, Dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(path) if row.get("local_date")}


def selected_market_dates(*, since_date: str = "", limit: Optional[int] = None) -> List[str]:
    dates = [
        local_date
        for local_date, row in market_rows_by_date().items()
        if local_date and row.get("winning_bucket") and (not since_date or local_date >= since_date)
    ]
    dates = sorted(set(dates))
    return dates[:limit] if limit is not None else dates


def build_journal_entry(local_date: str, *, updated_at_utc: str) -> Dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    hko = csv_rows_by_date(HKO_DAILY_PATH).get(local_date) or {}
    hka = csv_rows_by_date(HKA_DAILY_PATH).get(local_date) or {}

    winning_label = str(market.get("winning_bucket") or "")
    source_hints = [str(item) for item in market.get("source_hints") or []]
    is_hko_market_source = "hko_daily_extract" in source_hints or "absolute_daily_max" in source_hints
    hko_max = safe_float(hko.get("daily_max_c"))
    hka_max = safe_float(hka.get("daily_max_c"))
    hko_bucket = settlement_bucket(hko_max)
    hka_bucket = settlement_bucket(hka_max)
    delta = None if hko_max is None or hka_max is None else round(hko_max - hka_max, 1)
    market_hko_match = bucket_matches_label(winning_label, safe_float(hko_bucket)) if is_hko_market_source else None
    market_hka_match = bucket_matches_label(winning_label, safe_float(hka_bucket)) if is_hko_market_source else None
    hko_hka_match = None if hko_bucket is None or hka_bucket is None else int(hko_bucket) == int(hka_bucket)

    if not is_hko_market_source:
        closeout_status = "legacy_non_hko_source"
    elif market_hko_match is True:
        closeout_status = "matched_hko_market"
    elif hko_bucket is None:
        closeout_status = "missing_hko_closeout"
    else:
        closeout_status = "closeout_mismatch_review"

    return {
        "local_date": local_date,
        "city": CITY,
        "station": STATION,
        "journal_phase": "backfilled_closeout_seed",
        "trade_permission": "shadow_only",
        "settlement_source": SETTLEMENT_SOURCE,
        "market_source_hints": "|".join(source_hints),
        "market_winning_bucket": winning_label,
        "winning_label_mode": bucket_label_mode(winning_label),
        "winning_slug": market.get("winning_slug", ""),
        "winning_position": market.get("winning_position", ""),
        "hko_daily_extract_max_c": format_float(hko_max),
        "hko_bucket": format_int(hko_bucket),
        "hko_data_status": hko.get("data_status", ""),
        "hka_airport_max_c": format_float(hka_max),
        "hka_bucket": format_int(hka_bucket),
        "delta_hko_minus_hka_c": "" if delta is None else f"{delta:.1f}",
        "market_matches_hko_daily_extract": truth_value(market_hko_match),
        "market_matches_hka_airport": truth_value(market_hka_match),
        "hko_matches_hka_airport": truth_value(hko_hka_match),
        "closeout_status": closeout_status,
        "forecast_snapshot_status": "missing_forward_runtime_snapshot",
        "live_snapshot_status": "missing_forward_runtime_snapshot",
        "market_snapshot_status": "settled_market_backfill",
        "manual_review_status": "not_reviewed",
        "updated_at_utc": updated_at_utc,
        "operator_notes": "",
    }


def merge_entries(existing: Sequence[Dict[str, Any]], incoming: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_date = {str(row.get("local_date") or ""): dict(row) for row in existing if row.get("local_date")}
    for entry in incoming:
        local_date = str(entry.get("local_date") or "")
        if not local_date:
            continue
        previous = by_date.get(local_date, {})
        merged = dict(entry)
        for field in PRESERVE_ON_MERGE:
            previous_value = previous.get(field)
            if previous_value not in {None, ""} and entry.get(field) in {None, "", "missing_forward_runtime_snapshot", "not_reviewed", "settled_market_backfill"}:
                merged[field] = previous_value
        by_date[local_date] = merged
    return [by_date[local_date] for local_date in sorted(by_date)]


def bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def summarize_journal(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    hko_matches, hko_sample, hko_rate = bool_rate(rows, "market_matches_hko_daily_extract")
    hka_matches, hka_sample, hka_rate = bool_rate(rows, "market_matches_hka_airport")
    hko_hka_matches, hko_hka_sample, hko_hka_rate = bool_rate(rows, "hko_matches_hka_airport")
    forward_rows = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    mismatch_rows = [row for row in rows if str(row.get("closeout_status") or "").endswith("review")]
    if hko_sample >= 30 and hko_rate >= 0.95 and len(forward_rows) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif hko_sample >= 20 and hko_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif hko_sample:
        status = "COLLECTING_REVIEW_REQUIRED"
    else:
        status = "MISSING"
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_hko_matches": hko_matches,
        "market_hko_sample": hko_sample,
        "market_hko_match_rate": hko_rate,
        "market_hka_matches": hka_matches,
        "market_hka_sample": hka_sample,
        "market_hka_match_rate": hka_rate,
        "hko_hka_matches": hko_hka_matches,
        "hko_hka_sample": hko_hka_sample,
        "hko_hka_match_rate": hko_hka_rate,
        "forward_snapshot_entries": len(forward_rows),
        "mismatch_review_entries": len(mismatch_rows),
        "remaining_forward_days_to_review": max(0, 20 - len(forward_rows)),
    }


def render_report(summary: Dict[str, Any], *, dates_updated: Sequence[str]) -> str:
    return "\n".join(
        [
            "# Hong Kong Shadow Journal",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Status: `{summary['status']}`.",
            f"- Entries: `{summary['entries']}`; range `{summary['first_date']}` to `{summary['latest_date']}`.",
            f"- Updated dates this run: `{len(dates_updated)}`.",
            f"- Settlement source: `{SETTLEMENT_SOURCE}` for `HKO`.",
            f"- Market vs HKO Daily Extract: `{summary['market_hko_matches']}/{summary['market_hko_sample']}` = `{summary['market_hko_match_rate']}`.",
            f"- Market vs HKA airport: `{summary['market_hka_matches']}/{summary['market_hka_sample']}` = `{summary['market_hka_match_rate']}`.",
            f"- HKO vs HKA same bucket: `{summary['hko_hka_matches']}/{summary['hko_hka_sample']}` = `{summary['hko_hka_match_rate']}`.",
            f"- Forward runtime snapshots: `{summary['forward_snapshot_entries']}`; remaining before review floor: `{summary['remaining_forward_days_to_review']}`.",
            f"- Mismatch review entries: `{summary['mismatch_review_entries']}`.",
            "",
            "Decision:",
            "",
            "- HKO Daily Extract is the Hong Kong closeout-research source.",
            "- HKA/VHHH is support context only and should not drive settlement closeout.",
            "- This does not make Hong Kong trade-ready; it only seeds closeout truth and starts the forward evidence track.",
            "",
        ]
    )


def update_shadow_journal(*, since_date: str = "", limit: Optional[int] = None) -> Dict[str, Any]:
    dates = selected_market_dates(since_date=since_date, limit=limit)
    updated_at_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    incoming = [build_journal_entry(local_date, updated_at_utc=updated_at_utc) for local_date in dates]
    merged = merge_entries(read_jsonl(JOURNAL_JSONL_PATH), incoming)
    merged, _forward_sync = apply_runtime_forward_snapshots_to_rows(
        merged,
        station=STATION,
        city=CITY,
        fields=JOURNAL_FIELDS,
        settlement_source=SETTLEMENT_SOURCE,
        aliases=("HKA", "VHHH"),
    )
    summary = summarize_journal(merged)
    write_jsonl(JOURNAL_JSONL_PATH, merged)
    write_csv(JOURNAL_CSV_PATH, merged)
    JOURNAL_REPORT_PATH.write_text(render_report(summary, dates_updated=dates), encoding="utf-8")
    return {
        **summary,
        "updated_dates": len(dates),
        "jsonl": JOURNAL_JSONL_PATH,
        "csv": JOURNAL_CSV_PATH,
        "report": JOURNAL_REPORT_PATH,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update Hong Kong HKO closeout shadow journal.")
    parser.add_argument("--since-date", default="", help="Only update market dates on/after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=None)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = update_shadow_journal(since_date=args.since_date, limit=args.limit)
    print(
        "Hong Kong shadow journal OK: "
        f"entries={result['entries']} "
        f"updated={result['updated_dates']} "
        f"status={result['status']} "
        f"market_hko={result['market_hko_matches']}/{result['market_hko_sample']} "
        f"rate={result['market_hko_match_rate']}"
    )
    print(f"csv: {result['csv']}")
    print(f"report: {result['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
