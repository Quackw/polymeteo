#!/usr/bin/env python3
"""Scoped IEM daily truth backfill for missed-opportunity diagnostics.

This script is intentionally narrow: it fills station daily max series for a
specific date/ICAO allowlist so weather_brain_truth_audit can score paper-seen
rows. It does not touch gates, Telegram, live flags, risk limits, or orders.
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES  # noqa: E402


IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
USER_AGENT = "Polymeteo-PriorityTruthBackfill/1.0"
BACKUP_ROOT = BASE_DIR / "backups" / "priority_truth_backfill"
REPORT_CSV = BASE_DIR / "reports" / "analysis" / "weather_brain_priority_truth_backfill_report.csv"
REPORT_MD = BASE_DIR / "reports" / "analysis" / "weather_brain_priority_truth_backfill_report.md"


@dataclass(frozen=True)
class StationBackfillConfig:
    icao: str
    timezone_name: str
    networks: tuple[str, ...]


STATION_CONFIGS: dict[str, StationBackfillConfig] = {
    "CYYZ": StationBackfillConfig("CYYZ", "America/Toronto", ("ON_ASOS", "CA_ASOS")),
    "KORD": StationBackfillConfig("KORD", "America/Chicago", ("IL_ASOS",)),
    "KLAX": StationBackfillConfig("KLAX", "America/Los_Angeles", ("CA_ASOS",)),
    "KAUS": StationBackfillConfig("KAUS", "America/Chicago", ("TX_ASOS",)),
    "KDAL": StationBackfillConfig("KDAL", "America/Chicago", ("TX_ASOS",)),
    "KHOU": StationBackfillConfig("KHOU", "America/Chicago", ("TX_ASOS",)),
    "KSFO": StationBackfillConfig("KSFO", "America/Los_Angeles", ("CA_ASOS",)),
    "KSEA": StationBackfillConfig("KSEA", "America/Los_Angeles", ("WA_ASOS",)),
    "MMMX": StationBackfillConfig("MMMX", "America/Mexico_City", ("MX_ASOS",)),
    "EPWA": StationBackfillConfig("EPWA", "Europe/Warsaw", ("PL_ASOS", "PL__ASOS")),
    "KBKF": StationBackfillConfig("KBKF", "America/Denver", ("CO_ASOS",)),
    "RJTT": StationBackfillConfig("RJTT", "Asia/Tokyo", ("JP_ASOS", "JP__ASOS")),
    "WMKK": StationBackfillConfig("WMKK", "Asia/Kuala_Lumpur", ("MY_ASOS", "MY__ASOS")),
    "ZGSZ": StationBackfillConfig("ZGSZ", "Asia/Shanghai", ("CN_ASOS", "CN__ASOS")),
}


def parse_date(value: str) -> date:
    return date.fromisoformat(value[:10])


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.exists():
        return [], []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), [dict(row) for row in reader]


def write_csv_rows(path: Path, fields: Sequence[str], rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def safe_float(value: Any) -> float | None:
    if value in (None, "", "M", "NA", "null"):
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def build_iem_url(*, station: str, network: str, start: date, end_exclusive: date) -> str:
    query_items = [
        ("station", station),
        ("network", network),
        ("data", "tmpc"),
        ("year1", str(start.year)),
        ("month1", str(start.month)),
        ("day1", str(start.day)),
        ("year2", str(end_exclusive.year)),
        ("month2", str(end_exclusive.month)),
        ("day2", str(end_exclusive.day)),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("latlon", "no"),
        ("elev", "no"),
        ("missing", "empty"),
        ("trace", "null"),
        ("direct", "no"),
        ("report_type", "1"),
        ("report_type", "2"),
    ]
    return f"{IEM_ASOS_URL}?{urllib.parse.urlencode(query_items)}"


def fetch_iem_rows(*, station: str, network: str, target_date: date, timeout_sec: int) -> list[dict[str, str]]:
    start = target_date - timedelta(days=1)
    end_exclusive = target_date + timedelta(days=2)
    request = urllib.request.Request(
        build_iem_url(station=station, network=network, start=start, end_exclusive=end_exclusive),
        headers={"User-Agent": USER_AGENT},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_sec) as response:  # noqa: S310 - trusted fixed IEM URL.
            text = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            return []
        raise
    if "Too many requests" in text or "<html" in text.lower():
        return []
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    reader = csv.DictReader(lines)
    return [dict(row) for row in reader]


def local_daily_max(rows: Iterable[dict[str, str]], *, target_date: date, timezone_name: str) -> tuple[float | None, str, int]:
    tz = ZoneInfo(timezone_name)
    best_temp: float | None = None
    best_local = ""
    count = 0
    for row in rows:
        temp = safe_float(row.get("tmpc"))
        valid = str(row.get("valid") or "").strip()
        if temp is None or not valid:
            continue
        try:
            valid_utc = datetime.fromisoformat(valid.replace(" ", "T")).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        valid_local = valid_utc.astimezone(tz)
        if valid_local.date() != target_date:
            continue
        count += 1
        if best_temp is None or temp > best_temp:
            best_temp = temp
            best_local = valid_local.strftime("%Y-%m-%d %H:%M %Z")
    return best_temp, best_local, count


def backup_file(path: Path, run_id: str) -> str:
    if not path.exists():
        return ""
    backup = BACKUP_ROOT / run_id / path.relative_to(BASE_DIR)
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, backup)
    return str(backup.relative_to(BASE_DIR))


def ensure_fields(fields: list[str]) -> list[str]:
    base = fields or ["icao", "city", "local_date", "daily_max_c", "daily_max_time_local", "observation_count", "source"]
    for field in ["icao", "city", "local_date", "daily_max_c", "daily_max_time_local", "observation_count", "source"]:
        if field not in base:
            base.append(field)
    return base


def apply_daily_row(*, icao: str, target_date: date, daily_max_c: float, best_time: str, observation_count: int, execute: bool) -> dict[str, Any]:
    profile = STATION_PROFILES.get(icao)
    if profile is None:
        return {"icao": icao, "status": "missing_station_profile", "rows": 0}
    fields, rows = read_csv_rows(profile.daily_path)
    fields = ensure_fields(fields)
    by_date = {str(row.get("local_date") or row.get(profile.daily_date_column) or ""): row for row in rows}
    existing = by_date.get(target_date.isoformat())
    action = "would_update" if existing else "would_append"
    if execute:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = backup_file(profile.daily_path, run_id)
        row = existing or {field: "" for field in fields}
        row.update(
            {
                "icao": icao,
                "city": profile.city,
                "local_date": target_date.isoformat(),
                "daily_max_c": f"{daily_max_c:.1f}",
                "daily_max_time_local": best_time,
                "observation_count": str(observation_count),
                "source": "IEM_ASOS_PRIORITY_TRUTH_BACKFILL",
            }
        )
        if not existing:
            rows.append(row)
        rows.sort(key=lambda item: str(item.get("local_date") or ""))
        write_csv_rows(profile.daily_path, fields, rows)
        action = "updated" if existing else "appended"
    else:
        backup = ""
    return {
        "icao": icao,
        "city": profile.city,
        "daily_path": str(profile.daily_path.relative_to(BASE_DIR)),
        "local_date": target_date.isoformat(),
        "daily_max_c": f"{daily_max_c:.1f}",
        "daily_max_time_local": best_time,
        "observation_count": observation_count,
        "status": action,
        "backup_path": backup,
    }


def run_backfill(*, target_date: date, icaos: Sequence[str], execute: bool, timeout_sec: int, delay_sec: float) -> list[dict[str, Any]]:
    report: list[dict[str, Any]] = []
    for index, icao in enumerate(icaos):
        normalized = icao.strip().upper()
        config = STATION_CONFIGS.get(normalized)
        if config is None:
            report.append({"icao": normalized, "status": "missing_backfill_config"})
            continue
        chosen_network = ""
        fetch_error = ""
        fetched_rows: list[dict[str, str]] = []
        for network in config.networks:
            try:
                fetched_rows = fetch_iem_rows(
                    station=config.icao,
                    network=network,
                    target_date=target_date,
                    timeout_sec=timeout_sec,
                )
            except (TimeoutError, urllib.error.URLError) as exc:
                fetch_error = f"{type(exc).__name__}: {exc}"
                fetched_rows = []
                continue
            if fetched_rows:
                chosen_network = network
                break
        daily_max, best_time, count = local_daily_max(
            fetched_rows,
            target_date=target_date,
            timezone_name=config.timezone_name,
        )
        if daily_max is None:
            report.append(
                {
                    "icao": normalized,
                    "local_date": target_date.isoformat(),
                    "status": "fetch_error" if fetch_error and not chosen_network else "no_iem_temperature_rows",
                    "selected_network": chosen_network,
                    "observation_count": count,
                    "error": fetch_error,
                }
            )
            continue
        row = apply_daily_row(
            icao=normalized,
            target_date=target_date,
            daily_max_c=daily_max,
            best_time=best_time,
            observation_count=count,
            execute=execute,
        )
        row["selected_network"] = chosen_network
        row["timezone"] = config.timezone_name
        report.append(row)
        if index < len(icaos) - 1 and delay_sec > 0:
            time.sleep(delay_sec)
    return report


def write_report(rows: Sequence[dict[str, Any]], *, execute: bool) -> None:
    fields = [
        "icao",
        "city",
        "local_date",
        "status",
        "daily_max_c",
        "daily_max_time_local",
        "observation_count",
        "selected_network",
        "timezone",
        "daily_path",
        "backup_path",
        "error",
    ]
    write_csv_rows(REPORT_CSV, fields, rows)
    lines = [
        "# Weather Brain Priority Truth Backfill",
        "",
        f"- Mode: `{'execute' if execute else 'dry-run'}`",
        f"- Rows: `{len(rows)}`",
        "",
        "| ICAO | Date | Status | Tmax C | Time | Obs | Network |",
        "| --- | --- | --- | ---: | --- | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('icao')}` | {row.get('local_date')} | `{row.get('status')}` | "
            f"{row.get('daily_max_c') or ''} | {row.get('daily_max_time_local') or ''} | "
            f"{row.get('observation_count') or ''} | {row.get('selected_network') or ''} |"
        )
    REPORT_MD.parent.mkdir(parents=True, exist_ok=True)
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill scoped daily truth for missed-opportunity closeout.")
    parser.add_argument("--date", required=True, type=parse_date)
    parser.add_argument("--icao", default=",".join(STATION_CONFIGS), help="Comma-separated ICAO allowlist.")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--timeout-sec", type=int, default=60)
    parser.add_argument("--delay-sec", type=float, default=4.0)
    args = parser.parse_args(argv)
    icaos = [item.strip().upper() for item in args.icao.split(",") if item.strip()]
    report = run_backfill(
        target_date=args.date,
        icaos=icaos,
        execute=bool(args.execute),
        timeout_sec=args.timeout_sec,
        delay_sec=args.delay_sec,
    )
    write_report(report, execute=bool(args.execute))
    print(
        "weather_brain_priority_truth_backfill "
        + {
            True: "execute",
            False: "dry_run",
        }[bool(args.execute)]
        + f" rows={len(report)} statuses="
        + ",".join(sorted({str(row.get("status")) for row in report}))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
