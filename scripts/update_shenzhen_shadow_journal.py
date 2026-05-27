#!/usr/bin/env python3
from __future__ import annotations

"""Build the Shenzhen/ZGSZ WU-web closeout shadow journal.

This joins settled Polymarket buckets to ZGSZ WU-web whole-degree Celsius
history. It is evidence-only and does not change live alerts or execution.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts.probe_shenzhen_wu_web_settlement import (
    FetchFn,
    bucket_label_mode,
    bucket_matches_label,
    c_to_c,
    fetch_wu_web_history_payload,
    iem_rows_by_date,
    market_rows_by_date,
    redacted_wu_web_history_url,
    select_target_dates,
    summarize_wu_web_payload,
    whole_c,
)
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "shenzhen" / "shenzhen_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "shenzhen_shadow_journal.csv"
JOURNAL_REPORT_PATH = ANALYSIS_DIR / "shenzhen_shadow_journal.md"

CITY = "Shenzhen"
ICAO = "ZGSZ"
SETTLEMENT_SOURCE = "WU_WEB_V1_PAGE_PROXY_SOURCE_CONFLICT"
EXPECTED_WU_SOURCE_TOKENS = ("shenzhen", "bao", "zgsz")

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
    "wu_web_v1_bucket_c",
    "wu_web_v1_max_c",
    "wu_web_v1_observation_count",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "iem_zgsz_max_c",
    "iem_bucket_c",
    "market_matches_wu_web_v1",
    "wu_web_matches_iem",
    "market_matches_iem_zgsz",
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


def format_float(value: Any, digits: int = 1) -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return ""


def format_int(value: Any) -> str:
    value = whole_c(value)
    return "" if value is None else str(int(value))


def truth_value(value: Optional[bool]) -> str:
    return "" if value is None else str(bool(value)).lower()


def build_journal_entry(local_date: str, payload: Dict[str, Any], *, updated_at_utc: str) -> Dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    iem = iem_rows_by_date().get(local_date) or {}
    wu_web = summarize_wu_web_payload(payload, local_date)

    winning_label = str(market.get("winning_bucket") or "")
    web_max_c = wu_web.get("wu_web_v1_max_c")
    iem_max_c = c_to_c(iem.get("daily_max_c"))
    market_web_match = bucket_matches_label(winning_label, web_max_c)
    market_iem_match = bucket_matches_label(winning_label, iem_max_c)
    web_iem_match = None if whole_c(web_max_c) is None or whole_c(iem_max_c) is None else whole_c(web_max_c) == whole_c(iem_max_c)
    obs_name = str(wu_web.get("wu_web_v1_obs_name") or "")
    source_identity_conflict = bool(obs_name) and not any(token in obs_name.lower() for token in EXPECTED_WU_SOURCE_TOKENS)

    if source_identity_conflict and market_web_match is True:
        closeout_status = "source_id_conflict_market_match"
    elif source_identity_conflict:
        closeout_status = "source_id_conflict_review"
    elif market_web_match is True and web_iem_match is True:
        closeout_status = "matched_wu_web_market_iem"
    elif market_web_match is True:
        closeout_status = "matched_wu_web_market"
    elif web_max_c is None:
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
        "wu_web_v1_bucket_c": format_int(web_max_c),
        "wu_web_v1_max_c": format_float(wu_web.get("wu_web_v1_max_c")),
        "wu_web_v1_observation_count": wu_web.get("wu_web_v1_observation_count", ""),
        "wu_web_v1_status": wu_web.get("wu_web_v1_status", ""),
        "wu_web_v1_obs_name": obs_name,
        "iem_zgsz_max_c": format_float(iem_max_c),
        "iem_bucket_c": format_int(iem_max_c),
        "market_matches_wu_web_v1": truth_value(market_web_match),
        "wu_web_matches_iem": truth_value(web_iem_match),
        "market_matches_iem_zgsz": truth_value(market_iem_match),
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
    iem_matches, iem_sample, iem_rate = bool_rate(rows, "market_matches_iem_zgsz")
    forward_rows = [
        row
        for row in rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}
    ]
    mismatch_rows = [row for row in rows if str(row.get("closeout_status") or "").endswith("review")]
    source_conflict_rows = [row for row in rows if str(row.get("closeout_status") or "").startswith("source_id_conflict")]
    if web_sample >= 30 and web_rate >= 0.95 and web_iem_rate >= 0.95 and len(forward_rows) >= 20:
        status = "READY_FOR_MANUAL_TRADE_REVIEW"
    elif web_sample >= 30 and web_rate >= 0.95:
        status = "SEEDED_COLLECTING_FORWARD"
    elif source_conflict_rows:
        status = "BLOCKED_SOURCE_ID_CONFLICT"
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
        "market_iem_matches": iem_matches,
        "market_iem_sample": iem_sample,
        "market_iem_match_rate": iem_rate,
        "forward_snapshot_entries": len(forward_rows),
        "mismatch_review_entries": len(mismatch_rows),
        "source_conflict_entries": len(source_conflict_rows),
        "remaining_forward_days_to_review": max(0, 20 - len(forward_rows)),
    }


def render_report(summary: Dict[str, Any], *, dates_updated: Sequence[str]) -> str:
    return "\n".join(
        [
            "# Shenzhen Shadow Journal",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Status: `{summary['status']}`.",
            f"- Entries: `{summary['entries']}`; range `{summary['first_date']}` to `{summary['latest_date']}`.",
            f"- Updated dates this run: `{len(dates_updated)}`.",
            f"- Settlement source: `{SETTLEMENT_SOURCE}` for `ZGSZ`.",
            f"- Market vs WU-web ZGSZ: `{summary['market_wu_web_matches']}/{summary['market_wu_web_sample']}` = `{summary['market_wu_web_match_rate']}`.",
            f"- Market vs IEM/ZGSZ: `{summary['market_iem_matches']}/{summary['market_iem_sample']}` = `{summary['market_iem_match_rate']}`.",
            f"- WU-web vs IEM whole-C same bucket: `{summary['wu_web_iem_matches']}/{summary['wu_web_iem_sample']}` = `{summary['wu_web_iem_match_rate']}`.",
            f"- Forward runtime snapshots: `{summary['forward_snapshot_entries']}`; remaining before review floor: `{summary['remaining_forward_days_to_review']}`.",
            f"- Mismatch review entries: `{summary['mismatch_review_entries']}`.",
            f"- Source identity conflict entries: `{summary['source_conflict_entries']}`.",
            "",
            "Decision:",
            "",
            "- WU-web v1 is the closest current Polymarket closeout proxy, but it is source-conflicted and must stay shadow-only.",
            "- IEM/ZGSZ is support context and a sanity comparator.",
            "- This does not make Shenzhen trade-ready; no alerts or execution should be enabled.",
            "",
        ]
    )


def update_shadow_journal(
    *,
    since_date: str = "",
    limit: Optional[int] = 120,
    fetcher: Optional[FetchFn] = None,
) -> Dict[str, Any]:
    dates = select_target_dates(since_date=since_date, limit=limit)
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
    JOURNAL_REPORT_PATH.write_text(render_report(summary, dates_updated=dates), encoding="utf-8")
    return {
        **summary,
        "updated_dates": len(dates),
        "jsonl": JOURNAL_JSONL_PATH,
        "csv": JOURNAL_CSV_PATH,
        "report": JOURNAL_REPORT_PATH,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Update Shenzhen/ZGSZ WU-web closeout shadow journal.")
    parser.add_argument("--since-date", default="", help="Only update market dates on/after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=120, help="Update only the latest N selected dates; use 0 for all.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    limit = None if int(args.limit or 0) <= 0 else int(args.limit)
    result = update_shadow_journal(since_date=str(args.since_date or ""), limit=limit)
    print(
        "Shenzhen shadow journal updated: "
        f"entries={result['entries']} "
        f"updated={result['updated_dates']} "
        f"status={result['status']} "
        f"market_wu_web={result['market_wu_web_matches']}/{result['market_wu_web_sample']} "
        f"forward={result['forward_snapshot_entries']}"
    )
    print(f"csv: {result['csv']}")
    print(f"report: {result['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
