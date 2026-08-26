#!/usr/bin/env python3
from __future__ import annotations

"""Probe the WU-web historical endpoint used for Shenzhen/ZGSZ settlement checks."""

import argparse
import csv
import json
import re
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_config import WU_HISTORY_API_KEY
from project_paths import BASE_DIR
from core.project_runtime import fetch_text


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
DAILY_PATH = ANALYSIS_DIR / "ZGSZ_daily_max_series.csv"
PROBE_CSV_PATH = ANALYSIS_DIR / "shenzhen_wu_web_settlement_probe.csv"
PROBE_REPORT_PATH = ANALYSIS_DIR / "shenzhen_wu_web_settlement_probe.md"
RAW_DIR = BASE_DIR / "data" / "shenzhen" / "raw"
RAW_PROBE_PATH = RAW_DIR / "wu_web_historical_zgsz_probe.json"
RAW_V3_DAILY_PATH = RAW_DIR / "wu_v3_icao_zgsz_dailysummary_30day.json"

CITY = "Shenzhen"
CITY_ALIASES = {"Shenzhen"}
ICAO = "ZGSZ"
LOCATION_ID = "ZGSZ:9:CN"
TIMEZONE = "Asia/Shanghai"
WU_WEB_HISTORICAL_API_URL = f"https://api.weather.com/v1/location/{LOCATION_ID}/observations/historical.json"
WU_V3_ICAO_DAILYSUMMARY_URL = "https://api.weather.com/v3/wx/conditions/historical/dailysummary/30day"

FetchFn = Callable[[str], Optional[str]]


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=20,
        user_agent="PolymeteoShenzhenWUWebSettlementProbe/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="ShenzhenWUWebSettlementProbe",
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


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null"}:
        return None
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed


def c_to_c(value: Any) -> Optional[float]:
    return safe_float(value)


def whole_c(value: Any) -> Optional[int]:
    temp_c = safe_float(value)
    if temp_c is None:
        return None
    return int(round(temp_c))


def market_label_bounds(label: Any) -> Optional[Tuple[Optional[int], Optional[int]]]:
    text = str(label or "").lower().replace("°", "").replace("degrees", "")
    numbers = [int(item) for item in re.findall(r"\d+", text)]
    if not numbers:
        return None
    if "or below" in text or "below" in text:
        return None, numbers[0]
    if "or higher" in text or "higher" in text:
        return numbers[0], None
    if len(numbers) >= 2:
        return min(numbers[0], numbers[1]), max(numbers[0], numbers[1])
    return numbers[0], numbers[0]


def bucket_label_mode(label: Any) -> str:
    bounds = market_label_bounds(label)
    if bounds is None:
        return "unknown"
    low, high = bounds
    if low is None:
        return "or_below"
    if high is None:
        return "or_higher"
    if low == high:
        return "exact"
    return "range"


def bucket_matches_label(label: Any, source_temp_c: Any) -> Optional[bool]:
    bounds = market_label_bounds(label)
    source = whole_c(source_temp_c)
    if bounds is None or source is None:
        return None
    low, high = bounds
    if low is not None and source < low:
        return False
    if high is not None and source > high:
        return False
    return True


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


def wu_v3_icao_dailysummary_url(*, api_key: str = WU_HISTORY_API_KEY) -> str:
    params = {
        "apiKey": api_key,
        "icaoCode": ICAO,
        "units": "m",
        "language": "EN",
        "format": "json",
    }
    return f"{WU_V3_ICAO_DAILYSUMMARY_URL}?{urllib.parse.urlencode(params)}"


def redacted_wu_v3_icao_dailysummary_url() -> str:
    return wu_v3_icao_dailysummary_url(api_key="<redacted>")


def raw_payload_path(local_date: str) -> Path:
    return RAW_DIR / f"wu_web_zgsz_{local_date}.json"


def fetch_wu_web_history_payload(
    local_date: str,
    *,
    fetcher: Optional[FetchFn] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    cache_path = raw_payload_path(local_date)
    if use_cache and cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except (OSError, json.JSONDecodeError):
            pass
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
    if not isinstance(payload, dict):
        payload = {"error": "non-object response", "observations": []}
    write_json(cache_path, payload)
    return payload


def fetch_wu_v3_icao_daily_summary_payload(
    *,
    fetcher: Optional[FetchFn] = None,
    use_cache: bool = True,
) -> Dict[str, Any]:
    if use_cache and RAW_V3_DAILY_PATH.exists():
        try:
            payload = json.loads(RAW_V3_DAILY_PATH.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except (OSError, json.JSONDecodeError):
            pass
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing"}
    fetcher = fetcher or default_fetcher
    raw = fetcher(wu_v3_icao_dailysummary_url())
    if not raw:
        return {"error": "empty response"}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"error": f"JSONDecodeError: {exc}"}
    if not isinstance(payload, dict):
        payload = {"error": "non-object response"}
    write_json(RAW_V3_DAILY_PATH, payload)
    return payload


def summarize_wu_v3_icao_daily_summary(payload: Dict[str, Any]) -> Dict[str, float]:
    dates = payload.get("validTimeLocal") or []
    highs = payload.get("temperatureMax") or []
    summary: Dict[str, float] = {}
    for timestamp, high in zip(dates, highs):
        local_date = str(timestamp or "")[:10]
        high_c = safe_float(high)
        if local_date and high_c is not None:
            summary[local_date] = high_c
    return summary


def observation_local_date(observation: Dict[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    dt = datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(TIMEZONE))
    return dt.date().isoformat()


def summarize_wu_web_payload(payload: Dict[str, Any], local_date: str) -> Dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(item) in {"", local_date}]
    temps_c = [safe_float(item.get("temp")) for item in scoped]
    temps_c = [value for value in temps_c if value is not None]
    max_c = max(temps_c) if temps_c else None
    status_code = str((payload.get("metadata") or {}).get("status_code") or "")
    error = str(payload.get("error") or "")
    endpoint_status = "OK" if max_c is not None else (f"ERROR:{error}" if error else f"NO_DATA:{status_code}")
    return {
        "wu_web_v1_max_c": max_c,
        "wu_web_v1_bucket_c": whole_c(max_c),
        "wu_web_v1_observation_count": len(scoped),
        "wu_web_v1_status": endpoint_status,
        "wu_web_v1_obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
    }


def market_rows_by_date() -> Dict[str, Dict[str, Any]]:
    rows = read_jsonl(MARKET_RESEARCH_PATH)
    return {
        str(row.get("contract_date_iso") or ""): row
        for row in rows
        if str(row.get("city") or row.get("raw_city") or "") in CITY_ALIASES and row.get("contract_date_iso")
    }


def iem_rows_by_date() -> Dict[str, Dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(DAILY_PATH) if row.get("local_date")}


def select_target_dates(*, since_date: str = "", limit: Optional[int] = 120) -> List[str]:
    dates = [
        local_date
        for local_date, row in market_rows_by_date().items()
        if local_date and row.get("winning_bucket") and (not since_date or local_date >= since_date)
    ]
    dates = sorted(set(dates))
    return dates[-limit:] if limit is not None else dates


def build_probe_row(local_date: str, payload: Dict[str, Any], *, v3_daily_by_date: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    iem = iem_rows_by_date().get(local_date) or {}
    wu_web = summarize_wu_web_payload(payload, local_date)
    v3_daily_by_date = v3_daily_by_date or {}

    winning_label = market.get("winning_bucket", "")
    iem_max_c = c_to_c(iem.get("daily_max_c"))
    web_max_c = wu_web.get("wu_web_v1_max_c")
    v3_icao_max_c = safe_float(v3_daily_by_date.get(local_date))
    market_web_match = bucket_matches_label(winning_label, web_max_c)
    market_v3_icao_match = bucket_matches_label(winning_label, v3_icao_max_c)
    market_iem_match = bucket_matches_label(winning_label, iem_max_c)
    web_iem_match = None if whole_c(web_max_c) is None or whole_c(iem_max_c) is None else whole_c(web_max_c) == whole_c(iem_max_c)
    web_v3_icao_match = None if whole_c(web_max_c) is None or whole_c(v3_icao_max_c) is None else whole_c(web_max_c) == whole_c(v3_icao_max_c)
    return {
        "local_date": local_date,
        "market_winning_bucket": winning_label,
        "winning_label_mode": bucket_label_mode(winning_label),
        "wu_web_v1_max_c": "" if web_max_c is None else f"{float(web_max_c):.1f}",
        "wu_web_v1_bucket_c": "" if wu_web["wu_web_v1_bucket_c"] is None else int(wu_web["wu_web_v1_bucket_c"]),
        "wu_web_v1_observation_count": wu_web["wu_web_v1_observation_count"],
        "wu_web_v1_status": wu_web["wu_web_v1_status"],
        "wu_web_v1_obs_name": wu_web["wu_web_v1_obs_name"],
        "wu_v3_icao_zgsz_max_c": "" if v3_icao_max_c is None else f"{float(v3_icao_max_c):.1f}",
        "wu_v3_icao_zgsz_bucket_c": "" if whole_c(v3_icao_max_c) is None else int(whole_c(v3_icao_max_c) or 0),
        "iem_zgsz_max_c": "" if iem_max_c is None else f"{float(iem_max_c):.1f}",
        "iem_bucket_c": "" if whole_c(iem_max_c) is None else int(whole_c(iem_max_c) or 0),
        "iem_observation_count": iem.get("observation_count", ""),
        "market_matches_wu_web_v1": "" if market_web_match is None else str(market_web_match).lower(),
        "market_matches_wu_v3_icao_zgsz": "" if market_v3_icao_match is None else str(market_v3_icao_match).lower(),
        "market_matches_iem_zgsz": "" if market_iem_match is None else str(market_iem_match).lower(),
        "wu_web_matches_iem": "" if web_iem_match is None else str(web_iem_match).lower(),
        "wu_web_matches_wu_v3_icao_zgsz": "" if web_v3_icao_match is None else str(web_v3_icao_match).lower(),
        "endpoint_url_redacted": redacted_wu_web_history_url(local_date),
        "wu_v3_icao_endpoint_url_redacted": redacted_wu_v3_icao_dailysummary_url(),
    }


def match_rate(rows: Sequence[Dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def build_report(rows: Sequence[Dict[str, Any]], *, limit: Optional[int]) -> str:
    web_matches, web_sample, web_rate = match_rate(rows, "market_matches_wu_web_v1")
    v3_icao_matches, v3_icao_sample, v3_icao_rate = match_rate(rows, "market_matches_wu_v3_icao_zgsz")
    iem_matches, iem_sample, iem_rate = match_rate(rows, "market_matches_iem_zgsz")
    web_iem_matches, web_iem_sample, web_iem_rate = match_rate(rows, "wu_web_matches_iem")
    web_v3_matches, web_v3_sample, web_v3_rate = match_rate(rows, "wu_web_matches_wu_v3_icao_zgsz")
    status = "WU_WEB_MARKET_ALIGNED" if web_sample >= 30 and web_rate >= 0.95 else "WU_WEB_NEEDS_MORE_REVIEW"
    return "\n".join(
        [
            "# Shenzhen WU-web Settlement Endpoint Probe",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Scope: `latest {limit or 'all'} Shenzhen market days`.",
            f"- Endpoint: `{WU_WEB_HISTORICAL_API_URL}` with `location_id={LOCATION_ID}` and `units=m`.",
            f"- ICAO comparator endpoint: `{WU_V3_ICAO_DAILYSUMMARY_URL}` with `icaoCode={ICAO}` and `units=m`.",
            f"- Status: `{status}`.",
            f"- Market vs WU-web v1 page historical: `{web_matches}/{web_sample}` = `{web_rate}`.",
            f"- Market vs WU v3 ICAO/ZGSZ daily summary: `{v3_icao_matches}/{v3_icao_sample}` = `{v3_icao_rate}`.",
            f"- Market vs IEM/ZGSZ: `{iem_matches}/{iem_sample}` = `{iem_rate}`.",
            f"- WU-web v1 vs IEM/ZGSZ whole-C bucket: `{web_iem_matches}/{web_iem_sample}` = `{web_iem_rate}`.",
            f"- WU-web v1 vs WU v3 ICAO/ZGSZ whole-C bucket: `{web_v3_matches}/{web_v3_sample}` = `{web_v3_rate}`.",
            "- Decision: WU-web v1 is the closest current Polymarket closeout proxy, but its station identity conflict keeps Shenzhen blocked; WU v3 ICAO/ZGSZ and IEM/ZGSZ stay support/QM comparators.",
            "",
        ]
    )


def run_probe(*, since_date: str = "", limit: Optional[int] = 120, fetcher: Optional[FetchFn] = None) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    raw_status: Dict[str, Any] = {}
    v3_payload = fetch_wu_v3_icao_daily_summary_payload(fetcher=fetcher)
    v3_daily_by_date = summarize_wu_v3_icao_daily_summary(v3_payload)
    for local_date in select_target_dates(since_date=since_date, limit=limit):
        payload = fetch_wu_web_history_payload(local_date, fetcher=fetcher)
        raw_status[local_date] = {
            "status": (payload.get("metadata") or {}).get("status_code") or payload.get("error") or "unknown",
            "cached_path": str(raw_payload_path(local_date).relative_to(BASE_DIR)),
        }
        rows.append(build_probe_row(local_date, payload, v3_daily_by_date=v3_daily_by_date))

    fields = [
        "local_date",
        "market_winning_bucket",
        "winning_label_mode",
        "wu_web_v1_max_c",
        "wu_web_v1_bucket_c",
        "wu_web_v1_observation_count",
        "wu_web_v1_status",
        "wu_web_v1_obs_name",
        "wu_v3_icao_zgsz_max_c",
        "wu_v3_icao_zgsz_bucket_c",
        "iem_zgsz_max_c",
        "iem_bucket_c",
        "iem_observation_count",
        "market_matches_wu_web_v1",
        "market_matches_wu_v3_icao_zgsz",
        "market_matches_iem_zgsz",
        "wu_web_matches_iem",
        "wu_web_matches_wu_v3_icao_zgsz",
        "endpoint_url_redacted",
        "wu_v3_icao_endpoint_url_redacted",
    ]
    write_csv(PROBE_CSV_PATH, rows, fields)
    PROBE_REPORT_PATH.write_text(build_report(rows, limit=limit), encoding="utf-8")
    write_json(
        RAW_PROBE_PATH,
        {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "endpoint_url_redacted": redacted_wu_web_history_url("YYYY-MM-DD"),
            "wu_v3_icao_endpoint_url_redacted": redacted_wu_v3_icao_dailysummary_url(),
            "wu_v3_icao_days": len(v3_daily_by_date),
            "payload_status_by_date": raw_status,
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


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe Shenzhen/ZGSZ WU-web historical settlement endpoint.")
    parser.add_argument("--since-date", default="", help="Only fetch market dates on/after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=120, help="Fetch only the latest N selected dates; use 0 for all.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    limit = None if int(args.limit or 0) <= 0 else int(args.limit)
    result = run_probe(since_date=str(args.since_date or ""), limit=limit)
    print(
        "Shenzhen WU-web settlement probe OK: "
        f"rows={result['rows']} "
        f"market_wu_web={result['market_wu_web_matches']}/{result['market_wu_web_sample']} "
        f"rate={result['market_wu_web_rate']}"
    )
    print(f"csv: {result['csv']}")
    print(f"report: {result['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
