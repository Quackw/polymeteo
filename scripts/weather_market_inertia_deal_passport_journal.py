#!/usr/bin/env python3
"""Append-only deal-passport journal for market-inertia observations.

The journal preserves point-in-time signal and quote evidence before closeout
boards overwrite their latest snapshots. It is read-only for markets: no
promotion, no Telegram, no live flags, no risk changes, and no orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_market_inertia_deal_passport_board import (  # noqa: E402
    passport_from_row,
    read_json,
    read_jsonl,
    rows,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
FAST_QUOTE_RADAR_JSON = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.json"
PRE_SIGNAL_RADAR_JSON = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.json"
QUOTE_CAPTURE_JSON = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.json"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"

OUTPUT_JSONL = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.jsonl"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.csv"

SOURCE_FILES = (
    ("fast_quote_radar", FAST_QUOTE_RADAR_JSON),
    ("pre_signal_radar", PRE_SIGNAL_RADAR_JSON),
    ("quote_capture", QUOTE_CAPTURE_JSON),
    ("early_watch", EARLY_WATCH_JSON),
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def journal_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("passport_case_key") or ""),
            str(row.get("journal_source") or ""),
            str(row.get("signal_time_utc") or ""),
            str(row.get("quote_time_utc") or ""),
            str(row.get("no_token_id") or ""),
            str(row.get("entry_no_price") or ""),
            str(row.get("closeout_status") or ""),
        ]
    )


def normalize_source_rows(
    *,
    source_name: str,
    source_payload: Mapping[str, Any],
    generated_at_utc: str,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(source_payload):
        item = passport_from_row(row, source=source_name)
        item["journal_source"] = source_name
        item["journal_recorded_at_utc"] = generated_at_utc
        item["source_generated_at_utc"] = source_payload.get("generated_at_utc")
        item["journal_key"] = journal_key(item)
        out.append(item)
    return out


def load_source_rows(
    generated_at_utc: str,
    *,
    source_files: Sequence[tuple[str, Path]] = SOURCE_FILES,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for source_name, path in source_files:
        out.extend(
            normalize_source_rows(
                source_name=source_name,
                source_payload=read_json(path),
                generated_at_utc=generated_at_utc,
            )
        )
    return out


def append_new_rows(path: Path, new_rows: Sequence[Mapping[str, Any]]) -> int:
    if not new_rows:
        return 0
    existing_keys = {str(row.get("journal_key") or journal_key(row)) for row in read_jsonl(path, max_lines=50000)}
    unique_rows = [dict(row) for row in new_rows if str(row.get("journal_key") or journal_key(row)) not in existing_keys]
    if not unique_rows:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in unique_rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(unique_rows)


def summarize(all_rows: Sequence[Mapping[str, Any]], *, appended_rows: int) -> dict[str, Any]:
    lanes = Counter(str(row.get("assessment_lane")) for row in all_rows)
    passport_statuses = Counter(str(row.get("entry_passport_status")) for row in all_rows)
    sources = Counter(str(row.get("journal_source") or row.get("passport_source") or "unknown") for row in all_rows)
    missing_fields = Counter(field for row in all_rows for field in (row.get("missing_entry_passport_fields") or []))
    return {
        "rows": len(all_rows),
        "appended_rows": appended_rows,
        "main_assessment_ready_rows": lanes["main_assessment_ready"],
        "research_only_rows": lanes["research_only"],
        "complete_entry_passport_rows": passport_statuses["complete_entry_passport"],
        "incomplete_entry_passport_rows": passport_statuses["incomplete_entry_passport"],
        "by_source": dict(sources.most_common(12)),
        "by_assessment_lane": dict(sorted(lanes.items())),
        "by_entry_passport_status": dict(sorted(passport_statuses.items())),
        "top_missing_entry_fields": dict(missing_fields.most_common(12)),
        "next_action": "keep appending future signal and quote snapshots until full-passport closeouts exist",
    }


def build_payload(
    *,
    output_jsonl: Path = OUTPUT_JSONL,
    source_files: Sequence[tuple[str, Path]] = SOURCE_FILES,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source_rows = load_source_rows(generated, source_files=source_files)
    appended = append_new_rows(output_jsonl, source_rows)
    all_rows = read_jsonl(output_jsonl, max_lines=50000)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_deal_passport_journal",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_sent": 0,
        "summary": summarize(all_rows, appended_rows=appended),
        "rows": list(all_rows[-200:]),
        "policy": {
            "append_only": True,
            "diagnostic_only": True,
            "promotion_allowed_by_this_journal": False,
            "orders_sent_by_this_journal": 0,
        },
        "source_paths": {name: str(path) for name, path in source_files},
        "output_paths": {"journal_jsonl": str(output_jsonl)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Deal Passport Journal",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only append-only passport journal**. No promotion, no live flags, no orders.",
        "",
        f"- Rows in journal: **{s.get('rows')}**",
        f"- Newly appended rows: **{s.get('appended_rows')}**",
        f"- Main-ready / research-only: **{s.get('main_assessment_ready_rows')}/{s.get('research_only_rows')}**",
        f"- Complete / incomplete entry passports: **{s.get('complete_entry_passport_rows')}/{s.get('incomplete_entry_passport_rows')}**",
        f"- By source: `{s.get('by_source')}`",
        f"- Missing fields: `{s.get('top_missing_entry_fields')}`",
        f"- Next action: **{s.get('next_action')}**",
    ]
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "journal_key",
    "journal_source",
    "journal_recorded_at_utc",
    "assessment_lane",
    "entry_passport_status",
    "missing_entry_passport_fields",
    "research_only_reasons",
    "icao",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "brain_verdict",
    "weather_brain_gate",
    "brain_primary_bucket",
    "entry_no_price",
    "best_no_ask",
    "no_pool_size",
    "no_token_id",
    "signal_time_utc",
    "quote_time_utc",
    "signal_status",
    "timing_label",
    "quote_status",
    "closeout_status",
    "truth_bucket",
    "truth_max_c",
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


def run_weather_market_inertia_deal_passport_journal(
    *,
    output_jsonl: Path = OUTPUT_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(output_jsonl=output_jsonl)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_deal_passport_journal()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_deal_passport_journal "
        f"rows={s.get('rows')} appended={s.get('appended_rows')} "
        f"main_ready={s.get('main_assessment_ready_rows')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
