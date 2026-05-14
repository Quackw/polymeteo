#!/usr/bin/env python3
from __future__ import annotations

"""Build the Wellington/NZWN WU-web v1 closeout shadow journal.

This is report-only evidence plumbing. It does not change live alerts,
execution, thresholds, or trading permissions.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR
from scripts.build_wellington_readiness import safe_float, settlement_bucket
from scripts.probe_wellington_wu_web_settlement import (
    FetchFn,
    bucket_label_mode,
    bucket_matches_label,
    fetch_wu_web_history_payload,
    iem_rows_by_date,
    market_rows_by_date,
    redacted_wu_web_history_url,
    summarize_wu_web_payload,
    wu_v3_rows_by_date,
)
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "wellington" / "wellington_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "wellington_shadow_journal.csv"
JOURNAL_REPORT_PATH = ANALYSIS_DIR / "wellington_shadow_journal.md"

CITY = "Wellington"
ICAO = "NZWN"
SETTLEMENT_SOURCE = "WU_WEB_V1_AIRPORT_HISTORICAL"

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
    "wu_web_v1_max_c",
    "wu_web_v1_bucket",
    "wu_web_v1_observation_count",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "iem_nzwn_max_c",
    "iem_bucket",
    "wu_v3_daily_summary_c",
    "wu_v3_bucket",
    "market_matches_wu_web_v1",
    "wu_web_matches_iem",
    "market_matches_iem_nzwn",
    "market_matches_wu_v3_api",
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


def truth_value(value: Optional[bool]) -> str:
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


def selected_market_dates(*, since_date: str = "", limit: Optional[int] = None) -> List[str]:
    dates = [
        local_date
        for local_date, row in market_rows_by_date().items()
        if local_date and row.get("winning_bucket") and (not since_date or local_date >= since_date)
    ]
    dates = sorted(set(dates))
    return dates[:limit] if limit is not None else dates


def build_journal_entry(local_date: str, payload: Dict[str, Any], *, updated_at_utc: str) -> Dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    iem = iem_rows_by_date().get(local_date) or {}
    v3 = wu_v3_rows_by_date().get(local_date) or {}
    wu_web = summarize_wu_web_payload(payload, local_date)

    winning_label = str(market.get("winning_bucket") or "")
    web_bucket = safe_float(wu_web.get("wu_web_v1_bucket"))
    iem_bucket = settlement_bucket(safe_float(iem.get("daily_max_c")))
    v3_bucket = safe_float(v3.get("wu_bucket"))
    market_web_match = bucket_matches_label(winning_label, web_bucket)
    market_iem_match = bucket_matches_label(winning_label, safe_float(iem_bucket))
    market_v3_match = bucket_matches_label(winning_label, v3_bucket)
    web_iem_match = None if web_bucket is None or iem_bucket is None else int(web_bucket) == int(iem_bucket)
    if market_web_match is True and web_iem_match is True:
        closeout_status = "matched_wu_web_market_iem"
    elif market_web_match is True:
        closeout_status = "matched_wu_web_market"
    elif web_bucket is None:
        closeout_status = "missing_wu_web_closeout"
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
        "wu_web_v1_max_c": format_float(wu_web.get("wu_web_v1_max_c")),
        "wu_web_v1_bucket": format_int(web_bucket),
        "wu_web_v1_observation_count": wu_web.get("wu_web_v1_observation_count", ""),
        "wu_web_v1_status": wu_web.get("wu_web_v1_status", ""),
        "wu_web_v1_obs_name": wu_web.get("wu_web_v1_obs_name", ""),
        "iem_nzwn_max_c": format_float(iem.get("daily_max_c")),
        "iem_bucket": format_int(iem_bucket),
        "wu_v3_daily_summary_c": format_float(v3.get("wu_max_c")),
        "wu_v3_bucket": format_int(v3_bucket),
        "market_matches_wu_web_v1": truth_value(market_web_match),
        "wu_web_matches_iem": truth_value(web_iem_match),
        "market_matches_iem_nzwn": truth_value(market_iem_match),
        "market_matches_wu_v3_api": truth_value(market_v3_match),
        "closeout_status": closeout_status,
        "forecast_snapshot_status": "missing_forward_runtime_snapshot",
        "live_snapshot_status": "missing_forward_runtime_snapshot",
        "market_snapshot_status": "settled_market_backfill",
        "manual_review_status": "not_reviewed",
        "endpoint_url_redacted": redacted_wu_web_history_url(local_date),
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
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    web_iem_matches, web_iem_sample, web_iem_rate = bool_rate(rows, "wu_web_matches_iem")
    v3_matches, v3_sample, v3_rate = bool_rate(rows, "market_matches_wu_v3_api")
    forward_rows = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    mismatch_rows = [row for row in rows if str(row.get("closeout_status") or "").endswith("review")]
    if web_sample >= 30 and web_rate >= 0.95 and web_iem_rate >= 0.95 and len(forward_rows) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif web_sample >= 30 and web_rate >= 0.95 and web_iem_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif web_sample:
        status = "COLLECTING_REVIEW_REQUIRED"
    else:
        status = "MISSING"
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_wu_web_matches": web_matches,
        "market_wu_web_sample": web_sample,
        "market_wu_web_match_rate": web_rate,
        "wu_web_iem_matches": web_iem_matches,
        "wu_web_iem_sample": web_iem_sample,
        "wu_web_iem_match_rate": web_iem_rate,
        "market_wu_v3_matches": v3_matches,
        "market_wu_v3_sample": v3_sample,
        "market_wu_v3_match_rate": v3_rate,
        "forward_snapshot_entries": len(forward_rows),
        "mismatch_review_entries": len(mismatch_rows),
        "remaining_forward_days_to_review": max(0, 20 - len(forward_rows)),
    }


def render_report(summary: Dict[str, Any], *, dates_fetched: Sequence[str]) -> str:
    return "\n".join(
        [
            "# Wellington Shadow Journal",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Status: `{summary['status']}`.",
            f"- Entries: `{summary['entries']}`; range `{summary['first_date']}` to `{summary['latest_date']}`.",
            f"- Fetched/updated dates this run: `{len(dates_fetched)}`.",
            f"- Settlement source: `{SETTLEMENT_SOURCE}` for `NZWN`.",
            f"- Market vs WU-web v1: `{summary['market_wu_web_matches']}/{summary['market_wu_web_sample']}` = `{summary['market_wu_web_match_rate']}`.",
            f"- WU-web v1 vs IEM/NZWN: `{summary['wu_web_iem_matches']}/{summary['wu_web_iem_sample']}` = `{summary['wu_web_iem_match_rate']}`.",
            f"- Market vs legacy WU v3 daily-summary: `{summary['market_wu_v3_matches']}/{summary['market_wu_v3_sample']}` = `{summary['market_wu_v3_match_rate']}`.",
            f"- Forward runtime snapshots: `{summary['forward_snapshot_entries']}`; remaining before review floor: `{summary['remaining_forward_days_to_review']}`.",
            f"- Mismatch review entries: `{summary['mismatch_review_entries']}`.",
            "",
            "Decision:",
            "",
            "- WU-web v1 is the preferred Wellington closeout-research source if the match rates stay clean.",
            "- This does not make Wellington trade-ready; it only seeds closeout truth and starts the forward evidence track.",
            "- Promotion still needs forward forecast/live/market snapshots and manual review after enough clean shadow days.",
            "",
        ]
    )


def update_shadow_journal(
    *,
    since_date: str = "",
    limit: Optional[int] = None,
    fetcher: Optional[FetchFn] = None,
) -> Dict[str, Any]:
    dates = selected_market_dates(since_date=since_date, limit=limit)
    updated_at_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    incoming = [
        build_journal_entry(
            local_date,
            fetch_wu_web_history_payload(local_date, fetcher=fetcher),
            updated_at_utc=updated_at_utc,
        )
        for local_date in dates
    ]
    merged = merge_entries(read_jsonl(JOURNAL_JSONL_PATH), incoming)
    merged, _forward_sync = apply_runtime_forward_snapshots_to_rows(
        merged,
        station=ICAO,
        city=CITY,
        fields=JOURNAL_FIELDS,
        settlement_source=SETTLEMENT_SOURCE,
    )
    summary = summarize_journal(merged)
    write_jsonl(JOURNAL_JSONL_PATH, merged)
    write_csv(JOURNAL_CSV_PATH, merged)
    JOURNAL_REPORT_PATH.write_text(render_report(summary, dates_fetched=dates), encoding="utf-8")
    return {
        **summary,
        "updated_dates": len(dates),
        "jsonl": JOURNAL_JSONL_PATH,
        "csv": JOURNAL_CSV_PATH,
        "report": JOURNAL_REPORT_PATH,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Update the Wellington WU-web closeout shadow journal.")
    parser.add_argument("--since-date", default="", help="Only fetch market dates on/after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=None, help="Optional maximum number of dates to fetch.")
    args = parser.parse_args(argv)
    result = update_shadow_journal(since_date=str(args.since_date or ""), limit=args.limit)
    print(
        "Wellington shadow journal updated: "
        f"status={result['status']} entries={result['entries']} "
        f"market_wu_web={result['market_wu_web_matches']}/{result['market_wu_web_sample']} "
        f"forward={result['forward_snapshot_entries']}"
    )
    print(f"jsonl: {result['jsonl']}")
    print(f"csv: {result['csv']}")
    print(f"report: {result['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
