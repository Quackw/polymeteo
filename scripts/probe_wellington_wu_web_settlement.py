#!/usr/bin/env python3
from __future__ import annotations

"""Probe the WU-web historical endpoint used for Wellington/NZWN settlement checks."""

import argparse
import csv
import json
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_config import WU_HISTORY_API_KEY
from project_paths import BASE_DIR
from core.project_runtime import fetch_text
from scripts.build_wellington_readiness import read_csv, safe_float, settlement_bucket


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
DAILY_PATH = ANALYSIS_DIR / "NZWN_daily_max_series.csv"
WU_V3_COMPARISON_PATH = ANALYSIS_DIR / "wellington_wu_iem_recent_comparison.csv"
PROBE_CSV_PATH = ANALYSIS_DIR / "wellington_wu_web_settlement_probe.csv"
PROBE_REPORT_PATH = ANALYSIS_DIR / "wellington_wu_web_settlement_probe.md"
RAW_PROBE_PATH = BASE_DIR / "data" / "wellington" / "raw" / "wu_web_historical_nzwn_probe.json"

CITY = "Wellington"
ICAO = "NZWN"
LOCATION_ID = "NZWN:9:NZ"
TIMEZONE = "Pacific/Auckland"
WU_WEB_HISTORICAL_API_URL = "https://api.weather.com/v1/location/NZWN:9:NZ/observations/historical.json"

FetchFn = Callable[[str], Optional[str]]


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=20,
        user_agent="PolymeteoWellingtonWUWebSettlementProbe/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="WellingtonWUWebSettlementProbe",
    )


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if text:
                rows.append(json.loads(text))
    return rows


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def bucket_from_label(label: Any) -> Optional[int]:
    digits = ""
    for char in str(label or ""):
        if char == "-" or char.isdigit():
            digits += char
        elif digits:
            break
    try:
        return int(digits)
    except ValueError:
        return None


def bucket_label_mode(label: Any) -> str:
    text = str(label or "").lower()
    if "or higher" in text:
        return "or_higher"
    if "or below" in text:
        return "or_below"
    return "exact"


def bucket_matches_label(label: Any, source_bucket: Optional[float]) -> Optional[bool]:
    market_bucket = bucket_from_label(label)
    if market_bucket is None or source_bucket is None:
        return None
    source_int = int(source_bucket)
    mode = bucket_label_mode(label)
    if mode == "or_higher":
        return source_int >= market_bucket
    if mode == "or_below":
        return source_int <= market_bucket
    return source_int == market_bucket


def wu_web_history_url(local_date: str, *, api_key: str = WU_HISTORY_API_KEY) -> str:
    compact = local_date.replace("-", "")
    params = {
        "apiKey": api_key,
        "units": "m",
        "startDate": compact,
        "endDate": compact,
    }
    return f"{WU_WEB_HISTORICAL_API_URL}?{urllib.parse.urlencode(params)}"


def redacted_wu_web_history_url(local_date: str) -> str:
    return wu_web_history_url(local_date, api_key="<redacted>")


def fetch_wu_web_history_payload(local_date: str, *, fetcher: Optional[FetchFn] = None) -> Dict[str, Any]:
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing", "observations": []}
    fetcher = fetcher or default_fetcher
    raw = fetcher(wu_web_history_url(local_date))
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"error": f"JSONDecodeError: {exc}", "observations": []}
    return payload if isinstance(payload, dict) else {"error": "non-object response", "observations": []}


def observation_local_date(observation: Dict[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    dt = datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(TIMEZONE))
    return dt.date().isoformat()


def summarize_wu_web_payload(payload: Dict[str, Any], local_date: str) -> Dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(item) in {"", local_date}]
    temps = [safe_float(item.get("temp")) for item in scoped]
    temps = [value for value in temps if value is not None]
    max_c = max(temps) if temps else None
    status_code = str((payload.get("metadata") or {}).get("status_code") or "")
    error = str(payload.get("error") or "")
    endpoint_status = "OK" if max_c is not None else (f"ERROR:{error}" if error else f"NO_DATA:{status_code}")
    return {
        "wu_web_v1_max_c": max_c,
        "wu_web_v1_bucket": settlement_bucket(max_c),
        "wu_web_v1_observation_count": len(scoped),
        "wu_web_v1_status": endpoint_status,
        "wu_web_v1_obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
    }


def market_rows_by_date() -> Dict[str, Dict[str, Any]]:
    rows = read_jsonl(MARKET_RESEARCH_PATH)
    return {
        str(row.get("contract_date_iso") or ""): row
        for row in rows
        if str(row.get("city") or row.get("raw_city") or "") == CITY and row.get("contract_date_iso")
    }


def iem_rows_by_date() -> Dict[str, Dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(DAILY_PATH) if row.get("local_date")}


def wu_v3_rows_by_date() -> Dict[str, Dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(WU_V3_COMPARISON_PATH) if row.get("local_date")}


def select_target_dates(*, only_conflicts: bool = False) -> List[str]:
    market_dates = set(market_rows_by_date().keys())
    dates: List[str] = []
    for row in read_csv(WU_V3_COMPARISON_PATH):
        local_date = str(row.get("local_date") or "")
        if not local_date or local_date not in market_dates:
            continue
        if only_conflicts and str(row.get("bucket_match") or "") == "true":
            continue
        dates.append(local_date)
    if dates:
        return sorted(set(dates))
    return sorted(market_dates)


def build_probe_row(local_date: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    iem = iem_rows_by_date().get(local_date) or {}
    v3 = wu_v3_rows_by_date().get(local_date) or {}
    wu_web = summarize_wu_web_payload(payload, local_date)

    winning_label = market.get("winning_bucket", "")
    iem_bucket = settlement_bucket(safe_float(iem.get("daily_max_c")))
    v3_bucket = safe_float(v3.get("wu_bucket"))
    web_bucket = wu_web.get("wu_web_v1_bucket")
    market_web_match = bucket_matches_label(winning_label, safe_float(web_bucket))
    market_v3_match = bucket_matches_label(winning_label, v3_bucket)
    market_iem_match = bucket_matches_label(winning_label, safe_float(iem_bucket))
    return {
        "local_date": local_date,
        "market_winning_bucket": winning_label,
        "winning_label_mode": bucket_label_mode(winning_label),
        "wu_web_v1_max_c": "" if wu_web["wu_web_v1_max_c"] is None else f"{float(wu_web['wu_web_v1_max_c']):.1f}",
        "wu_web_v1_bucket": "" if web_bucket is None else int(web_bucket),
        "wu_web_v1_observation_count": wu_web["wu_web_v1_observation_count"],
        "wu_web_v1_status": wu_web["wu_web_v1_status"],
        "wu_web_v1_obs_name": wu_web["wu_web_v1_obs_name"],
        "wu_v3_daily_summary_c": v3.get("wu_max_c", ""),
        "wu_v3_bucket": "" if v3_bucket is None else int(v3_bucket),
        "iem_nzwn_max_c": iem.get("daily_max_c", ""),
        "iem_bucket": "" if iem_bucket is None else int(iem_bucket),
        "market_matches_wu_web_v1": "" if market_web_match is None else str(market_web_match).lower(),
        "market_matches_wu_v3_api": "" if market_v3_match is None else str(market_v3_match).lower(),
        "market_matches_iem_nzwn": "" if market_iem_match is None else str(market_iem_match).lower(),
        "wu_web_matches_iem": "" if web_bucket is None or iem_bucket is None else str(int(web_bucket) == int(iem_bucket)).lower(),
        "wu_web_matches_wu_v3": "" if web_bucket is None or v3_bucket is None else str(int(web_bucket) == int(v3_bucket)).lower(),
        "endpoint_url_redacted": redacted_wu_web_history_url(local_date),
    }


def match_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def build_report(rows: Sequence[Dict[str, Any]], *, only_conflicts: bool) -> str:
    web_matches, web_sample, web_rate = match_rate(rows, "market_matches_wu_web_v1")
    v3_matches, v3_sample, v3_rate = match_rate(rows, "market_matches_wu_v3_api")
    iem_matches, iem_sample, iem_rate = match_rate(rows, "market_matches_iem_nzwn")
    web_iem_matches, web_iem_sample, web_iem_rate = match_rate(rows, "wu_web_matches_iem")
    status = "WU_WEB_MARKET_ALIGNED" if web_sample >= 10 and web_rate >= 0.95 else "WU_WEB_NEEDS_MORE_REVIEW"
    return "\n".join(
        [
            "# Wellington WU-web Settlement Endpoint Probe",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Scope: `{'WU-v3 conflict days only' if only_conflicts else 'all market/WU-v3 overlap days'}`.",
            f"- Endpoint: `{WU_WEB_HISTORICAL_API_URL}` with `location_id={LOCATION_ID}`.",
            f"- Status: `{status}`.",
            f"- Market vs WU-web v1 historical: `{web_matches}/{web_sample}` = `{web_rate}`.",
            f"- Market vs WU v3 daily-summary API: `{v3_matches}/{v3_sample}` = `{v3_rate}`.",
            f"- Market vs IEM/NZWN: `{iem_matches}/{iem_sample}` = `{iem_rate}`.",
            f"- WU-web v1 vs IEM/NZWN: `{web_iem_matches}/{web_iem_sample}` = `{web_iem_rate}`.",
            "- Decision: use this probe to decide whether Wellington closeout research can move from the legacy v3 daily-summary comparator to WU-web v1 airport observations.",
            "",
        ]
    )


def run_probe(*, only_conflicts: bool = False, fetcher: Optional[FetchFn] = None) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    raw_payloads: Dict[str, Any] = {}
    for local_date in select_target_dates(only_conflicts=only_conflicts):
        payload = fetch_wu_web_history_payload(local_date, fetcher=fetcher)
        raw_payloads[local_date] = payload
        rows.append(build_probe_row(local_date, payload))

    fields = [
        "local_date",
        "market_winning_bucket",
        "winning_label_mode",
        "wu_web_v1_max_c",
        "wu_web_v1_bucket",
        "wu_web_v1_observation_count",
        "wu_web_v1_status",
        "wu_web_v1_obs_name",
        "wu_v3_daily_summary_c",
        "wu_v3_bucket",
        "iem_nzwn_max_c",
        "iem_bucket",
        "market_matches_wu_web_v1",
        "market_matches_wu_v3_api",
        "market_matches_iem_nzwn",
        "wu_web_matches_iem",
        "wu_web_matches_wu_v3",
        "endpoint_url_redacted",
    ]
    write_csv(PROBE_CSV_PATH, rows, fields)
    PROBE_REPORT_PATH.write_text(build_report(rows, only_conflicts=only_conflicts), encoding="utf-8")
    write_json(
        RAW_PROBE_PATH,
        {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "endpoint_url_redacted": redacted_wu_web_history_url("YYYY-MM-DD"),
            "payloads_by_date": raw_payloads,
        },
    )
    web_matches, web_sample, web_rate = match_rate(rows, "market_matches_wu_web_v1")
    return {
        "rows": len(rows),
        "market_wu_web_matches": web_matches,
        "market_wu_web_sample": web_sample,
        "market_wu_web_rate": web_rate,
        "csv": PROBE_CSV_PATH,
        "report": PROBE_REPORT_PATH,
        "raw": RAW_PROBE_PATH,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe Wellington WU-web historical settlement endpoint.")
    parser.add_argument("--only-conflicts", action="store_true", help="Fetch only dates where market disagrees with the v3 daily-summary API.")
    args = parser.parse_args()
    result = run_probe(only_conflicts=bool(args.only_conflicts))
    print(
        "Wellington WU-web settlement probe OK: "
        f"rows={result['rows']} "
        f"market_wu_web={result['market_wu_web_matches']}/{result['market_wu_web_sample']} "
        f"rate={result['market_wu_web_rate']}"
    )
    print(f"csv: {result['csv']}")
    print(f"report: {result['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
