#!/usr/bin/env python3
"""Build a dry-run merge plan for IEM ASOS shadow rows.

The script writes candidate rows and a readable report only. It never modifies
live Quant Memory daily/hourly archives.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES, StationProfile  # noqa: E402


COMPARE_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_compare.csv"
SHADOW_HOURLY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_hourly_preview.csv"
DAILY_PLAN_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_dry_run_daily_merge_plan.csv"
HOURLY_PLAN_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_dry_run_hourly_merge_plan.csv"
PLAN_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_dry_run_merge_plan.md"

AUTO_DAILY_ACTIONS = {"append_candidate", "fill_missing_existing"}
REVIEW_DAILY_ACTIONS = {"replace_low_coverage_existing_review"}
DEFER_DAILY_ACTIONS = {"append_candidate_low_coverage_review"}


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


def _project_path(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return str(path)


def _merge_operation(action: str) -> str:
    if action == "append_candidate":
        return "append_daily_and_hourly"
    if action == "fill_missing_existing":
        return "fill_daily_missing_tmax_and_add_hourly_support"
    if action == "replace_low_coverage_existing_review":
        return "replace_low_coverage_daily_after_approval"
    if action == "append_candidate_low_coverage_review":
        return "defer_until_day_complete"
    return "review"


def _approval_state(action: str) -> str:
    if action in AUTO_DAILY_ACTIONS:
        return "auto_candidate"
    if action in REVIEW_DAILY_ACTIONS:
        return "manual_approval_required"
    if action in DEFER_DAILY_ACTIONS:
        return "deferred_current_day"
    return "review"


def _daily_target_path(icao: str) -> str:
    profile = STATION_PROFILES.get(icao)
    return _project_path(profile.daily_path) if profile else ""


def _hourly_target_path(icao: str) -> str:
    profile = STATION_PROFILES.get(icao)
    return _project_path(profile.hourly_path) if profile else ""


def build_daily_plan(compare_rows: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    plan: List[Dict[str, Any]] = []
    for row in compare_rows:
        action = str(row.get("merge_action") or "")
        if action not in AUTO_DAILY_ACTIONS | REVIEW_DAILY_ACTIONS | DEFER_DAILY_ACTIONS:
            continue
        icao = str(row.get("icao") or "").upper()
        obs_count = int(_safe_float(row.get("observation_count")) or 0)
        daily_max = row.get("shadow_daily_max_c", "")
        quality_flag = "backfill_shadow_review" if action in REVIEW_DAILY_ACTIONS else "backfill_shadow"
        if action in DEFER_DAILY_ACTIONS:
            quality_flag = "defer_day_incomplete"
        plan.append(
            {
                "icao": icao,
                "local_date": row.get("local_date", ""),
                "operation": _merge_operation(action),
                "approval_state": _approval_state(action),
                "target_daily_path": _daily_target_path(icao),
                "target_hourly_path": _hourly_target_path(icao),
                "daily_max_c": daily_max,
                "daily_max_time_local": row.get("shadow_time_local", ""),
                "observation_count": obs_count,
                "existing_daily_max_c": row.get("existing_daily_max_c", ""),
                "existing_observation_count": row.get("existing_observation_count", ""),
                "source_name": "IEM_ASOS_BACKFILL_SUPPORT",
                "quality_flag": quality_flag,
                "original_merge_action": action,
                "notes": row.get("notes", ""),
            }
        )
    return plan


def _candidate_day_index(daily_plan: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {
        f"{row['icao']}:{row['local_date']}": row
        for row in daily_plan
        if row.get("approval_state") in {"auto_candidate", "manual_approval_required"}
    }


def build_hourly_plan(
    shadow_hourly_rows: Sequence[Dict[str, str]],
    daily_plan: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    candidates = _candidate_day_index(daily_plan)
    hourly_plan: List[Dict[str, Any]] = []
    for row in shadow_hourly_rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        daily = candidates.get(f"{icao}:{local_date}")
        if not daily:
            continue
        hourly_plan.append(
            {
                "icao": icao,
                "local_date": local_date,
                "operation": daily["operation"],
                "approval_state": daily["approval_state"],
                "target_hourly_path": daily["target_hourly_path"],
                "timestamp_utc": row.get("timestamp_utc", ""),
                "timestamp_local": row.get("timestamp_local", ""),
                "temperature_c": row.get("temp_c", ""),
                "dew_point_c": row.get("dewpoint_c", ""),
                "pressure_hpa": row.get("pressure_hpa", ""),
                "wind_speed": row.get("wind_speed_kt", ""),
                "wind_direction": row.get("wind_dir_deg", ""),
                "clouds": row.get("cloud_cover_category", ""),
                "visibility_m": row.get("visibility_sm", ""),
                "source_name": "IEM_ASOS_BACKFILL_SUPPORT",
                "source_quality": "backfill_support",
                "raw_observation": row.get("raw_metar", ""),
                "raw_path": row.get("raw_path", ""),
            }
        )
    return hourly_plan


def summarize_plan(daily_plan: Sequence[Dict[str, Any]], hourly_plan: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_station: Dict[str, Counter] = defaultdict(Counter)
    hourly_counts = Counter(str(row.get("icao") or "") for row in hourly_plan)
    for row in daily_plan:
        by_station[str(row.get("icao") or "")][str(row.get("approval_state") or "")] += 1
    summaries: List[Dict[str, Any]] = []
    for icao in sorted(by_station):
        counter = by_station[icao]
        summaries.append(
            {
                "icao": icao,
                "auto_candidate_daily": counter["auto_candidate"],
                "manual_review_daily": counter["manual_approval_required"],
                "deferred_daily": counter["deferred_current_day"],
                "candidate_hourly_rows": hourly_counts[icao],
            }
        )
    return summaries


def render_markdown(
    daily_plan: Sequence[Dict[str, Any]],
    hourly_plan: Sequence[Dict[str, Any]],
    summaries: Sequence[Dict[str, Any]],
) -> str:
    lines = [
        "# IEM ASOS Dry-Run Merge Plan",
        "",
        "Dry-run only. No live Quant Memory archives were modified.",
        "",
        f"- Daily plan rows: `{len(daily_plan)}`.",
        f"- Hourly candidate rows: `{len(hourly_plan)}`.",
        "",
        "## Summary",
        "",
        "| ICAO | Auto daily | Manual review | Deferred | Hourly rows |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in summaries:
        lines.append(
            f"| `{row['icao']}` | {row['auto_candidate_daily']} | {row['manual_review_daily']} | "
            f"{row['deferred_daily']} | {row['candidate_hourly_rows']} |"
        )
    manual = [row for row in daily_plan if row.get("approval_state") == "manual_approval_required"]
    deferred = [row for row in daily_plan if row.get("approval_state") == "deferred_current_day"]
    lines.extend(
        [
            "",
            "## Manual Review",
            "",
            "| ICAO | Date | Operation | Existing | Shadow | Existing obs | Shadow obs |",
            "| --- | --- | --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in manual:
        lines.append(
            f"| `{row['icao']}` | {row['local_date']} | `{row['operation']}` | "
            f"{row['existing_daily_max_c']} | {row['daily_max_c']} | "
            f"{row['existing_observation_count']} | {row['observation_count']} |"
        )
    if not manual:
        lines.append("|  |  | `none` |  |  |  |  |")
    lines.extend(
        [
            "",
            "## Deferred",
            "",
            "| ICAO | Date | Reason | Current shadow max | Shadow obs |",
            "| --- | --- | --- | ---: | ---: |",
        ]
    )
    for row in deferred:
        lines.append(
            f"| `{row['icao']}` | {row['local_date']} | day incomplete | "
            f"{row['daily_max_c']} | {row['observation_count']} |"
        )
    if not deferred:
        lines.append("|  |  | `none` |  |  |")
    lines.extend(
        [
            "",
            "## Merge Rule",
            "",
            "- `auto_candidate`: safe for a future controlled merge as backfill/support after operator approval.",
            "- `manual_approval_required`: existing low-coverage row would be replaced, so keep it human-reviewed.",
            "- `deferred_current_day`: current/incomplete day; rerun after the local day closes.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_plan(*, write: bool = True) -> Dict[str, Any]:
    daily_plan = build_daily_plan(_read_csv_rows(COMPARE_CSV_PATH))
    hourly_plan = build_hourly_plan(_read_csv_rows(SHADOW_HOURLY_PATH), daily_plan)
    summaries = summarize_plan(daily_plan, hourly_plan)
    daily_fields = [
        "icao",
        "local_date",
        "operation",
        "approval_state",
        "target_daily_path",
        "target_hourly_path",
        "daily_max_c",
        "daily_max_time_local",
        "observation_count",
        "existing_daily_max_c",
        "existing_observation_count",
        "source_name",
        "quality_flag",
        "original_merge_action",
        "notes",
    ]
    hourly_fields = [
        "icao",
        "local_date",
        "operation",
        "approval_state",
        "target_hourly_path",
        "timestamp_utc",
        "timestamp_local",
        "temperature_c",
        "dew_point_c",
        "pressure_hpa",
        "wind_speed",
        "wind_direction",
        "clouds",
        "visibility_m",
        "source_name",
        "source_quality",
        "raw_observation",
        "raw_path",
    ]
    if write:
        _write_csv(DAILY_PLAN_CSV_PATH, daily_plan, daily_fields)
        _write_csv(HOURLY_PLAN_CSV_PATH, hourly_plan, hourly_fields)
        PLAN_MD_PATH.write_text(render_markdown(daily_plan, hourly_plan, summaries), encoding="utf-8")
    return {"daily_plan": daily_plan, "hourly_plan": hourly_plan, "summaries": summaries}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build IEM ASOS dry-run merge plan.")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = run_plan(write=not args.no_write)
    print(f"daily_plan={len(result['daily_plan'])} hourly_plan={len(result['hourly_plan'])}")
    if not args.no_write:
        print(f"report={PLAN_MD_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
