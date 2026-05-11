#!/usr/bin/env python3
"""Build hourly evidence for IEM ASOS shadow compare review items."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES, StationProfile  # noqa: E402


COMPARE_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_compare.csv"
SHADOW_HOURLY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_hourly_preview.csv"
REVIEW_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_review_items.md"
REVIEW_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_review_items.csv"

REVIEW_ACTIONS = {
    "replace_low_coverage_existing_review",
    "append_candidate_low_coverage_review",
    "conflict_review",
    "small_delta_review",
}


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
        if not text or text in {"M", "NULL", "None", "nan", "NaN"}:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def _first_present(row: Dict[str, str], keys: Sequence[str]) -> str:
    for key in keys:
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def _row_local_date(row: Dict[str, str]) -> str:
    local_date = str(row.get("local_date") or "").strip()
    if local_date:
        return local_date
    timestamp = _first_present(row, ("timestamp_local", "valid", "timestamp_utc"))
    return timestamp[:10] if len(timestamp) >= 10 else ""


def _row_temp(row: Dict[str, str], temp_column: str) -> Optional[float]:
    return _safe_float(row.get(temp_column) or row.get("temperature_c") or row.get("temp_c") or row.get("tmpc"))


def load_hourly_for_day(profile: StationProfile, icao: str, local_date: str, *, shadow: bool) -> List[Dict[str, Any]]:
    source_rows = _read_csv_rows(SHADOW_HOURLY_PATH if shadow else profile.hourly_path)
    temp_column = "temp_c" if shadow else profile.hourly_temp_column
    rows: List[Dict[str, Any]] = []
    for row in source_rows:
        row_icao = str(row.get("icao") or icao).upper()
        if row_icao != icao.upper():
            continue
        if _row_local_date(row) != local_date:
            continue
        temp = _row_temp(row, temp_column)
        if temp is None:
            continue
        rows.append(
            {
                "timestamp_utc": _first_present(row, ("timestamp_utc", "valid", "utc_valid")),
                "timestamp_local": _first_present(row, ("timestamp_local", "valid")),
                "temp_c": temp,
                "source_name": _first_present(row, ("source_name", "source")),
                "raw_metar": _first_present(row, ("raw_metar", "raw_observation", "metar")),
            }
        )
    return sorted(rows, key=lambda item: str(item["timestamp_utc"]))


def summarize_hourly(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "obs": 0,
            "max_c": "",
            "max_time_local": "",
            "top_rows": [],
        }
    top_rows = sorted(rows, key=lambda item: float(item["temp_c"]), reverse=True)[:5]
    best = top_rows[0]
    return {
        "obs": len(rows),
        "max_c": f"{float(best['temp_c']):.1f}",
        "max_time_local": best["timestamp_local"],
        "top_rows": top_rows,
    }


def build_review_rows(compare_rows: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    review_rows = [row for row in compare_rows if row.get("merge_action") in REVIEW_ACTIONS]
    output: List[Dict[str, Any]] = []
    for row in review_rows:
        icao = str(row.get("icao") or "").upper()
        profile = STATION_PROFILES.get(icao)
        if not profile:
            continue
        local_date = str(row.get("local_date") or "")
        existing = summarize_hourly(load_hourly_for_day(profile, icao, local_date, shadow=False))
        shadow = summarize_hourly(load_hourly_for_day(profile, icao, local_date, shadow=True))
        output.append(
            {
                "icao": icao,
                "local_date": local_date,
                "action": row.get("merge_action", ""),
                "existing_daily_max_c": row.get("existing_daily_max_c", ""),
                "shadow_daily_max_c": row.get("shadow_daily_max_c", ""),
                "existing_daily_obs": row.get("existing_observation_count", ""),
                "shadow_daily_obs": row.get("observation_count", ""),
                "existing_hourly_obs": existing["obs"],
                "shadow_hourly_obs": shadow["obs"],
                "existing_hourly_max_c": existing["max_c"],
                "shadow_hourly_max_c": shadow["max_c"],
                "existing_max_time_local": existing["max_time_local"],
                "shadow_max_time_local": shadow["max_time_local"],
                "evidence_verdict": evidence_verdict(row.get("merge_action", ""), existing, shadow),
                "existing_top": format_top_rows(existing["top_rows"]),
                "shadow_top": format_top_rows(shadow["top_rows"]),
            }
        )
    return output


def evidence_verdict(action: str, existing: Dict[str, Any], shadow: Dict[str, Any]) -> str:
    if action == "replace_low_coverage_existing_review":
        if int(shadow["obs"]) >= 20 and int(existing["obs"]) < 20:
            return "shadow_fuller_than_existing"
    if action == "append_candidate_low_coverage_review":
        return "too_early_current_day"
    return "manual_review"


def format_top_rows(rows: Sequence[Dict[str, Any]]) -> str:
    parts = []
    for row in rows:
        metar = str(row.get("raw_metar") or "").replace("|", "/")[:80]
        parts.append(f"{row['timestamp_local']} {float(row['temp_c']):.1f}C {metar}".strip())
    return " ; ".join(parts)


def render_markdown(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# IEM ASOS Review Items",
        "",
        "Hourly evidence for shadow compare review rows. This report does not merge data.",
        "",
        "| ICAO | Date | Action | Verdict | Existing hourly | Shadow hourly |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['icao']}` | {row['local_date']} | `{row['action']}` | `{row['evidence_verdict']}` | "
            f"{row['existing_hourly_obs']} hourly / {row['existing_daily_obs'] or 0} daily obs, "
            f"max {row['existing_hourly_max_c'] or row['existing_daily_max_c']} at {row['existing_max_time_local']} | "
            f"{row['shadow_hourly_obs']} hourly / {row['shadow_daily_obs'] or 0} daily obs, "
            f"max {row['shadow_hourly_max_c'] or row['shadow_daily_max_c']} at {row['shadow_max_time_local']} |"
        )
    lines.extend(["", "## Top Observations", ""])
    for row in rows:
        lines.extend(
            [
                f"### {row['icao']} {row['local_date']}",
                "",
                f"- Existing top: {row['existing_top'] or 'none'}",
                f"- Shadow top: {row['shadow_top'] or 'none'}",
                "",
            ]
        )
    return "\n".join(lines)


def run_review(*, write: bool = True) -> Dict[str, Any]:
    rows = build_review_rows(_read_csv_rows(COMPARE_CSV_PATH))
    fields = [
        "icao",
        "local_date",
        "action",
        "existing_daily_max_c",
        "shadow_daily_max_c",
        "existing_daily_obs",
        "shadow_daily_obs",
        "existing_hourly_obs",
        "shadow_hourly_obs",
        "existing_hourly_max_c",
        "shadow_hourly_max_c",
        "existing_max_time_local",
        "shadow_max_time_local",
        "evidence_verdict",
        "existing_top",
        "shadow_top",
    ]
    if write:
        _write_csv(REVIEW_CSV_PATH, rows, fields)
        REVIEW_MD_PATH.write_text(render_markdown(rows), encoding="utf-8")
    return {"rows": rows}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build hourly evidence for IEM ASOS review items.")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = run_review(write=not args.no_write)
    print(f"review_items={len(result['rows'])}")
    if not args.no_write:
        print(f"report={REVIEW_MD_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
