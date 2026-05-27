#!/usr/bin/env python3
"""Apply approved IEM ASOS auto-candidate merge rows.

This script only applies rows already marked as ``auto_candidate`` by the
dry-run merge plan. Manual-review and current-day deferred rows are ignored.
It creates backups before touching target archives and writes an audit report.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.iem_asos_dry_run_merge_plan import (  # noqa: E402
    DAILY_PLAN_CSV_PATH,
    HOURLY_PLAN_CSV_PATH,
)
from scripts.quant_memory_core import STATION_PROFILES  # noqa: E402


REPORT_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_auto_merge_report.md"
REPORT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_auto_merge_report.csv"
BACKUP_ROOT = BASE_DIR / "backups" / "iem_asos_auto_merge"
SUPPORT_SOURCE = "IEM_ASOS_BACKFILL_SUPPORT"


def _read_csv_rows(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    if not path.exists():
        return [], []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), [dict(row) for row in reader]


def _write_csv_rows(path: Path, fields: Sequence[str], rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _project_path(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return str(path)


def _resolve_project_path(path_text: str) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        return path
    return BASE_DIR / path


def _backup_file(path: Path, backup_dir: Path) -> Optional[str]:
    if not path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / path.relative_to(BASE_DIR)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return _project_path(target)


def _auto_rows(rows: Iterable[Dict[str, str]]) -> List[Dict[str, str]]:
    return [row for row in rows if row.get("approval_state") == "auto_candidate"]


def _daily_sort_key(row: Dict[str, Any]) -> str:
    return str(row.get("local_date") or "")


def _hourly_sort_key(row: Dict[str, Any]) -> Tuple[str, str, str]:
    return (
        str(row.get("timestamp_utc") or ""),
        str(row.get("timestamp_local") or ""),
        str(row.get("source_name") or ""),
    )


def _local_hour_key(timestamp_local: str) -> Optional[str]:
    text = str(timestamp_local or "").strip()
    if len(text) < 13:
        return None
    return text[:13]


def _coverage_stats(hourly_rows: Sequence[Dict[str, str]], icao: str, local_date: str) -> Tuple[int, str]:
    hours = {
        hour
        for row in hourly_rows
        if row.get("icao") == icao and row.get("local_date") == local_date
        for hour in [_local_hour_key(row.get("timestamp_local", ""))]
        if hour
    }
    covered = min(len(hours), 24)
    return covered, f"{covered / 24:.3f}"


def _daily_row_from_plan(
    fields: Sequence[str],
    plan_row: Dict[str, str],
    hourly_plan: Sequence[Dict[str, str]],
    existing: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    row = {field: (existing or {}).get(field, "") for field in fields}
    icao = str(plan_row.get("icao") or "")
    profile = STATION_PROFILES.get(icao)
    source_name = plan_row.get("source_name") or SUPPORT_SOURCE

    if "icao" in fields:
        row["icao"] = icao
    if "city" in fields and profile:
        row["city"] = profile.city
    row["local_date"] = plan_row.get("local_date", "")
    row["daily_max_c"] = plan_row.get("daily_max_c", "")
    row["daily_max_time_local"] = plan_row.get("daily_max_time_local", "")

    if "observation_count" in fields:
        row["observation_count"] = plan_row.get("observation_count", "")
    if "observations" in fields:
        row["observations"] = plan_row.get("observation_count", "")
    if "covered_hours" in fields or "coverage_ratio" in fields:
        covered, ratio = _coverage_stats(hourly_plan, icao, row["local_date"])
        if "covered_hours" in fields:
            row["covered_hours"] = str(covered)
        if "coverage_ratio" in fields:
            row["coverage_ratio"] = ratio
    if "quality_flag" in fields:
        row["quality_flag"] = plan_row.get("quality_flag") or "backfill_shadow"
    if "source" in fields:
        row["source"] = source_name
    if "source_names" in fields:
        row["source_names"] = source_name
    return row


def _should_fill_missing(existing: Dict[str, str]) -> bool:
    tmax = str(existing.get("daily_max_c") or "").strip()
    quality = str(existing.get("quality_flag") or "").strip()
    return not tmax or quality == "missing_day"


def apply_daily_rows(
    daily_plan: Sequence[Dict[str, str]],
    hourly_plan: Sequence[Dict[str, str]],
) -> List[Dict[str, Any]]:
    report: List[Dict[str, Any]] = []
    by_path: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in _auto_rows(daily_plan):
        by_path[row.get("target_daily_path", "")].append(row)

    for path_text, rows in sorted(by_path.items()):
        target = _resolve_project_path(path_text)
        fields, existing_rows = _read_csv_rows(target)
        if not fields:
            report.append({"target_path": path_text, "kind": "daily", "action": "skipped_missing_target", "rows": 0})
            continue
        by_date = {str(row.get("local_date") or ""): row for row in existing_rows}
        appended = 0
        filled = 0
        skipped = 0
        for plan_row in rows:
            local_date = str(plan_row.get("local_date") or "")
            existing = by_date.get(local_date)
            operation = plan_row.get("operation")
            if operation == "append_daily_and_hourly":
                if existing:
                    skipped += 1
                    continue
                new_row = _daily_row_from_plan(fields, plan_row, hourly_plan)
                existing_rows.append(new_row)
                by_date[local_date] = new_row
                appended += 1
            elif operation == "fill_daily_missing_tmax_and_add_hourly_support":
                if not existing or not _should_fill_missing(existing):
                    skipped += 1
                    continue
                updated = _daily_row_from_plan(fields, plan_row, hourly_plan, existing=existing)
                existing.update(updated)
                filled += 1
            else:
                skipped += 1
        existing_rows.sort(key=_daily_sort_key)
        if appended or filled:
            _write_csv_rows(target, fields, existing_rows)
        report.append(
            {
                "target_path": path_text,
                "kind": "daily",
                "action": "applied",
                "rows": appended + filled,
                "appended": appended,
                "filled": filled,
                "skipped": skipped,
            }
        )
    return report


def _hourly_row_from_plan(fields: Sequence[str], plan_row: Dict[str, str]) -> Dict[str, str]:
    mapping = {
        "timestamp_utc": "timestamp_utc",
        "timestamp_local": "timestamp_local",
        "temperature_c": "temperature_c",
        "dew_point_c": "dew_point_c",
        "pressure_hpa": "pressure_hpa",
        "wind_speed": "wind_speed",
        "wind_direction": "wind_direction",
        "clouds": "clouds",
        "visibility_m": "visibility_m",
        "source_name": "source_name",
        "source_quality": "source_quality",
        "raw_observation": "raw_observation",
    }
    row = {field: "" for field in fields}
    for field, source_field in mapping.items():
        if field in row:
            row[field] = plan_row.get(source_field, "")
    if "source_conflict" in row:
        row["source_conflict"] = ""
    if "missing_fields" in row:
        missing = [field for field in ("temperature_c", "dew_point_c", "pressure_hpa") if not row.get(field)]
        row["missing_fields"] = ";".join(missing)
    return row


def apply_hourly_rows(hourly_plan: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    report: List[Dict[str, Any]] = []
    by_path: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for row in _auto_rows(hourly_plan):
        by_path[row.get("target_hourly_path", "")].append(row)

    for path_text, rows in sorted(by_path.items()):
        target = _resolve_project_path(path_text)
        fields, existing_rows = _read_csv_rows(target)
        if not fields:
            report.append({"target_path": path_text, "kind": "hourly", "action": "skipped_missing_target", "rows": 0})
            continue
        existing_keys = {
            (str(row.get("timestamp_utc") or ""), str(row.get("source_name") or ""))
            for row in existing_rows
        }
        appended = 0
        skipped = 0
        for plan_row in rows:
            key = (str(plan_row.get("timestamp_utc") or ""), SUPPORT_SOURCE)
            if key in existing_keys:
                skipped += 1
                continue
            new_row = _hourly_row_from_plan(fields, plan_row)
            existing_rows.append(new_row)
            existing_keys.add(key)
            appended += 1
        existing_rows.sort(key=_hourly_sort_key)
        if appended:
            _write_csv_rows(target, fields, existing_rows)
        report.append(
            {
                "target_path": path_text,
                "kind": "hourly",
                "action": "applied",
                "rows": appended,
                "appended": appended,
                "skipped": skipped,
            }
        )
    return report


def _write_report(report_rows: Sequence[Dict[str, Any]], backup_dir: Path, dry_run: bool) -> None:
    fields = ["target_path", "kind", "action", "rows", "appended", "filled", "skipped", "backup_path"]
    REPORT_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    _write_csv_rows(REPORT_CSV_PATH, fields, report_rows)

    lines = [
        "# IEM ASOS Auto Merge Report",
        "",
        f"- Mode: `{'dry-run' if dry_run else 'applied'}`.",
        f"- Backup dir: `{_project_path(backup_dir)}`.",
        "",
        "| Target | Kind | Action | Rows | Appended | Filled | Skipped | Backup |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in report_rows:
        lines.append(
            f"| `{row.get('target_path', '')}` | {row.get('kind', '')} | `{row.get('action', '')}` | "
            f"{row.get('rows', 0)} | {row.get('appended', 0)} | {row.get('filled', 0)} | "
            f"{row.get('skipped', 0)} | `{row.get('backup_path', '')}` |"
        )
    REPORT_MD_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_apply(*, dry_run: bool = False, timestamp: Optional[str] = None) -> Dict[str, Any]:
    _, daily_plan = _read_csv_rows(DAILY_PLAN_CSV_PATH)
    _, hourly_plan = _read_csv_rows(HOURLY_PLAN_CSV_PATH)
    auto_daily = _auto_rows(daily_plan)
    auto_hourly = _auto_rows(hourly_plan)
    stamp = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = BACKUP_ROOT / stamp
    targets = sorted(
        {
            _resolve_project_path(row.get("target_daily_path", ""))
            for row in auto_daily
            if row.get("target_daily_path")
        }
        | {
            _resolve_project_path(row.get("target_hourly_path", ""))
            for row in auto_hourly
            if row.get("target_hourly_path")
        }
    )
    backup_by_path = {target: _backup_file(target, backup_dir) for target in targets}
    if dry_run:
        report_rows = [
            {
                "target_path": _project_path(target),
                "kind": "target",
                "action": "would_apply",
                "rows": "",
                "backup_path": backup_by_path.get(target) or "",
            }
            for target in targets
        ]
    else:
        report_rows = apply_daily_rows(daily_plan, hourly_plan) + apply_hourly_rows(hourly_plan)
        for row in report_rows:
            target = _resolve_project_path(str(row.get("target_path") or ""))
            row["backup_path"] = backup_by_path.get(target) or ""
    _write_report(report_rows, backup_dir, dry_run)
    return {
        "auto_daily": len(auto_daily),
        "auto_hourly": len(auto_hourly),
        "targets": len(targets),
        "backup_dir": backup_dir,
        "report_rows": report_rows,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Apply IEM ASOS auto-candidate merge plan.")
    parser.add_argument("--dry-run", action="store_true", help="Create backups/report but do not modify target archives.")
    args = parser.parse_args(argv)
    result = run_apply(dry_run=args.dry_run)
    print(
        "auto_daily={auto_daily} auto_hourly={auto_hourly} targets={targets} report={report}".format(
            auto_daily=result["auto_daily"],
            auto_hourly=result["auto_hourly"],
            targets=result["targets"],
            report=REPORT_MD_PATH,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
