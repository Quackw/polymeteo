#!/usr/bin/env python3
"""Validate fetched IEM ASOS raw files and build shadow-only previews.

This script does not overwrite Quant Memory archives. It parses raw monthly
IEM CSV files from ``data/raw/iem_asos`` and writes separate shadow artifacts
for review before any promotion decision.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


RAW_DIR = BASE_DIR / "data" / "raw" / "iem_asos"
SUMMARY_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_materialize_summary.csv"
SUMMARY_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_materialize_summary.md"
SHADOW_HOURLY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_hourly_preview.csv"
SHADOW_DAILY_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_shadow_daily_preview.csv"
MISSING = {"", "M", "NULL", "None", "none", "nan", "NaN"}

STATION_TZ = {
    "LLBG": "Asia/Jerusalem",
    "UUWW": "Europe/Moscow",
}


@dataclass(frozen=True)
class RawFileSummary:
    path: Path
    icao: str
    network: str
    rows: int
    usable_rows: int
    duplicate_rows: int
    missing_temp_rows: int
    invalid_time_rows: int
    first_utc: str
    last_utc: str
    status: str


HOURLY_FIELDS = [
    "icao",
    "network",
    "timestamp_utc",
    "timestamp_local",
    "local_date",
    "temp_c",
    "dewpoint_c",
    "wind_speed_kt",
    "wind_dir_deg",
    "pressure_hpa",
    "visibility_sm",
    "cloud_cover_category",
    "raw_metar",
    "source_name",
    "raw_path",
]

DAILY_FIELDS = [
    "icao",
    "local_date",
    "daily_max_c",
    "daily_max_time_local",
    "observation_count",
    "source_name",
]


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
    text = str(value or "").strip()
    if text in MISSING:
        return None
    try:
        val = float(text)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def _fmt_float(value: Any, digits: int = 1) -> str:
    val = _safe_float(value)
    if val is None:
        return ""
    return f"{val:.{digits}f}"


def _parse_utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            parsed = datetime.strptime(text.replace("Z", "+0000"), fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _utc_key(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(second=0, microsecond=0).isoformat().replace("+00:00", "Z")


def _cloud_cover(row: Dict[str, str]) -> str:
    for key in ("skyc1", "skyc2", "skyc3", "skyc4"):
        value = str(row.get(key) or "").strip().upper()
        if value and value not in MISSING:
            return value
    metar = str(row.get("metar") or "").upper()
    if "CAVOK" in metar:
        return "CAVOK"
    for token in ("OVC", "BKN", "SCT", "FEW", "CLR", "SKC"):
        if token in metar:
            return token
    return ""


def _raw_path_label(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return str(path)


def parse_raw_filename(path: Path) -> Tuple[str, str]:
    stem = path.stem
    match = re.match(r"(?P<icao>[a-z0-9]+)_(?P<network>.+)_\d{4}_\d{2}$", stem, re.IGNORECASE)
    if not match:
        return "", ""
    return match.group("icao").upper(), match.group("network")


def parse_raw_file(path: Path) -> Tuple[RawFileSummary, List[Dict[str, Any]]]:
    rows = _read_csv_rows(path)
    file_icao, file_network = parse_raw_filename(path)
    seen_keys: set[str] = set()
    hourly: List[Dict[str, Any]] = []
    duplicate_rows = 0
    missing_temp_rows = 0
    invalid_time_rows = 0
    first_utc: Optional[datetime] = None
    last_utc: Optional[datetime] = None

    for row in rows:
        icao = str(row.get("station") or file_icao).strip().upper()
        network = file_network
        dt_utc = _parse_utc(row.get("valid") or row.get("utc_valid"))
        temp = _safe_float(row.get("tmpc") or row.get("temperature_c") or row.get("temp_c"))
        if dt_utc is None:
            invalid_time_rows += 1
            continue
        if temp is None:
            missing_temp_rows += 1
            continue
        first_utc = min(first_utc, dt_utc) if first_utc else dt_utc
        last_utc = max(last_utc, dt_utc) if last_utc else dt_utc
        key = f"{icao}:{_utc_key(dt_utc)}"
        if key in seen_keys:
            duplicate_rows += 1
            continue
        seen_keys.add(key)
        tz_name = STATION_TZ.get(icao, "UTC")
        tz = ZoneInfo(tz_name) if ZoneInfo is not None else timezone.utc
        local_dt = dt_utc.astimezone(tz)
        hourly.append(
            {
                "icao": icao,
                "network": network,
                "timestamp_utc": _utc_key(dt_utc),
                "timestamp_local": local_dt.isoformat(timespec="minutes"),
                "local_date": local_dt.date().isoformat(),
                "temp_c": f"{temp:.1f}",
                "dewpoint_c": _fmt_float(row.get("dwpc"), 1),
                "wind_speed_kt": _fmt_float(row.get("sknt"), 1),
                "wind_dir_deg": _fmt_float(row.get("drct"), 0),
                "pressure_hpa": _fmt_float(row.get("mslp"), 1),
                "visibility_sm": _fmt_float(row.get("vsby"), 2),
                "cloud_cover_category": _cloud_cover(row),
                "raw_metar": str(row.get("metar") or "").strip(),
                "source_name": "IEM_ASOS_SHADOW",
                "raw_path": _raw_path_label(path),
            }
        )

    if not rows:
        status = "empty"
    elif invalid_time_rows or missing_temp_rows:
        status = "partial"
    else:
        status = "ok"
    summary = RawFileSummary(
        path=path,
        icao=file_icao or (hourly[0]["icao"] if hourly else ""),
        network=file_network,
        rows=len(rows),
        usable_rows=len(hourly),
        duplicate_rows=duplicate_rows,
        missing_temp_rows=missing_temp_rows,
        invalid_time_rows=invalid_time_rows,
        first_utc=_utc_key(first_utc) if first_utc else "",
        last_utc=_utc_key(last_utc) if last_utc else "",
        status=status,
    )
    return summary, hourly


def build_daily_preview(hourly_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for row in hourly_rows:
        grouped[(str(row.get("icao") or ""), str(row.get("local_date") or ""))].append(row)
    daily: List[Dict[str, Any]] = []
    for (icao, local_date), rows in sorted(grouped.items()):
        valid = [row for row in rows if _safe_float(row.get("temp_c")) is not None]
        if not valid:
            continue
        best = max(valid, key=lambda item: float(item["temp_c"]))
        daily.append(
            {
                "icao": icao,
                "local_date": local_date,
                "daily_max_c": best["temp_c"],
                "daily_max_time_local": best["timestamp_local"],
                "observation_count": len(valid),
                "source_name": "IEM_ASOS_SHADOW",
            }
        )
    return daily


def _date_span(rows: Sequence[Dict[str, Any]]) -> Tuple[str, str]:
    dates = sorted({str(row.get("local_date") or "") for row in rows if row.get("local_date")})
    if not dates:
        return "", ""
    return dates[0], dates[-1]


def summarize_by_station(hourly_rows: Sequence[Dict[str, Any]], daily_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    hourly_counts = Counter(str(row.get("icao") or "") for row in hourly_rows)
    daily_counts = Counter(str(row.get("icao") or "") for row in daily_rows)
    by_station: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in hourly_rows:
        by_station[str(row.get("icao") or "")].append(row)
    summaries: List[Dict[str, Any]] = []
    for icao in sorted(hourly_counts):
        first_date, last_date = _date_span(by_station[icao])
        summaries.append(
            {
                "icao": icao,
                "hourly_rows": hourly_counts[icao],
                "daily_rows": daily_counts[icao],
                "first_local_date": first_date,
                "last_local_date": last_date,
            }
        )
    return summaries


def render_markdown(
    file_summaries: Sequence[RawFileSummary],
    station_summaries: Sequence[Dict[str, Any]],
    *,
    total_size_bytes: int,
) -> str:
    ok = sum(1 for item in file_summaries if item.status == "ok")
    partial = sum(1 for item in file_summaries if item.status == "partial")
    empty = sum(1 for item in file_summaries if item.status == "empty")
    lines = [
        "# IEM ASOS Shadow Materialization",
        "",
        "Shadow-only validation. This does not overwrite live archives or change model decisions.",
        "",
        f"- Raw files: `{len(file_summaries)}`.",
        f"- Raw size: `{total_size_bytes / (1024 * 1024):.2f} MB`.",
        f"- File status: `{ok}` ok / `{partial}` partial / `{empty}` empty.",
        "",
        "## Station Preview",
        "",
        "| ICAO | Hourly rows | Daily rows | Local date span |",
        "| --- | ---: | ---: | --- |",
    ]
    for row in station_summaries:
        lines.append(
            f"| `{row['icao']}` | {row['hourly_rows']} | {row['daily_rows']} | "
            f"{row['first_local_date']} → {row['last_local_date']} |"
        )
    lines.extend(
        [
            "",
            "## Raw File Checks",
            "",
            "| File | Status | Rows | Usable | Missing temp | Duplicate | UTC span |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for item in file_summaries:
        lines.append(
            f"| `{_raw_path_label(item.path)}` | `{item.status}` | {item.rows} | {item.usable_rows} | "
            f"{item.missing_temp_rows} | {item.duplicate_rows} | {item.first_utc} → {item.last_utc} |"
        )
    lines.extend(
        [
            "",
            "## Promotion Rule",
            "",
            "Do not promote these rows into Quant Memory until a separate compare/merge report checks overlap against existing archives and keeps the source marked as backfill/support.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_materialize(raw_dir: Path = RAW_DIR, *, write: bool = True) -> Dict[str, Any]:
    raw_files = sorted(raw_dir.glob("*.csv"))
    all_hourly: List[Dict[str, Any]] = []
    file_summaries: List[RawFileSummary] = []
    for path in raw_files:
        summary, hourly_rows = parse_raw_file(path)
        file_summaries.append(summary)
        all_hourly.extend(hourly_rows)
    all_hourly = sorted(all_hourly, key=lambda row: (row["icao"], row["timestamp_utc"], row["raw_path"]))
    shadow_daily = build_daily_preview(all_hourly)
    station_summaries = summarize_by_station(all_hourly, shadow_daily)
    total_size = sum(path.stat().st_size for path in raw_files if path.exists())

    summary_rows = [
        {
            "raw_path": _raw_path_label(item.path),
            "icao": item.icao,
            "network": item.network,
            "status": item.status,
            "rows": item.rows,
            "usable_rows": item.usable_rows,
            "duplicate_rows": item.duplicate_rows,
            "missing_temp_rows": item.missing_temp_rows,
            "invalid_time_rows": item.invalid_time_rows,
            "first_utc": item.first_utc,
            "last_utc": item.last_utc,
        }
        for item in file_summaries
    ]
    if write:
        _write_csv(
            SUMMARY_CSV_PATH,
            summary_rows,
            [
                "raw_path",
                "icao",
                "network",
                "status",
                "rows",
                "usable_rows",
                "duplicate_rows",
                "missing_temp_rows",
                "invalid_time_rows",
                "first_utc",
                "last_utc",
            ],
        )
        _write_csv(SHADOW_HOURLY_PATH, all_hourly, HOURLY_FIELDS)
        _write_csv(SHADOW_DAILY_PATH, shadow_daily, DAILY_FIELDS)
        SUMMARY_MD_PATH.write_text(
            render_markdown(file_summaries, station_summaries, total_size_bytes=total_size),
            encoding="utf-8",
        )
    return {
        "raw_files": len(raw_files),
        "raw_size_bytes": total_size,
        "hourly_rows": len(all_hourly),
        "daily_rows": len(shadow_daily),
        "file_summaries": file_summaries,
        "station_summaries": station_summaries,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate IEM ASOS raw files and build shadow previews.")
    parser.add_argument("--raw-dir", default=str(RAW_DIR))
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    result = run_materialize(Path(args.raw_dir), write=not args.no_write)
    print(
        f"raw_files={result['raw_files']} raw_size_mb={result['raw_size_bytes'] / (1024 * 1024):.2f} "
        f"hourly={result['hourly_rows']} daily={result['daily_rows']}"
    )
    if not args.no_write:
        print(f"report={SUMMARY_MD_PATH}")
        print(f"hourly={SHADOW_HOURLY_PATH}")
        print(f"daily={SHADOW_DAILY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
