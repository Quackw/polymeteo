#!/usr/bin/env python3
"""Classify false-data risk for IEM ASOS manual review rows.

Report-only guard. It never mutates live archives. The goal is to separate
strong backfill candidates from rows that could pollute Quant Memory.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


REVIEW_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_review_items.csv"
GUARD_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_false_data_guard.csv"
GUARD_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_false_data_guard.md"

CURRENT_DAY_ACTIONS = {"append_candidate_low_coverage_review"}
REPLACE_REVIEW_ACTIONS = {"replace_low_coverage_existing_review"}
MIN_FULL_DAY_OBS = 20
LARGE_DELTA_C = 8.0


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _safe_float(value: Any) -> Optional[float]:
    try:
        text = str(value or "").strip()
        if not text:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _safe_int(value: Any) -> int:
    number = _safe_float(value)
    return int(number) if number is not None else 0


def _local_hour(timestamp: str) -> Optional[int]:
    match = re.search(r"T(\d{2}):", str(timestamp or ""))
    return int(match.group(1)) if match else None


def _metar_temp_c(raw_metar: str) -> Optional[float]:
    match = re.search(r"\s(M?\d{2})/(M?\d{2}|//)\s", f" {raw_metar} ")
    if not match:
        return None
    text = match.group(1)
    if text.startswith("M"):
        return -float(text[1:])
    return float(text)


def _shadow_top_rows(row: Dict[str, str]) -> List[str]:
    text = str(row.get("shadow_top") or "")
    return [part.strip() for part in text.split(" ; ") if part.strip()]


def _raw_metar_checks(row: Dict[str, str]) -> Dict[str, Any]:
    icao = str(row.get("icao") or "").upper()
    expected = _safe_float(row.get("shadow_hourly_max_c") or row.get("shadow_daily_max_c"))
    top_rows = _shadow_top_rows(row)
    if not top_rows or expected is None:
        return {"metar_support": "missing", "metar_matches": 0, "metar_total": 0}
    matches = 0
    total = 0
    for item in top_rows[:3]:
        if icao and icao not in item:
            continue
        metar_temp = _metar_temp_c(item)
        if metar_temp is None:
            continue
        total += 1
        if abs(metar_temp - expected) <= 0.1:
            matches += 1
    if total == 0:
        support = "missing"
    elif matches == total:
        support = "strong"
    elif matches:
        support = "partial"
    else:
        support = "conflict"
    return {"metar_support": support, "metar_matches": matches, "metar_total": total}


def classify_review_row(row: Dict[str, str]) -> Dict[str, Any]:
    action = str(row.get("action") or "")
    existing_obs = _safe_int(row.get("existing_daily_obs") or row.get("existing_hourly_obs"))
    shadow_obs = _safe_int(row.get("shadow_daily_obs") or row.get("shadow_hourly_obs"))
    existing_max = _safe_float(row.get("existing_daily_max_c") or row.get("existing_hourly_max_c"))
    shadow_max = _safe_float(row.get("shadow_daily_max_c") or row.get("shadow_hourly_max_c"))
    delta = ""
    if existing_max is not None and shadow_max is not None:
        delta = f"{shadow_max - existing_max:.1f}"
    max_hour = _local_hour(str(row.get("shadow_max_time_local") or ""))
    daytime_peak = max_hour is not None and 8 <= max_hour <= 18
    checks = _raw_metar_checks(row)
    reasons: List[str] = []

    if action in CURRENT_DAY_ACTIONS:
        reasons.append("current day/incomplete coverage")
        if shadow_obs < MIN_FULL_DAY_OBS:
            reasons.append(f"only {shadow_obs} shadow obs")
        verdict = "hold"
        risk = "high_false_data_risk"
    elif action in REPLACE_REVIEW_ACTIONS:
        if shadow_obs >= MIN_FULL_DAY_OBS and existing_obs < MIN_FULL_DAY_OBS:
            reasons.append("shadow has fuller day than existing")
        if checks["metar_support"] == "strong":
            reasons.append("top METAR temperature matches shadow Tmax")
        else:
            reasons.append(f"METAR support is {checks['metar_support']}")
        if daytime_peak:
            reasons.append("peak time is daytime")
        else:
            reasons.append("peak time is unusual or missing")
        if delta and abs(float(delta)) >= LARGE_DELTA_C:
            reasons.append("large delta requires human confirmation")
            risk = "medium_false_data_risk"
            verdict = "manual_approval_candidate"
        elif checks["metar_support"] == "strong" and daytime_peak and shadow_obs >= MIN_FULL_DAY_OBS:
            risk = "low_false_data_risk"
            verdict = "approval_candidate"
        else:
            risk = "medium_false_data_risk"
            verdict = "manual_review"
    else:
        reasons.append("unsupported review action")
        risk = "unknown_false_data_risk"
        verdict = "manual_review"

    return {
        "icao": row.get("icao", ""),
        "local_date": row.get("local_date", ""),
        "action": action,
        "existing_max_c": row.get("existing_daily_max_c", ""),
        "shadow_max_c": row.get("shadow_daily_max_c", ""),
        "delta_c": delta,
        "existing_obs": existing_obs,
        "shadow_obs": shadow_obs,
        "shadow_max_time_local": row.get("shadow_max_time_local", ""),
        "metar_support": checks["metar_support"],
        "metar_matches": checks["metar_matches"],
        "metar_total": checks["metar_total"],
        "risk": risk,
        "verdict": verdict,
        "reasons": "; ".join(reasons),
    }


def build_guard_rows(review_rows: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    return [classify_review_row(row) for row in review_rows]


def render_markdown(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# IEM ASOS False Data Guard",
        "",
        "Report-only guard. It does not merge data. It highlights rows that could pollute Quant Memory.",
        "",
        "| ICAO | Date | Existing | IEM | Delta | Obs | METAR | Risk | Verdict | Reasons |",
        "| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['icao']}` | {row['local_date']} | {row['existing_max_c']} | {row['shadow_max_c']} | "
            f"{row['delta_c']} | {row['existing_obs']} -> {row['shadow_obs']} | "
            f"{row['metar_support']} ({row['metar_matches']}/{row['metar_total']}) | "
            f"`{row['risk']}` | `{row['verdict']}` | {row['reasons']} |"
        )
    lines.extend(
        [
            "",
            "## Rules",
            "",
            f"- Current/incomplete day stays `hold` until it has a closed-day rerun.",
            f"- Full-day candidate needs at least `{MIN_FULL_DAY_OBS}` shadow observations.",
            "- Top raw METAR temperature must agree with the computed IEM Tmax.",
            "- Large deltas are not auto-approved; they can only become manual approval candidates.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_guard(*, write: bool = True) -> Dict[str, Any]:
    rows = build_guard_rows(_read_csv_rows(REVIEW_CSV_PATH))
    fields = [
        "icao",
        "local_date",
        "action",
        "existing_max_c",
        "shadow_max_c",
        "delta_c",
        "existing_obs",
        "shadow_obs",
        "shadow_max_time_local",
        "metar_support",
        "metar_matches",
        "metar_total",
        "risk",
        "verdict",
        "reasons",
    ]
    if write:
        _write_csv(GUARD_CSV_PATH, rows, fields)
        GUARD_MD_PATH.write_text(render_markdown(rows), encoding="utf-8")
    return {"rows": rows}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Classify false-data risk for IEM ASOS review rows.")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = run_guard(write=not args.no_write)
    counts: Dict[str, int] = {}
    for row in result["rows"]:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    print(f"guard_rows={len(result['rows'])} verdicts={counts}")
    if not args.no_write:
        print(f"report={GUARD_MD_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
