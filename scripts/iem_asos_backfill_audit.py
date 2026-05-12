#!/usr/bin/env python3
"""Audit local ASOS/METAR archives and prepare a safe IEM backfill plan.

This script is deliberately read-only for live forecast/trading state. It
summarizes the local hourly/daily archives used by Quant Memory and writes a
monthly IEM ASOS request plan that can be fetched later in controlled batches.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence
from urllib.parse import urlencode

import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES  # noqa: E402


IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
DEFAULT_START_DATE = date(2023, 1, 1)
DEFAULT_END_DATE = date.today()
REPORT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_archive_audit.csv"
REPORT_MD_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_archive_audit.md"
PLAN_CSV_PATH = BASE_DIR / "reports" / "analysis" / "iem_asos_backfill_plan.csv"


@dataclass(frozen=True)
class IemStationConfig:
    icao: str
    city: str
    iem_station: str
    network_candidates: Sequence[str]
    hourly_path: Path
    daily_path: Path


IEM_STATIONS: Sequence[IemStationConfig] = (
    IemStationConfig("UUWW", "Moscow", "UUWW", ("RU__ASOS", "RU_ASOS"), STATION_PROFILES["UUWW"].hourly_path, STATION_PROFILES["UUWW"].daily_path),
    IemStationConfig("LLBG", "Tel Aviv", "LLBG", ("IL__ASOS", "IL_ASOS"), STATION_PROFILES["LLBG"].hourly_path, STATION_PROFILES["LLBG"].daily_path),
    IemStationConfig("LTFM", "Istanbul", "LTFM", ("TR__ASOS", "TR_ASOS"), STATION_PROFILES["LTFM"].hourly_path, STATION_PROFILES["LTFM"].daily_path),
    IemStationConfig("EGLC", "London", "EGLC", ("GB__ASOS", "GB_ASOS", "UK__ASOS"), STATION_PROFILES["EGLC"].hourly_path, STATION_PROFILES["EGLC"].daily_path),
    IemStationConfig("ZSPD", "Shanghai", "ZSPD", ("CN__ASOS", "CN_ASOS"), STATION_PROFILES["ZSPD"].hourly_path, STATION_PROFILES["ZSPD"].daily_path),
    IemStationConfig("RJTT", "Tokyo", "RJTT", ("JP__ASOS", "JP_ASOS"), STATION_PROFILES["RJTT"].hourly_path, STATION_PROFILES["RJTT"].daily_path),
    IemStationConfig("RKPK", "Busan", "RKPK", ("KR__ASOS", "KR_ASOS"), STATION_PROFILES["RKPK"].hourly_path, STATION_PROFILES["RKPK"].daily_path),
    IemStationConfig("EDDM", "Munich", "EDDM", ("DE__ASOS", "DE_ASOS"), STATION_PROFILES["EDDM"].hourly_path, STATION_PROFILES["EDDM"].daily_path),
    # Paris markets are currently modeled with the LFPB historical archive.
    IemStationConfig("LFPG", "Paris", "LFPB", ("FR__ASOS", "FR_ASOS"), STATION_PROFILES["LFPB"].hourly_path, STATION_PROFILES["LFPB"].daily_path),
    IemStationConfig("EPWA", "Warsaw", "EPWA", ("PL__ASOS", "PL_ASOS"), STATION_PROFILES["EPWA"].hourly_path, STATION_PROFILES["EPWA"].daily_path),
    IemStationConfig("EHAM", "Amsterdam", "EHAM", ("NL__ASOS", "NL_ASOS"), STATION_PROFILES["EHAM"].hourly_path, STATION_PROFILES["EHAM"].daily_path),
    IemStationConfig("LEMD", "Madrid", "LEMD", ("ES__ASOS", "ES_ASOS"), STATION_PROFILES["LEMD"].hourly_path, STATION_PROFILES["LEMD"].daily_path),
    IemStationConfig("LTAC", "Ankara", "LTAC", ("TR__ASOS", "TR_ASOS"), STATION_PROFILES["LTAC"].hourly_path, STATION_PROFILES["LTAC"].daily_path),
    IemStationConfig("EFHK", "Helsinki", "EFHK", ("FI__ASOS", "FI_ASOS"), STATION_PROFILES["EFHK"].hourly_path, STATION_PROFILES["EFHK"].daily_path),
)


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def _safe_float(value: object) -> Optional[float]:
    try:
        if value in (None, "", "—"):
            return None
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _parse_date(value: object) -> Optional[date]:
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _first_present(row: Dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def _date_from_hourly_row(row: Dict[str, str]) -> Optional[date]:
    return _parse_date(
        _first_present(row, ("timestamp_local", "valid", "utc_valid", "timestamp_utc"))
    )


def _date_from_daily_row(row: Dict[str, str]) -> Optional[date]:
    return _parse_date(_first_present(row, ("local_date", "date")))


def _pct(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return round(float(numerator) / float(denominator), 4)


def _source_counter(rows: Sequence[Dict[str, str]]) -> Counter:
    counter: Counter = Counter()
    for row in rows:
        source = str(row.get("source_name") or row.get("source") or "").strip() or "unknown"
        counter[source] += 1
    return counter


def summarize_station(config: IemStationConfig, *, as_of_date: date = DEFAULT_END_DATE) -> Dict[str, Any]:
    hourly = _read_csv_rows(config.hourly_path)
    daily = _read_csv_rows(config.daily_path)
    hourly_dates = sorted({parsed for row in hourly if (parsed := _date_from_hourly_row(row))})
    daily_dates = sorted({parsed for row in daily if (parsed := _date_from_daily_row(row))})
    source_counts = _source_counter(hourly)
    iem_rows = sum(count for source, count in source_counts.items() if "IEM_ASOS" in source)
    temp_rows = sum(1 for row in hourly if _safe_float(row.get("temperature_c") or row.get("temp_c") or row.get("tmpc")) is not None)
    daily_anchor_rows = sum(1 for row in daily if _safe_float(row.get("anchor_tmax_c") or row.get("anchor_tmax")) is not None)
    daily_forecast_error_rows = sum(1 for row in daily if _safe_float(row.get("forecast_error_c") or row.get("forecast_error")) is not None)
    daily_ok_rows = sum(
        1
        for row in daily
        if _safe_float(row.get("daily_max_c") or row.get("tmax_lfpb") or row.get("tmax_ltfm")) is not None
    )
    first_date = min(hourly_dates or daily_dates, default=None)
    last_date = max(hourly_dates or daily_dates, default=None)
    expected_days = ((last_date - first_date).days + 1) if first_date and last_date else 0
    expected_days_to_as_of = ((as_of_date - first_date).days + 1) if first_date and as_of_date >= first_date else 0
    freshness_gap_days = max((as_of_date - last_date).days, 0) if last_date else None
    source_summary = ";".join(f"{source}:{count}" for source, count in source_counts.most_common(4))
    if not hourly:
        archive_status = "missing_hourly"
    elif _pct(daily_ok_rows, expected_days) >= 0.9 and _pct(temp_rows, len(hourly)) >= 0.95:
        archive_status = "stale_ready" if freshness_gap_days is not None and freshness_gap_days > 30 else "ready"
    elif daily_ok_rows >= 365 and temp_rows >= 1000:
        archive_status = "partial"
    else:
        archive_status = "weak"

    return {
        "icao": config.icao,
        "city": config.city,
        "iem_station": config.iem_station,
        "network_candidates": ";".join(config.network_candidates),
        "hourly_path": str(config.hourly_path.relative_to(BASE_DIR)) if config.hourly_path.is_absolute() and config.hourly_path.is_relative_to(BASE_DIR) else str(config.hourly_path),
        "daily_path": str(config.daily_path.relative_to(BASE_DIR)) if config.daily_path.is_absolute() and config.daily_path.is_relative_to(BASE_DIR) else str(config.daily_path),
        "archive_status": archive_status,
        "hourly_rows": len(hourly),
        "temperature_rows": temp_rows,
        "temperature_row_rate": _pct(temp_rows, len(hourly)),
        "iem_rows": iem_rows,
        "iem_row_rate": _pct(iem_rows, len(hourly)),
        "daily_rows": len(daily),
        "daily_tmax_rows": daily_ok_rows,
        "daily_tmax_coverage": _pct(daily_ok_rows, expected_days),
        "daily_tmax_coverage_to_as_of": _pct(daily_ok_rows, expected_days_to_as_of),
        "daily_anchor_rows": daily_anchor_rows,
        "daily_anchor_rate": _pct(daily_anchor_rows, len(daily)),
        "daily_forecast_error_rows": daily_forecast_error_rows,
        "first_date": first_date.isoformat() if first_date else "",
        "last_date": last_date.isoformat() if last_date else "",
        "expected_days": expected_days,
        "expected_days_to_as_of": expected_days_to_as_of,
        "freshness_gap_days": freshness_gap_days if freshness_gap_days is not None else "",
        "source_summary": source_summary,
    }


def _month_starts(start: date, end: date) -> List[date]:
    months: List[date] = []
    current = date(start.year, start.month, 1)
    while current <= end:
        months.append(current)
        current = date(current.year + 1, 1, 1) if current.month == 12 else date(current.year, current.month + 1, 1)
    return months


def _next_month(day: date) -> date:
    return date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)


def build_iem_url(config: IemStationConfig, network: str, start: date, end: date) -> str:
    # urlencode needs a list of tuples for repeated data= parameters.
    query_items = [
        ("station", config.iem_station),
        ("network", network),
        ("data", "tmpc"),
        ("data", "dwpc"),
        ("data", "mslp"),
        ("data", "sknt"),
        ("data", "drct"),
        ("data", "vsby"),
        ("data", "skyc1"),
        ("data", "skyc2"),
        ("data", "skyc3"),
        ("data", "metar"),
        ("year1", str(start.year)),
        ("month1", str(start.month)),
        ("day1", str(start.day)),
        ("year2", str(end.year)),
        ("month2", str(end.month)),
        ("day2", str(end.day)),
        ("tz", "Etc/UTC"),
        ("format", "onlycomma"),
        ("latlon", "yes"),
        ("elev", "yes"),
        ("missing", "empty"),
        ("trace", "null"),
        ("direct", "no"),
        ("report_type", "1"),
        ("report_type", "2"),
    ]
    return f"{IEM_ASOS_URL}?{urlencode(query_items)}"


def build_backfill_plan(
    configs: Sequence[IemStationConfig],
    *,
    start_date: date,
    end_date: date,
) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for config in configs:
        for month_start in _month_starts(start_date, end_date):
            month_end = min(_next_month(month_start), end_date)
            for network_index, network in enumerate(config.network_candidates, start=1):
                rows.append(
                    {
                        "icao": config.icao,
                        "city": config.city,
                        "iem_station": config.iem_station,
                        "network": network,
                        "network_priority": str(network_index),
                        "start_date": month_start.isoformat(),
                        "end_date_exclusive": month_end.isoformat(),
                        "output_hint": f"data/raw/iem_asos/{config.icao.lower()}_{network}_{month_start.year}_{month_start.month:02d}.csv",
                        "url": build_iem_url(config, network, month_start, month_end),
                    }
                )
    return rows


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def render_markdown(audit_rows: Sequence[Dict[str, Any]], plan_rows: Sequence[Dict[str, str]]) -> str:
    ready = sum(1 for row in audit_rows if row.get("archive_status") == "ready")
    stale_ready = sum(1 for row in audit_rows if row.get("archive_status") == "stale_ready")
    partial = sum(1 for row in audit_rows if row.get("archive_status") == "partial")
    weak = sum(1 for row in audit_rows if row.get("archive_status") in {"weak", "missing_hourly"})
    lines = [
        "# IEM ASOS Archive Audit",
        "",
        "Shadow-only data audit. This report does not change live forecasts, alerts, or BUY/WAIT/NO decisions.",
        "",
        f"- Stations audited: `{len(audit_rows)}`.",
        f"- Archive status: `{ready}` ready / `{stale_ready}` stale-ready / `{partial}` partial / `{weak}` weak or missing.",
        f"- Monthly IEM request rows prepared: `{len(plan_rows)}`.",
        "",
        "| ICAO | City | Status | Hourly rows | IEM support | Daily Tmax | Anchor rows | Freshness | Date span |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in audit_rows:
        lines.append(
            f"| `{row['icao']}` | {row['city']} | `{row['archive_status']}` | "
            f"{row['hourly_rows']} | {float(row['iem_row_rate']):.1%} | "
            f"{row['daily_tmax_rows']}/{row['expected_days']} | {row['daily_anchor_rows']} | "
            f"{row['freshness_gap_days']}d | "
            f"{row['first_date']} → {row['last_date']} |"
        )
    lines.extend(
        [
            "",
            "## How To Use",
            "",
            "1. Use `iem_asos_backfill_plan.csv` as the controlled fetch queue.",
            "2. Fetch one station/month/network at a time to avoid IEM rate limits.",
            "3. Materialize fetched raw files into the existing hourly/daily archive format before any model use.",
            "4. Keep new data shadow-only until archive quality and settlement cross-checks pass.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_audit(
    *,
    start_date: date = DEFAULT_START_DATE,
    end_date: date = DEFAULT_END_DATE,
    write: bool = True,
) -> Dict[str, Any]:
    audit_rows = [summarize_station(config, as_of_date=end_date) for config in IEM_STATIONS]
    plan_rows = build_backfill_plan(IEM_STATIONS, start_date=start_date, end_date=end_date)
    if write:
        _write_csv(
            REPORT_CSV_PATH,
            audit_rows,
            [
                "icao",
                "city",
                "iem_station",
                "network_candidates",
                "archive_status",
                "hourly_rows",
                "temperature_rows",
                "temperature_row_rate",
                "iem_rows",
                "iem_row_rate",
                "daily_rows",
                "daily_tmax_rows",
                "daily_tmax_coverage",
                "daily_tmax_coverage_to_as_of",
                "daily_anchor_rows",
                "daily_anchor_rate",
                "daily_forecast_error_rows",
                "first_date",
                "last_date",
                "expected_days",
                "expected_days_to_as_of",
                "freshness_gap_days",
                "source_summary",
                "hourly_path",
                "daily_path",
            ],
        )
        _write_csv(
            PLAN_CSV_PATH,
            plan_rows,
            ["icao", "city", "iem_station", "network", "network_priority", "start_date", "end_date_exclusive", "output_hint", "url"],
        )
        REPORT_MD_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_MD_PATH.write_text(render_markdown(audit_rows, plan_rows), encoding="utf-8")
    return {
        "audit_rows": audit_rows,
        "plan_rows": plan_rows,
        "report_csv": str(REPORT_CSV_PATH),
        "report_md": str(REPORT_MD_PATH),
        "plan_csv": str(PLAN_CSV_PATH),
    }


def _parse_date_arg(value: str) -> date:
    return date.fromisoformat(value)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Polymeteo ASOS archives and prepare an IEM backfill plan.")
    parser.add_argument("--start-date", type=_parse_date_arg, default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", type=_parse_date_arg, default=DEFAULT_END_DATE)
    parser.add_argument("--no-write", action="store_true", help="Run audit without writing report artifacts.")
    args = parser.parse_args(argv)
    result = run_audit(start_date=args.start_date, end_date=args.end_date, write=not args.no_write)
    audit_rows = result["audit_rows"]
    ready = sum(1 for row in audit_rows if row.get("archive_status") == "ready")
    print(f"stations={len(audit_rows)} ready={ready} plan_rows={len(result['plan_rows'])}")
    if not args.no_write:
        print(f"report={result['report_md']}")
        print(f"plan={result['plan_csv']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
