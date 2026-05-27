#!/usr/bin/env python3
from __future__ import annotations

"""Build a read-only evidence plan for HKO/KSEA B-to-A candidates."""

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MANUAL_REVIEW_CSV = ANALYSIS_DIR / "city_manual_promotion_review.csv"
PROMOTION_REVIEW_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
OUTPUT_JSON = ANALYSIS_DIR / "hko_ksea_evidence_plan.json"
OUTPUT_CSV = ANALYSIS_DIR / "hko_ksea_evidence_plan.csv"
OUTPUT_MD = ANALYSIS_DIR / "hko_ksea_evidence_plan.md"

TARGET_ICAOS = ("HKO", "KSEA")
MIN_NO_CANDIDATES = 3
MIN_AVOID_TOTAL = 5

FIELDS = [
    "icao",
    "city",
    "manual_outcome",
    "forward_snapshot_days",
    "no_wins",
    "no_losses",
    "no_candidates",
    "avoid_saved",
    "avoid_total",
    "active_window_present",
    "source_false_upside_risk",
    "needed_no_candidates",
    "needed_avoid_total",
    "evidence_gap",
    "next_action",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def rows_by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def parse_record(value: Any) -> tuple[int, int]:
    left, _, right = str(value or "0/0").partition("/")
    return as_int(left), as_int(right)


def evidence_gap(no_candidates: int, avoid_total: int) -> str:
    if no_candidates >= MIN_NO_CANDIDATES or avoid_total >= MIN_AVOID_TOTAL:
        return "sample_floor_met"
    return "needs_more_closed_outcomes"


def build_rows() -> list[dict[str, Any]]:
    manual = rows_by_icao(read_csv(MANUAL_REVIEW_CSV))
    promotion = rows_by_icao(read_csv(PROMOTION_REVIEW_CSV))
    rows: list[dict[str, Any]] = []
    for icao in TARGET_ICAOS:
        manual_row = manual.get(icao, {})
        promotion_row = promotion.get(icao, {})
        no_wins, no_candidates = parse_record(manual_row.get("no_record"))
        no_losses = max(0, no_candidates - no_wins)
        avoid_saved, avoid_total = parse_record(manual_row.get("avoid_record"))
        needed_no = max(0, MIN_NO_CANDIDATES - no_candidates)
        needed_avoid = max(0, MIN_AVOID_TOTAL - avoid_total)
        gap = evidence_gap(no_candidates, avoid_total)
        if gap == "sample_floor_met":
            next_action = "Rerun manual promotion review; sample floor is met, but operator review still stays manual."
        else:
            next_action = (
                f"Keep shadow-only; collect {needed_no} more closed NO candidate(s) "
                f"or {needed_avoid} avoid sample(s), then rerun manual promotion review."
            )
        rows.append(
            {
                "icao": icao,
                "city": manual_row.get("city") or promotion_row.get("city") or icao,
                "manual_outcome": manual_row.get("manual_outcome") or "",
                "forward_snapshot_days": manual_row.get("forward_snapshot_days")
                or promotion_row.get("forward_snapshot_days")
                or "",
                "no_wins": no_wins,
                "no_losses": no_losses,
                "no_candidates": no_candidates,
                "avoid_saved": avoid_saved,
                "avoid_total": avoid_total,
                "active_window_present": manual_row.get("active_window_present") or "",
                "source_false_upside_risk": manual_row.get("source_false_upside_risk") or "",
                "needed_no_candidates": needed_no,
                "needed_avoid_total": needed_avoid,
                "evidence_gap": gap,
                "next_action": next_action,
            }
        )
    return rows


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def render_markdown(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    lines = [
        "# HKO/KSEA Evidence Plan",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: `HKO` and `KSEA` only.",
        "- Safety: read-only; no live gates, alert allowlists, sizing, or execution policy changed.",
        "- Promotion rule: do not promote automatically; collect enough closed evidence, then rerun manual review.",
        "",
        "| ICAO | City | Manual outcome | NO sample | Avoid sample | Needed | Gap | Next action |",
        "| --- | --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('icao')}` | {row.get('city')} | `{row.get('manual_outcome')}` | "
            f"`{row.get('no_wins')}/{row.get('no_candidates')}` | "
            f"`{row.get('avoid_saved')}/{row.get('avoid_total')}` | "
            f"`NO+{row.get('needed_no_candidates')}` or `avoid+{row.get('needed_avoid_total')}` | "
            f"`{row.get('evidence_gap')}` | {row.get('next_action')} |"
        )
    return "\n".join(lines) + "\n"


def build_outputs() -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows()
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_hko_ksea_evidence_plan",
        "summary": {
            "rows": len(rows),
            "sample_floor_met": [row["icao"] for row in rows if row["evidence_gap"] == "sample_floor_met"],
            "needs_more_closed_outcomes": [
                row["icao"] for row in rows if row["evidence_gap"] == "needs_more_closed_outcomes"
            ],
        },
        "rows": rows,
    }
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(OUTPUT_CSV, rows)
    OUTPUT_MD.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    payload = build_outputs()
    print(
        "hko_ksea_evidence_plan "
        f"needs_more={payload['summary']['needs_more_closed_outcomes']} "
        f"sample_floor_met={payload['summary']['sample_floor_met']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
