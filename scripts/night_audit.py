#!/usr/bin/env python3
from __future__ import annotations

"""
Nightly health and bug audit for Polymeteo shadow operations.

Read-only diagnostic script. It inspects runtime logs and day_state quality
grades, then prints a compact operator-grade summary.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import LOGS_DIR, data_file


RUNTIME_LOG = LOGS_DIR / "runtime.log"
BOT_MANUAL_LOG = LOGS_DIR / "bot_manual.log"
DAY_STATE_PATH = data_file("day_state.json")
ERROR_MARKERS = ("ERROR", "Exception", "Traceback", "CRITICAL")
FALLBACK_MARKERS = (
    "NOAA txt",
    "CheckWX",
    "fallback",
    "legacy_fallback_used=true",
    "резерв",
)


def _parse_log_timestamp(line: str) -> Optional[datetime]:
    match = re.match(r"\[(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) UTC\]", line)
    if not match:
        return None
    try:
        return datetime.strptime(match.group("ts"), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _read_recent_log_lines(path: Path, since: datetime) -> List[str]:
    if not path.exists():
        return []
    lines: List[str] = []
    try:
        all_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    for line in all_lines:
        ts = _parse_log_timestamp(line)
        if ts is not None and ts < since:
            continue
        lines.append(line)
    return lines


def _load_day_state() -> Dict[str, Any]:
    try:
        payload = json.loads(DAY_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _quality_grade(station_payload: Mapping[str, Any]) -> str:
    qc = station_payload.get("last_source_qc_info")
    if isinstance(qc, Mapping):
        grade = str(qc.get("source_quality_grade") or "").strip().upper()
        if grade:
            return grade
    return ""


def _last_metar_source(station_payload: Mapping[str, Any]) -> str:
    for key in ("last_good_metar_source", "metar_source"):
        value = str(station_payload.get(key) or "").strip()
        if value:
            return value
    metar = station_payload.get("last_good_metar")
    if isinstance(metar, Mapping):
        return str(metar.get("source") or "").strip()
    return ""


def _fallback_source_rows(day_state: Mapping[str, Any]) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for icao, payload in sorted(day_state.items()):
        if not isinstance(payload, Mapping):
            continue
        source = _last_metar_source(payload)
        lowered = source.lower()
        if source and ("noaa" in lowered or "checkwx" in lowered or "fallback" in lowered or "резерв" in lowered):
            rows.append((str(icao), source))
    return rows


def _bad_grade_rows(day_state: Mapping[str, Any]) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for icao, payload in sorted(day_state.items()):
        if not isinstance(payload, Mapping):
            continue
        grade = _quality_grade(payload)
        if grade in {"D", "F"}:
            rows.append((str(icao), grade))
    return rows


def _count_markers(lines: Iterable[str], markers: Sequence[str]) -> Tuple[int, Counter]:
    counter: Counter = Counter()
    total = 0
    for line in lines:
        for marker in markers:
            if marker in line:
                total += 1
                counter[marker] += 1
    return total, counter


def _sample_errors(lines: Iterable[str], limit: int = 8) -> List[str]:
    samples = [line for line in lines if any(marker in line for marker in ERROR_MARKERS)]
    return samples[-limit:]


def run_audit(hours: int = 24) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    runtime_lines = _read_recent_log_lines(RUNTIME_LOG, since)
    bot_lines = _read_recent_log_lines(BOT_MANUAL_LOG, since)
    all_lines = runtime_lines + bot_lines
    day_state = _load_day_state()

    error_total, error_counter = _count_markers(all_lines, ERROR_MARKERS)
    fallback_total, fallback_counter = _count_markers(all_lines, FALLBACK_MARKERS)
    fallback_rows = _fallback_source_rows(day_state)
    bad_grade_rows = _bad_grade_rows(day_state)

    return {
        "generated_at_utc": now.isoformat(timespec="seconds"),
        "window_hours": int(hours),
        "log_paths": [str(RUNTIME_LOG), str(BOT_MANUAL_LOG)],
        "runtime_log_lines": len(runtime_lines),
        "bot_log_lines": len(bot_lines),
        "error_total": error_total,
        "error_breakdown": dict(error_counter),
        "error_samples": _sample_errors(all_lines),
        "fallback_marker_total": fallback_total,
        "fallback_marker_breakdown": dict(fallback_counter),
        "fallback_station_count": len(fallback_rows),
        "fallback_stations": fallback_rows,
        "bad_grade_count": len(bad_grade_rows),
        "bad_grade_stations": bad_grade_rows,
        "station_count": len(day_state),
    }


def _print_report(report: Mapping[str, Any]) -> None:
    status = "HEALTHY"
    if report.get("bad_grade_count") or report.get("error_total"):
        status = "WATCH"
    print("=" * 86)
    print(f"NIGHT AUDIT | status={status} | window={report.get('window_hours')}h")
    print("=" * 86)
    print(f"Generated UTC: {report.get('generated_at_utc')}")
    print(f"Stations checked: {report.get('station_count')}")
    print(f"Log lines scanned: runtime={report.get('runtime_log_lines')} bot={report.get('bot_log_lines')}")
    print()
    print("1. Errors / Exceptions")
    print(f"   total={report.get('error_total')} breakdown={report.get('error_breakdown')}")
    samples = report.get("error_samples") or []
    if samples:
        print("   recent samples:")
        for line in samples:
            print(f"   - {line[:240]}")
    else:
        print("   recent samples: none")
    print()
    print("2. Fallback Source Usage")
    print(f"   log marker total={report.get('fallback_marker_total')} breakdown={report.get('fallback_marker_breakdown')}")
    rows = report.get("fallback_stations") or []
    if rows:
        print("   current station fallback sources:")
        for icao, source in rows:
            print(f"   - {icao}: {source}")
    else:
        print("   current station fallback sources: none")
    print()
    print("3. Source Quality Grades D/F")
    bad_rows = report.get("bad_grade_stations") or []
    if bad_rows:
        for icao, grade in bad_rows:
            print(f"   - {icao}: grade {grade}")
    else:
        print("   none")
    print("=" * 86)


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run read-only nightly Polymeteo health audit.")
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of the human report.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = run_audit(hours=args.hours)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
