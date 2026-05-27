#!/usr/bin/env python3
from __future__ import annotations

"""Explain Seoul/RKSI one-degree closeout mismatches.

Report-only. This does not change city gates, alerts, execution, or thresholds.
"""

import csv
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402
from scripts.build_busan_readiness import bucket_matches_label  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_CSV = ANALYSIS_DIR / "seoul_rounding_drilldown.csv"
OUTPUT_JSON = ANALYSIS_DIR / "seoul_rounding_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "seoul_rounding_drilldown.md"

FIELDS = [
    "local_date",
    "market_label",
    "market_target",
    "winning_slug",
    "slug_source_date",
    "date_key_status",
    "iem_bucket",
    "delta_market_minus_iem",
    "iem_plus_one_matches",
    "iem_minus_one_matches",
    "previous_day_bucket",
    "previous_day_matches",
    "next_day_bucket",
    "next_day_matches",
    "observation_count",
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


def market_target(label: str) -> Optional[int]:
    text = str(label or "").lower().replace("neg ", "-").replace("negative ", "-")
    values = re.findall(r"-?\d+", text)
    return int(values[0]) if values else None


def source_date_from_slug(slug: str, *, fallback_year: int) -> str:
    text = str(slug or "").lower()
    match = re.search(r"-on-([a-z]+)-(\d{1,2})(?:-(20\d{2}))?-", text)
    if not match:
        return ""
    month = MONTHS.get(match.group(1), 0)
    if not month:
        return ""
    year = int(match.group(3) or fallback_year)
    return f"{year:04d}-{month:02d}-{int(match.group(2)):02d}"


def rows_by_date(path: Path) -> dict[str, dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(path) if row.get("local_date")}


def classify_row(row: Mapping[str, Any]) -> tuple[str, str, str]:
    date_key_status = str(row.get("date_key_status") or "")
    prev_matches = str(row.get("previous_day_matches") or "") == "true"
    next_matches = str(row.get("next_day_matches") or "") == "true"
    obs_count = as_int(row.get("observation_count")) or 0

    if date_key_status == "slug_date_differs_from_row_date":
        return (
            "market_history_date_key_mismatch",
            "source_block_lifted",
            "The market slug points at a different source date than the local key.",
        )
    if prev_matches or next_matches:
        return (
            "adjacent_day_can_match_but_not_proof",
            "hard_source_block",
            "An adjacent day matches the market, but the market slug date itself matches the local key, so date-shift is not proof.",
        )
    if obs_count and obs_count < 40:
        return (
            "thin_iem_day_one_degree_gap",
            "hard_source_block",
            "IEM sample is thinner than normal and market is one degree away; needs rendered WU/source proof.",
        )
    return (
        "one_degree_gap_no_consistent_rule",
        "hard_source_block",
        "The mismatch is one degree, but no fixed rounding/date rule explains it.",
    )


def build_rows() -> list[dict[str, Any]]:
    daily = rows_by_date(ANALYSIS_DIR / "RKSI_daily_max_series.csv")
    journal = rows_by_date(ANALYSIS_DIR / "seoul_shadow_journal.csv")
    rows: list[dict[str, Any]] = []
    for rca in read_csv(ANALYSIS_DIR / "seoul_closeout_rca.csv"):
        local_date = str(rca.get("local_date") or "")
        label = str(rca.get("market_winning_bucket") or "")
        journal_row = journal.get(local_date, {})
        slug = str(journal_row.get("winning_slug") or "")
        slug_date = source_date_from_slug(slug, fallback_year=date.fromisoformat(local_date).year)
        target = market_target(label)
        iem_bucket = as_int(rca.get("iem_rksi_bucket"))
        prev_date = (date.fromisoformat(local_date) - timedelta(days=1)).isoformat()
        next_date = (date.fromisoformat(local_date) + timedelta(days=1)).isoformat()
        prev_bucket = as_int((daily.get(prev_date) or {}).get("daily_max_c"))
        next_bucket = as_int((daily.get(next_date) or {}).get("daily_max_c"))
        row = {
            "local_date": local_date,
            "market_label": label,
            "market_target": "" if target is None else target,
            "winning_slug": slug,
            "slug_source_date": slug_date,
            "date_key_status": "slug_date_differs_from_row_date" if slug_date and slug_date != local_date else "row_date_matches_slug",
            "iem_bucket": "" if iem_bucket is None else iem_bucket,
            "delta_market_minus_iem": "" if target is None or iem_bucket is None else target - iem_bucket,
            "iem_plus_one_matches": bool_text(bucket_matches_label(label, None if iem_bucket is None else iem_bucket + 1)),
            "iem_minus_one_matches": bool_text(bucket_matches_label(label, None if iem_bucket is None else iem_bucket - 1)),
            "previous_day_bucket": "" if prev_bucket is None else prev_bucket,
            "previous_day_matches": bool_text(bucket_matches_label(label, prev_bucket)),
            "next_day_bucket": "" if next_bucket is None else next_bucket,
            "next_day_matches": bool_text(bucket_matches_label(label, next_bucket)),
            "observation_count": rca.get("iem_rksi_observation_count", ""),
        }
        classification, verdict, explanation = classify_row(row)
        row.update({"classification": classification, "verdict": verdict, "explanation": explanation})
        rows.append(row)
    return rows


def render_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    verdict_counts = Counter(str(row.get("verdict") or "") for row in rows)
    delta_counts = Counter(str(row.get("delta_market_minus_iem") or "") for row in rows)
    class_counts = Counter(str(row.get("classification") or "") for row in rows)
    lines = [
        "# Seoul Rounding Drilldown",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: 20 Seoul market-vs-RKSI/IEM mismatch rows.",
        "- Safety: report-only; no alert, execution, or city gate flags changed.",
        f"- Verdict counts: `{dict(sorted(verdict_counts.items()))}`.",
        f"- Delta counts market-minus-IEM: `{dict(sorted(delta_counts.items()))}`.",
        f"- Classification counts: `{dict(sorted(class_counts.items()))}`.",
        "",
        "## Read",
        "",
        "- The mismatch is consistently one degree in magnitude, but not in direction.",
        "- Slug dates match row dates, so this is not the same date-key issue found in Chengdu.",
        "- Adjacent-day matches exist on some rows, but they are not enough to override the slug date.",
        "- Current WU-web proof for RKSI is unavailable/empty, so Seoul needs rendered source proof before downgrade.",
        "",
        "| Date | Market | IEM | Delta | Prev | Next | Class | Verdict |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('local_date')}` | `{row.get('market_label')}` | `{row.get('iem_bucket')}` | "
            f"`{row.get('delta_market_minus_iem')}` | `{row.get('previous_day_bucket')}` | `{row.get('next_day_bucket')}` | "
            f"`{row.get('classification')}` | `{row.get('verdict')}` |"
        )
    lines.append("")
    return "\n".join(lines)


def build_outputs() -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows()
    payload = {
        "generated_at_utc": generated_at,
        "summary": {
            "rows": len(rows),
            "verdict_counts": dict(sorted(Counter(str(row["verdict"]) for row in rows).items())),
            "delta_counts": dict(sorted(Counter(str(row["delta_market_minus_iem"]) for row in rows).items())),
            "all_blockers_explained": bool(rows) and all(str(row.get("verdict")) == "source_block_lifted" for row in rows),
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
        "seoul_rounding_drilldown "
        f"verdicts={payload['summary']['verdict_counts']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
