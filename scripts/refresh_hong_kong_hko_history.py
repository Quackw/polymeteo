#!/usr/bin/env python3
from __future__ import annotations

"""Refresh Hong Kong HKO settlement history and HKA airport comparator.

Polymarket's Hong Kong weather markets resolve on the Hong Kong Observatory
Daily Extract field "Absolute Daily Max", not on VHHH/HKA airport METAR.
"""

import argparse
import csv
import io
import json
import math
import sys
import urllib.parse
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from core.project_runtime import fetch_text


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RAW_DIR = BASE_DIR / "data" / "hong_kong" / "raw"

HKO_DAILY_SERIES_PATH = ANALYSIS_DIR / "HKO_daily_max_series.csv"
HKA_DAILY_SERIES_PATH = ANALYSIS_DIR / "HKA_daily_max_series.csv"
SOURCE_COMPARISON_PATH = ANALYSIS_DIR / "hong_kong_hko_hka_source_comparison.csv"
SOURCE_AUDIT_PATH = ANALYSIS_DIR / "hong_kong_source_audit.md"

DEFAULT_START_DATE = date(2023, 1, 1)

DAILY_EXTRACT_URL_TEMPLATE = "https://www.weather.gov.hk/cis/dailyExtract/dailyExtract_{year}{month:02d}.xml"
OPENDATA_URL = "https://data.weather.gov.hk/weatherAPI/opendata/opendata.php"

FetchFn = Callable[[str], Optional[str]]

HKO_FIELDS = [
    "station",
    "city",
    "local_date",
    "daily_max_c",
    "settlement_bucket",
    "source",
    "source_url",
    "data_status",
]

HKA_FIELDS = [
    "station",
    "city",
    "local_date",
    "daily_max_c",
    "settlement_bucket",
    "source",
    "source_url",
    "data_status",
]

COMPARISON_FIELDS = [
    "local_date",
    "hko_daily_extract_max_c",
    "hko_bucket",
    "hka_airport_max_c",
    "hka_bucket",
    "delta_hko_minus_hka_c",
    "bucket_match",
    "settlement_alignment_risk",
]


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=30,
        user_agent="PolymeteoHongKongHKOHistory/1.0",
        accept="application/json,text/csv,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="HongKongHKOHistory",
    )


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null", "trace", "-"}:
        return None
    text = text.replace(",", "")
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def settlement_bucket(temp_c: Optional[float]) -> Optional[int]:
    if temp_c is None:
        return None
    return int(math.floor(float(temp_c)))


def month_start(value: date) -> date:
    return date(value.year, value.month, 1)


def next_month(value: date) -> date:
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def iter_months(start: date, end: date) -> Iterable[Tuple[int, int]]:
    cursor = month_start(start)
    while cursor <= end:
        yield cursor.year, cursor.month
        cursor = next_month(cursor)


def daily_extract_url(year: int, month: int) -> str:
    return DAILY_EXTRACT_URL_TEMPLATE.format(year=year, month=month)


def opendata_url(station: str, year: int) -> str:
    params = {"dataType": "CLMMAXT", "year": str(year), "rformat": "csv", "station": station}
    return f"{OPENDATA_URL}?{urllib.parse.urlencode(params)}"


def raw_daily_extract_path(year: int, month: int) -> Path:
    return RAW_DIR / f"hko_daily_extract_{year}{month:02d}.json"


def raw_opendata_path(station: str, year: int) -> Path:
    return RAW_DIR / f"hko_clmmaxt_{station}_{year}.csv"


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def default_end_date() -> date:
    return datetime.now(timezone.utc).date()


def merge_daily_rows(
    existing_rows: Sequence[Dict[str, Any]],
    incoming_rows: Sequence[Dict[str, Any]],
    *,
    start: date,
    end: date,
) -> List[Dict[str, Any]]:
    by_date: Dict[str, Dict[str, Any]] = {}
    for row in existing_rows:
        local_date = str(row.get("local_date") or "")
        if local_date:
            by_date[local_date] = dict(row)
    for local_date in list(by_date):
        try:
            parsed = date.fromisoformat(local_date)
        except ValueError:
            del by_date[local_date]
            continue
        if start <= parsed <= end:
            del by_date[local_date]
    for row in incoming_rows:
        local_date = str(row.get("local_date") or "")
        if local_date:
            by_date[local_date] = dict(row)
    return [by_date[local_date] for local_date in sorted(by_date)]


def parse_daily_extract_payload(payload: Dict[str, Any], *, year: int, month: int, source_url: str) -> List[Dict[str, Any]]:
    blocks = (((payload.get("stn") or {}).get("data") or []) if isinstance(payload, dict) else [])
    rows: List[Dict[str, Any]] = []
    for block in blocks:
        if not isinstance(block, dict) or int(block.get("month") or 0) != int(month):
            continue
        for item in block.get("dayData") or []:
            if not isinstance(item, list) or len(item) < 3:
                continue
            day_text = str(item[0] or "").strip()
            if not day_text.isdigit():
                continue
            tmax = safe_float(item[2])
            local_date = date(year, month, int(day_text)).isoformat()
            rows.append(
                {
                    "station": "HKO",
                    "city": "Hong Kong",
                    "local_date": local_date,
                    "daily_max_c": "" if tmax is None else f"{tmax:.1f}",
                    "settlement_bucket": "" if tmax is None else settlement_bucket(tmax),
                    "source": "HKO_DAILY_EXTRACT_ABSOLUTE_DAILY_MAX",
                    "source_url": source_url,
                    "data_status": "OK" if tmax is not None else "MISSING_TMAX",
                }
            )
    return rows


def fetch_daily_extract_month(year: int, month: int, *, fetcher: Optional[FetchFn] = None) -> List[Dict[str, Any]]:
    fetcher = fetcher or default_fetcher
    url = daily_extract_url(year, month)
    raw = fetcher(url)
    if not raw and raw_daily_extract_path(year, month).exists():
        raw = raw_daily_extract_path(year, month).read_text(encoding="utf-8")
    if not raw:
        return []
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_daily_extract_path(year, month).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return parse_daily_extract_payload(payload, year=year, month=month, source_url=url)


def parse_opendata_clmmaxt_csv(text: str, *, station: str, source_url: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw_row in csv.reader(io.StringIO(text)):
        if len(raw_row) < 4:
            continue
        year, month, day = (str(raw_row[0]).strip(), str(raw_row[1]).strip(), str(raw_row[2]).strip())
        if not (year.isdigit() and month.isdigit() and day.isdigit()):
            continue
        tmax = safe_float(raw_row[3])
        try:
            local_date = date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            continue
        rows.append(
            {
                "station": station,
                "city": "Hong Kong Airport" if station == "HKA" else "Hong Kong",
                "local_date": local_date,
                "daily_max_c": "" if tmax is None else f"{tmax:.1f}",
                "settlement_bucket": "" if tmax is None else settlement_bucket(tmax),
                "source": f"HKO_OPENDATA_CLMMAXT_{station}",
                "source_url": source_url,
                "data_status": str(raw_row[4]).strip() if len(raw_row) > 4 and str(raw_row[4]).strip() else ("OK" if tmax is not None else "MISSING_TMAX"),
            }
        )
    return rows


def fetch_opendata_clmmaxt(station: str, year: int, *, fetcher: Optional[FetchFn] = None) -> List[Dict[str, Any]]:
    fetcher = fetcher or default_fetcher
    url = opendata_url(station, year)
    raw = fetcher(url)
    if not raw and raw_opendata_path(station, year).exists():
        raw = raw_opendata_path(station, year).read_text(encoding="utf-8")
    if not raw:
        return []
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_opendata_path(station, year).write_text(raw, encoding="utf-8")
    return parse_opendata_clmmaxt_csv(raw, station=station, source_url=url)


def filter_date_range(rows: Sequence[Dict[str, Any]], start: date, end: date) -> List[Dict[str, Any]]:
    filtered: List[Dict[str, Any]] = []
    for row in rows:
        try:
            local_date = date.fromisoformat(str(row.get("local_date") or ""))
        except ValueError:
            continue
        if start <= local_date <= end:
            filtered.append(dict(row))
    return sorted(filtered, key=lambda row: str(row.get("local_date") or ""))


def build_hko_hka_comparison(hko_rows: Sequence[Dict[str, Any]], hka_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    hko_by_date = {str(row.get("local_date") or ""): row for row in hko_rows if row.get("local_date")}
    hka_by_date = {str(row.get("local_date") or ""): row for row in hka_rows if row.get("local_date")}
    rows: List[Dict[str, Any]] = []
    for local_date in sorted(set(hko_by_date) & set(hka_by_date)):
        hko_max = safe_float(hko_by_date[local_date].get("daily_max_c"))
        hka_max = safe_float(hka_by_date[local_date].get("daily_max_c"))
        if hko_max is None or hka_max is None:
            continue
        hko_bucket = settlement_bucket(hko_max)
        hka_bucket = settlement_bucket(hka_max)
        delta = round(hko_max - hka_max, 1)
        bucket_match = hko_bucket == hka_bucket
        rows.append(
            {
                "local_date": local_date,
                "hko_daily_extract_max_c": f"{hko_max:.1f}",
                "hko_bucket": hko_bucket,
                "hka_airport_max_c": f"{hka_max:.1f}",
                "hka_bucket": hka_bucket,
                "delta_hko_minus_hka_c": f"{delta:.1f}",
                "bucket_match": str(bucket_match).lower(),
                "settlement_alignment_risk": "AIRPORT_BUCKET_DIVERGES" if not bucket_match else "OK",
            }
        )
    return rows


def summarize_comparison(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    deltas = [abs(float(row["delta_hko_minus_hka_c"])) for row in rows if str(row.get("delta_hko_minus_hka_c") or "")]
    matches = sum(1 for row in rows if str(row.get("bucket_match") or "") == "true")
    sample = len(rows)
    dates = [str(row.get("local_date") or "") for row in rows if row.get("local_date")]
    return {
        "sample": sample,
        "bucket_matches": matches,
        "bucket_match_rate": round(matches / sample, 3) if sample else 0.0,
        "max_abs_delta_c": round(max(deltas), 1) if deltas else 0.0,
        "mean_abs_delta_c": round(sum(deltas) / len(deltas), 2) if deltas else 0.0,
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "status": "AIRPORT_NOT_SETTLEMENT_SAFE" if sample and matches / sample < 0.95 else "WATCH",
    }


def render_source_audit(
    *,
    hko_rows: Sequence[Dict[str, Any]],
    hka_rows: Sequence[Dict[str, Any]],
    comparison: Sequence[Dict[str, Any]],
    start: date,
    end: date,
) -> str:
    hko_dates = [str(row.get("local_date") or "") for row in hko_rows if row.get("local_date")]
    hka_dates = [str(row.get("local_date") or "") for row in hka_rows if row.get("local_date")]
    summary = summarize_comparison(comparison)
    worst = sorted(comparison, key=lambda row: abs(float(row.get("delta_hko_minus_hka_c") or 0.0)), reverse=True)[:8]
    lines = [
        "# Hong Kong HKO Source Audit",
        "",
        f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
        f"- Requested range: `{start.isoformat()}` to `{end.isoformat()}`.",
        "- Polymarket settlement source: `Hong Kong Observatory Daily Extract / Absolute Daily Max`.",
        "- Airport support source: `HKA/VHHH` is context only and must not replace HKO settlement.",
        f"- HKO Daily Extract rows: `{len(hko_rows)}`; range `{hko_dates[0] if hko_dates else ''}` to `{hko_dates[-1] if hko_dates else ''}`.",
        f"- HKA airport rows: `{len(hka_rows)}`; range `{hka_dates[0] if hka_dates else ''}` to `{hka_dates[-1] if hka_dates else ''}`.",
        f"- HKO vs HKA bucket match: `{summary['bucket_matches']}/{summary['sample']}` = `{summary['bucket_match_rate']}`.",
        f"- Max abs HKO-HKA delta: `{summary['max_abs_delta_c']} C`; mean abs delta `{summary['mean_abs_delta_c']} C`.",
        f"- Source status: `{summary['status']}`.",
        "",
        "## Largest HKO vs HKA Deltas",
        "",
    ]
    if worst:
        for row in worst:
            lines.append(
                f"- `{row['local_date']}`: HKO `{row['hko_daily_extract_max_c']} C` "
                f"bucket `{row['hko_bucket']}` vs HKA `{row['hka_airport_max_c']} C` "
                f"bucket `{row['hka_bucket']}` delta `{row['delta_hko_minus_hka_c']} C`."
            )
    else:
        lines.append("- None.")
    lines.extend(
        [
            "",
            "## Decision",
            "",
            "- Hong Kong should stay `shadow/research only` until HKO closeout and forward snapshots are collected.",
            "- Any VHHH/HKA airport signal is useful for nearby/QM context but is not settlement truth.",
            "",
        ]
    )
    return "\n".join(lines)


def refresh_hong_kong_hko_history(
    *,
    start: date = DEFAULT_START_DATE,
    end: Optional[date] = None,
    fetcher: Optional[FetchFn] = None,
    merge_existing: bool = True,
) -> Dict[str, Any]:
    end = end or default_end_date()
    fetcher = fetcher or default_fetcher
    fetched_hko_rows: List[Dict[str, Any]] = []
    for year, month in iter_months(start, end):
        fetched_hko_rows.extend(fetch_daily_extract_month(year, month, fetcher=fetcher))
    fetched_hko_rows = filter_date_range(fetched_hko_rows, start, end)
    hko_rows = (
        merge_daily_rows(read_csv(HKO_DAILY_SERIES_PATH), fetched_hko_rows, start=start, end=end)
        if merge_existing
        else fetched_hko_rows
    )

    fetched_hka_rows: List[Dict[str, Any]] = []
    for year in range(start.year, end.year + 1):
        fetched_hka_rows.extend(fetch_opendata_clmmaxt("HKA", year, fetcher=fetcher))
    fetched_hka_rows = filter_date_range(fetched_hka_rows, start, end)
    hka_rows = (
        merge_daily_rows(read_csv(HKA_DAILY_SERIES_PATH), fetched_hka_rows, start=start, end=end)
        if merge_existing
        else fetched_hka_rows
    )

    comparison = build_hko_hka_comparison(hko_rows, hka_rows)
    write_csv(HKO_DAILY_SERIES_PATH, hko_rows, HKO_FIELDS)
    write_csv(HKA_DAILY_SERIES_PATH, hka_rows, HKA_FIELDS)
    write_csv(SOURCE_COMPARISON_PATH, comparison, COMPARISON_FIELDS)
    SOURCE_AUDIT_PATH.write_text(
        render_source_audit(hko_rows=hko_rows, hka_rows=hka_rows, comparison=comparison, start=start, end=end),
        encoding="utf-8",
    )

    comparison_summary = summarize_comparison(comparison)
    return {
        "hko_rows": len(hko_rows),
        "hka_rows": len(hka_rows),
        "hko_rows_fetched": len(fetched_hko_rows),
        "hka_rows_fetched": len(fetched_hka_rows),
        "comparison_rows": len(comparison),
        "latest_hko_date": max((row["local_date"] for row in hko_rows), default=""),
        "hko_hka_bucket_match_rate": comparison_summary["bucket_match_rate"],
        "hko_hka_status": comparison_summary["status"],
        "hko_daily": HKO_DAILY_SERIES_PATH,
        "hka_daily": HKA_DAILY_SERIES_PATH,
        "comparison": SOURCE_COMPARISON_PATH,
        "report": SOURCE_AUDIT_PATH,
    }


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Refresh Hong Kong HKO settlement history and HKA comparator.")
    parser.add_argument("--start-date", type=parse_date, default=DEFAULT_START_DATE)
    parser.add_argument("--end-date", type=parse_date, default=None)
    parser.add_argument("--replace", action="store_true", help="Rewrite the series to exactly the requested date range instead of merging into existing local history.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    summary = refresh_hong_kong_hko_history(start=args.start_date, end=args.end_date, merge_existing=not bool(args.replace))
    print(
        "Hong Kong HKO history refresh OK: "
        f"hko_rows={summary['hko_rows']} "
        f"hka_rows={summary['hka_rows']} "
        f"comparison_rows={summary['comparison_rows']} "
        f"latest_hko={summary['latest_hko_date']} "
        f"hko_hka_bucket_rate={summary['hko_hka_bucket_match_rate']} "
        f"status={summary['hko_hka_status']}"
    )
    print(f"hko_daily: {summary['hko_daily']}")
    print(f"comparison: {summary['comparison']}")
    print(f"report: {summary['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
