#!/usr/bin/env python3
from __future__ import annotations

"""Explain Chengdu/ZUUU residual closeout blockers.

Report-only. The goal is to distinguish real source conflicts from data-key
issues in the local market-history seed.
"""

import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402
from scripts.probe_thin_base_wu_web_settlement import bucket_matches_label  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_CSV = ANALYSIS_DIR / "chengdu_blocker_drilldown.csv"
OUTPUT_JSON = ANALYSIS_DIR / "chengdu_blocker_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "chengdu_blocker_drilldown.md"

FIELDS = [
    "row_key_date",
    "market_slug",
    "market_label",
    "slug_source_date",
    "date_key_status",
    "row_date_wu_bucket",
    "row_date_daily_bucket",
    "slug_date_daily_bucket",
    "row_date_market_matches_wu",
    "row_date_market_matches_daily",
    "slug_date_market_matches_daily",
    "classification",
    "verdict",
    "explanation",
]


MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def as_int(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    try:
        return int(round(float(str(value).strip())))
    except (TypeError, ValueError):
        return None


def bool_text(value: Optional[bool]) -> str:
    return "" if value is None else str(bool(value)).lower()


def source_date_from_slug(slug: str) -> str:
    text = str(slug or "").lower()
    match = re.search(r"-on-([a-z]+)-(\d{1,2})-2026-", text)
    if not match:
        return ""
    month = MONTHS.get(match.group(1), 0)
    if not month:
        return ""
    return f"2026-{month:02d}-{int(match.group(2)):02d}"


def rows_by_date(path: Path) -> dict[str, dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(path) if row.get("local_date")}


def build_rows() -> list[dict[str, Any]]:
    probe_rows = [
        row
        for row in read_csv(ANALYSIS_DIR / "chengdu_wu_web_settlement_probe.csv")
        if str(row.get("market_matches_wu_web_v1") or "") == "false"
    ]
    market_by_key = {
        (str(row.get("local_date") or ""), str(row.get("winning_bucket") or "")): row
        for row in read_csv(ANALYSIS_DIR / "chengdu_market_history_refresh.csv")
    }
    daily = rows_by_date(ANALYSIS_DIR / "ZUUU_daily_max_series.csv")
    rows: list[dict[str, Any]] = []
    for probe in probe_rows:
        row_date = str(probe.get("local_date") or "")
        label = str(probe.get("market_winning_bucket") or "")
        market = market_by_key.get((row_date, label), {})
        slug = str(market.get("winning_slug") or "")
        slug_date = source_date_from_slug(slug)
        row_daily_bucket = as_int(probe.get("daily_archive_bucket"))
        row_wu_bucket = as_int(probe.get("wu_web_v1_bucket"))
        slug_daily_bucket = as_int((daily.get(slug_date) or {}).get("daily_max_c"))
        slug_daily_match = bucket_matches_label(label, slug_daily_bucket)
        row_daily_match = bucket_matches_label(label, row_daily_bucket)
        row_wu_match = bucket_matches_label(label, row_wu_bucket)
        date_key_status = "slug_date_differs_from_row_date" if slug_date and slug_date != row_date else "row_date_matches_slug"

        if date_key_status == "slug_date_differs_from_row_date" and slug_daily_match is True:
            classification = "market_history_date_key_mismatch"
            verdict = "source_block_lifted"
            explanation = "The market slug names a different source date, and that slug-date daily archive matches the market label."
        elif row_daily_match is True and row_wu_match is False:
            classification = "wu_endpoint_sparse_but_daily_archive_matches"
            verdict = "source_block_lifted"
            explanation = "The local daily archive has a complete matching max while WU-web v1 has a lower/incomplete row."
        else:
            classification = "unresolved_source_conflict"
            verdict = "hard_source_block"
            explanation = "Neither row-date WU nor corrected daily archive explains the market label."

        rows.append(
            {
                "row_key_date": row_date,
                "market_slug": slug,
                "market_label": label,
                "slug_source_date": slug_date,
                "date_key_status": date_key_status,
                "row_date_wu_bucket": "" if row_wu_bucket is None else row_wu_bucket,
                "row_date_daily_bucket": "" if row_daily_bucket is None else row_daily_bucket,
                "slug_date_daily_bucket": "" if slug_daily_bucket is None else slug_daily_bucket,
                "row_date_market_matches_wu": bool_text(row_wu_match),
                "row_date_market_matches_daily": bool_text(row_daily_match),
                "slug_date_market_matches_daily": bool_text(slug_daily_match),
                "classification": classification,
                "verdict": verdict,
                "explanation": explanation,
            }
        )
    return rows


def render_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    lifted = sum(1 for row in rows if str(row.get("verdict")) == "source_block_lifted")
    lines = [
        "# Chengdu Blocker Drilldown",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: residual `ZUUU` WU-vs-market blocker dates only.",
        "- Safety: report-only; no alert, execution, or city gate flags changed.",
        f"- Result: `{lifted}/{len(rows)}` blockers explained.",
        "",
        "| Row date | Slug date | Market | WU row | Daily row | Daily slug | Verdict | Class |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('row_key_date')}` | `{row.get('slug_source_date')}` | `{row.get('market_label')}` | "
            f"`{row.get('row_date_wu_bucket')}` | `{row.get('row_date_daily_bucket')}` | `{row.get('slug_date_daily_bucket')}` | "
            f"`{row.get('verdict')}` | `{row.get('classification')}` |"
        )
    lines.extend(["", "## Read", ""])
    if rows and lifted == len(rows):
        lines.append("- The residual Chengdu blockers are explained by local seed date-key mismatch and one sparse WU-web row where the complete daily archive matches the market.")
        lines.append("- This is enough to remove Chengdu from hard source-block, but not enough for promotion: keep it in weak-edge/forward collection.")
    else:
        lines.append("- At least one Chengdu blocker remains unresolved; keep hard source-block until a rendered source proof explains it.")
    lines.append("")
    return "\n".join(lines)


def build_outputs() -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows()
    lifted = [row for row in rows if str(row.get("verdict")) == "source_block_lifted"]
    payload = {
        "generated_at_utc": generated_at,
        "summary": {
            "rows": len(rows),
            "source_block_lifted": len(lifted),
            "hard_source_block": len(rows) - len(lifted),
            "all_blockers_explained": bool(rows) and len(lifted) == len(rows),
        },
        "rows": rows,
    }
    write_csv(OUTPUT_CSV, rows, FIELDS)
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    payload = build_outputs()
    print(
        "chengdu_blocker_drilldown "
        f"source_block_lifted={payload['summary']['source_block_lifted']} "
        f"hard_source_block={payload['summary']['hard_source_block']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
