#!/usr/bin/env python3
from __future__ import annotations

"""Build the Seoul/RKSI closeout shadow journal from local evidence.

This is report-only evidence plumbing. It joins settled Polymarket research
rows with the local RKSI IEM daily max archive. It does not fetch network data,
change live alerts, execution, thresholds, or trading permissions.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR
from scripts.build_busan_readiness import bucket_label_mode, bucket_matches_label, read_csv, safe_float, settlement_bucket
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "seoul" / "seoul_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "seoul_shadow_journal.csv"
JOURNAL_REPORT_PATH = ANALYSIS_DIR / "seoul_shadow_journal.md"
MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
DAILY_PATH = ANALYSIS_DIR / "RKSI_daily_max_series.csv"

CITY = "Seoul"
ICAO = "RKSI"
SETTLEMENT_SOURCE = "IEM_ASOS_METAR_RKSI_DAILY_MAX"

JOURNAL_FIELDS = [
    "local_date",
    "city",
    "station",
    "journal_phase",
    "trade_permission",
    "settlement_source",
    "market_winning_bucket",
    "winning_label_mode",
    "winning_slug",
    "winning_position",
    "iem_rksi_max_c",
    "iem_rksi_bucket",
    "iem_rksi_observation_count",
    "market_matches_iem_rksi",
    "closeout_status",
    "forecast_snapshot_status",
    "live_snapshot_status",
    "market_snapshot_status",
    "manual_review_status",
    "endpoint_url_redacted",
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


def format_float(value: Any, digits: int = 1) -> str:
    number = safe_float(value)
    return "" if number is None else f"{number:.{digits}f}"


def format_int(value: Any) -> str:
    number = safe_float(value)
    return "" if number is None else str(int(number))


def truth_value(value: Any) -> str:
    return "" if value is None else str(bool(value)).lower()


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


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=JOURNAL_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in JOURNAL_FIELDS})


def market_rows_by_date() -> Dict[str, Dict[str, Any]]:
    rows: Dict[str, Dict[str, Any]] = {}
    for row in read_jsonl(MARKET_RESEARCH_PATH):
        city = str(row.get("city") or row.get("raw_city") or "")
        local_date = str(row.get("contract_date_iso") or "")
        if city.lower() != CITY.lower() or not local_date:
            continue
        if row.get("winning_bucket"):
            rows[local_date] = row
    return rows


def daily_rows_by_date() -> Dict[str, Dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(DAILY_PATH) if row.get("local_date")}


def build_journal_entry(
    local_date: str,
    *,
    market: Dict[str, Any],
    daily: Dict[str, str],
    updated_at_utc: str,
) -> Dict[str, Any]:
    winning_label = str(market.get("winning_bucket") or "")
    iem_max = safe_float(daily.get("daily_max_c"))
    iem_bucket = settlement_bucket(iem_max)
    market_iem_match = bucket_matches_label(winning_label, safe_float(iem_bucket))
    if market_iem_match is True:
        closeout_status = "matched_iem_market"
    elif iem_bucket is None:
        closeout_status = "missing_iem_closeout"
    else:
        closeout_status = "closeout_mismatch_review"
    return {
        "local_date": local_date,
        "city": CITY,
        "station": ICAO,
        "journal_phase": "backfilled_closeout_seed",
        "trade_permission": "shadow_only",
        "settlement_source": SETTLEMENT_SOURCE,
        "market_winning_bucket": winning_label,
        "winning_label_mode": bucket_label_mode(winning_label),
        "winning_slug": market.get("winning_slug", ""),
        "winning_position": market.get("winning_position", ""),
        "iem_rksi_max_c": format_float(iem_max),
        "iem_rksi_bucket": format_int(iem_bucket),
        "iem_rksi_observation_count": daily.get("observation_count", ""),
        "market_matches_iem_rksi": truth_value(market_iem_match),
        "closeout_status": closeout_status,
        "forecast_snapshot_status": "missing_forward_runtime_snapshot",
        "live_snapshot_status": "missing_forward_runtime_snapshot",
        "market_snapshot_status": "settled_market_backfill",
        "manual_review_status": "not_reviewed",
        "endpoint_url_redacted": "local://reports/analysis/RKSI_daily_max_series.csv",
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
            if previous_value not in {None, ""} and entry.get(field) in {
                None,
                "",
                "missing_forward_runtime_snapshot",
                "not_reviewed",
                "settled_market_backfill",
            }:
                merged[field] = previous_value
        by_date[local_date] = merged
    return [by_date[local_date] for local_date in sorted(by_date)]


def bool_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def summarize_journal(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    iem_matches, iem_sample, iem_rate = bool_rate(rows, "market_matches_iem_rksi")
    forward_rows = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    mismatch_rows = [row for row in rows if str(row.get("closeout_status") or "").endswith("review")]
    if iem_sample >= 30 and iem_rate >= 0.95 and len(forward_rows) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif iem_sample >= 30 and iem_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif iem_sample:
        status = "COLLECTING_REVIEW_REQUIRED"
    else:
        status = "MISSING"
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_iem_matches": iem_matches,
        "market_iem_sample": iem_sample,
        "market_iem_match_rate": iem_rate,
        "forward_snapshot_entries": len(forward_rows),
        "mismatch_count": len(mismatch_rows),
        "mismatch_dates": [str(row.get("local_date") or "") for row in mismatch_rows[:12]],
    }


def render_report(summary: Dict[str, Any], *, dates_updated: Sequence[str]) -> str:
    return "\n".join(
        [
            "# Seoul Shadow Journal",
            "",
            "Scope: RKSI shadow-only closeout proof from local Polymarket research rows and IEM daily max archive.",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Status: `{summary.get('status', 'MISSING')}`.",
            f"- Entries: `{summary.get('entries', 0)}` from `{summary.get('first_date', '')}` to `{summary.get('latest_date', '')}`.",
            f"- Market vs RKSI IEM matches: `{summary.get('market_iem_matches', 0)}/{summary.get('market_iem_sample', 0)}` (`{summary.get('market_iem_match_rate', 0)}`).",
            f"- Forward runtime entries: `{summary.get('forward_snapshot_entries', 0)}`.",
            f"- Mismatches requiring review: `{summary.get('mismatch_count', 0)}`.",
            f"- Dates updated this run: `{', '.join(dates_updated) or 'none'}`.",
            "",
            "Decision:",
            "",
            "- This journal only seeds closeout proof; Seoul remains shadow-only until forward runtime evidence is thick enough.",
            "- No alerts, execution, thresholds, or trading permissions were changed.",
            "",
        ]
    )


def build_rows(*, since_date: str = "", limit: int | None = None) -> List[Dict[str, Any]]:
    markets = market_rows_by_date()
    daily = daily_rows_by_date()
    dates = [date for date in sorted(markets) if (not since_date or date >= since_date) and date in daily]
    if limit is not None:
        dates = dates[:limit]
    updated_at_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [
        build_journal_entry(local_date, market=markets[local_date], daily=daily[local_date], updated_at_utc=updated_at_utc)
        for local_date in dates
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Seoul/RKSI shadow closeout journal.")
    parser.add_argument("--since-date", default="", help="Only include market dates on or after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=None, help="Optional maximum number of market days.")
    parser.add_argument("--json", action="store_true", help="Print summary as JSON.")
    args = parser.parse_args()

    existing = read_jsonl(JOURNAL_JSONL_PATH)
    incoming = build_rows(since_date=args.since_date, limit=args.limit)
    merged = merge_entries(existing, incoming)
    merged, runtime_summary = apply_runtime_forward_snapshots_to_rows(
        merged,
        station=ICAO,
        city=CITY,
        fields=JOURNAL_FIELDS,
        settlement_source=SETTLEMENT_SOURCE,
    )
    write_jsonl(JOURNAL_JSONL_PATH, merged)
    write_csv(JOURNAL_CSV_PATH, merged)
    summary = summarize_journal(merged)
    JOURNAL_REPORT_PATH.write_text(render_report(summary, dates_updated=runtime_summary.get("changed_dates") or []), encoding="utf-8")
    if args.json:
        print(json.dumps({"summary": summary, "runtime": runtime_summary}, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"jsonl: {JOURNAL_JSONL_PATH}")
        print(f"csv: {JOURNAL_CSV_PATH}")
        print(f"report: {JOURNAL_REPORT_PATH}")
        print(f"status: {summary['status']} entries={summary['entries']} iem={summary['market_iem_matches']}/{summary['market_iem_sample']} forward={summary['forward_snapshot_entries']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
