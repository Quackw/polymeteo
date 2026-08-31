#!/usr/bin/env python3
from __future__ import annotations

"""Probe WU historical closeout candidates for thin-base cities.

Evidence-only. Outputs per-city WU probe CSV/MD/JSON artifacts and never changes
alerts, execution, thresholds, or trading permissions.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_config import WU_HISTORY_API_KEY  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402
from scripts.build_thin_base_onboarding_pack import THIN_BASE_CITIES  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
WU_API_BASE = "https://api.weather.com/v1/location"

CITY_META = {
    "KATL": {"location_id": "KATL:9:US", "timezone": "America/New_York", "units": "e"},
    "KHOU": {"location_id": "KHOU:9:US", "timezone": "America/Chicago", "units": "e"},
    "KMIA": {"location_id": "KMIA:9:US", "timezone": "America/New_York", "units": "e"},
    "KORD": {"location_id": "KORD:9:US", "timezone": "America/Chicago", "units": "e"},
    "ZUUU": {"location_id": "ZUUU:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
}

FIELDS = [
    "local_date",
    "market_winning_bucket",
    "winning_label_mode",
    "wu_web_v1_max",
    "wu_web_v1_bucket",
    "wu_web_v1_unit",
    "wu_web_v1_observation_count",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "daily_archive_max_c",
    "daily_archive_bucket",
    "market_matches_wu_web_v1",
    "market_matches_daily_archive",
    "wu_web_matches_daily_archive",
    "endpoint_url_redacted",
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def c_to_f(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    return None if parsed is None else parsed * 9.0 / 5.0 + 32.0


def whole(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    return None if parsed is None else int(round(parsed))


def label_bounds(label: Any) -> tuple[Optional[int], Optional[int]]:
    text = str(label or "").lower().replace("°", "").replace("degrees", "")
    numbers = [int(item) for item in re.findall(r"\d+", text)]
    if not numbers:
        return None, None
    if "or below" in text or "below" in text or "or lower" in text:
        return None, numbers[0]
    if "or higher" in text or "higher" in text or "or above" in text:
        return numbers[0], None
    if len(numbers) >= 2:
        return min(numbers[0], numbers[1]), max(numbers[0], numbers[1])
    return numbers[0], numbers[0]


def label_mode(label: Any) -> str:
    low, high = label_bounds(label)
    if low is None and high is None:
        return "unknown"
    if low is None:
        return "or_below"
    if high is None:
        return "or_higher"
    return "exact" if low == high else "range"


def bucket_matches_label(label: Any, bucket: Optional[int]) -> Optional[bool]:
    if bucket is None:
        return None
    low, high = label_bounds(label)
    if low is None and high is None:
        return None
    if low is not None and bucket < low:
        return False
    if high is not None and bucket > high:
        return False
    return True


def bool_text(value: Optional[bool]) -> str:
    return "" if value is None else str(bool(value)).lower()


def city_market_rows(icao: str) -> list[dict[str, Any]]:
    city = THIN_BASE_CITIES[icao]["city"]
    rows = [
        row
        for row in read_jsonl(MARKET_RESEARCH_PATH)
        if str(row.get("city") or row.get("raw_city") or "").lower() == str(city).lower()
        and row.get("contract_date_iso")
        and row.get("winning_bucket")
    ]
    return sorted(rows, key=lambda row: str(row.get("contract_date_iso") or ""))


def daily_by_date(icao: str) -> dict[str, dict[str, str]]:
    return {
        str(row.get("local_date") or ""): row
        for row in read_csv(ANALYSIS_DIR / f"{icao}_daily_max_series.csv")
        if row.get("local_date")
    }


def wu_url(icao: str, local_date: str, *, api_key: str = WU_HISTORY_API_KEY) -> str:
    compact = local_date.replace("-", "")
    meta = CITY_META[icao]
    params = {
        "apiKey": api_key,
        "units": meta["units"],
        "startDate": compact,
        "endDate": compact,
    }
    return f"{WU_API_BASE}/{meta['location_id']}/observations/historical.json?{urllib.parse.urlencode(params)}"


def redacted_wu_url(icao: str, local_date: str) -> str:
    return wu_url(icao, local_date, api_key="<redacted>")


def raw_payload_path(icao: str, local_date: str) -> Path:
    slug = THIN_BASE_CITIES[icao]["slug"]
    return BASE_DIR / "data" / slug / "raw" / f"wu_web_{icao.lower()}_{local_date}.json"


def curl_fetch(url: str, *, timeout: int) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["curl", "-L", "--max-time", str(timeout), "-sS", url],
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout + 3,
        )
    except Exception:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout or None


def fetch_payload(icao: str, local_date: str, *, timeout: int = 20, use_cache: bool = True) -> dict[str, Any]:
    cache = raw_payload_path(icao, local_date)
    if use_cache and cache.exists():
        try:
            payload = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except (OSError, json.JSONDecodeError):
            pass
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing", "observations": []}
    url = wu_url(icao, local_date)
    raw = fetch_text(
        url,
        timeout=timeout,
        user_agent="PolymeteoThinBaseWUProbe/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="ThinBaseWUProbe",
        log_failures=False,
    ) or curl_fetch(url, timeout=timeout)
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"error": f"JSONDecodeError: {exc}", "observations": []}
    if not isinstance(payload, dict):
        payload = {"error": "non-object response", "observations": []}
    cache.parent.mkdir(parents=True, exist_ok=True)
    write_json(cache, payload)
    return payload


def observation_local_date(icao: str, observation: Mapping[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    return datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(CITY_META[icao]["timezone"])).date().isoformat()


def summarize_payload(icao: str, payload: Mapping[str, Any], local_date: str) -> dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(icao, item) in {"", local_date}]
    values = [safe_float(item.get("temp")) for item in scoped]
    values = [value for value in values if value is not None]
    max_value = max(values) if values else None
    status_code = str((payload.get("metadata") or {}).get("status_code") or "")
    error = str(payload.get("error") or "")
    return {
        "max_value": max_value,
        "bucket": whole(max_value),
        "observation_count": len(scoped),
        "status": "OK" if max_value is not None else (f"ERROR:{error}" if error else f"NO_DATA:{status_code}"),
        "obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
    }


def run_city(icao: str, *, since_date: str = "", limit: Optional[int] = 80, timeout: int = 20) -> dict[str, Any]:
    icao = icao.upper()
    meta = THIN_BASE_CITIES[icao]
    daily = daily_by_date(icao)
    market_rows = [row for row in city_market_rows(icao) if not since_date or str(row.get("contract_date_iso")) >= since_date]
    if limit is not None:
        market_rows = market_rows[-limit:]
    rows: list[dict[str, Any]] = []
    for market in market_rows:
        local_date = str(market.get("contract_date_iso") or "")
        payload = fetch_payload(icao, local_date, timeout=timeout)
        wu = summarize_payload(icao, payload, local_date)
        daily_row = daily.get(local_date, {})
        daily_c = safe_float(daily_row.get("daily_max_c"))
        daily_value = c_to_f(daily_c) if meta["unit"] == "F" else daily_c
        daily_bucket = whole(daily_value)
        market_wu = bucket_matches_label(market.get("winning_bucket"), wu["bucket"])
        market_daily = bucket_matches_label(market.get("winning_bucket"), daily_bucket)
        wu_daily = None if wu["bucket"] is None or daily_bucket is None else int(wu["bucket"]) == int(daily_bucket)
        rows.append(
            {
                "local_date": local_date,
                "market_winning_bucket": market.get("winning_bucket", ""),
                "winning_label_mode": label_mode(market.get("winning_bucket")),
                "wu_web_v1_max": "" if wu["max_value"] is None else f"{float(wu['max_value']):.1f}",
                "wu_web_v1_bucket": "" if wu["bucket"] is None else str(wu["bucket"]),
                "wu_web_v1_unit": meta["unit"],
                "wu_web_v1_observation_count": wu["observation_count"],
                "wu_web_v1_status": wu["status"],
                "wu_web_v1_obs_name": wu["obs_name"],
                "daily_archive_max_c": "" if daily_c is None else f"{daily_c:.1f}",
                "daily_archive_bucket": "" if daily_bucket is None else str(daily_bucket),
                "market_matches_wu_web_v1": bool_text(market_wu),
                "market_matches_daily_archive": bool_text(market_daily),
                "wu_web_matches_daily_archive": bool_text(wu_daily),
                "endpoint_url_redacted": redacted_wu_url(icao, local_date),
            }
        )
    slug = meta["slug"]
    csv_path = ANALYSIS_DIR / f"{slug}_wu_web_settlement_probe.csv"
    md_path = ANALYSIS_DIR / f"{slug}_wu_web_settlement_probe.md"
    json_path = ANALYSIS_DIR / f"{slug}_wu_web_settlement_probe.json"
    write_csv(csv_path, rows, FIELDS)
    summary = summarize_rows(icao, rows)
    write_json(json_path, {"summary": summary, "rows": rows})
    md_path.write_text(render_report(icao, rows, summary), encoding="utf-8")
    return {**summary, "csv": str(csv_path), "report": str(md_path), "json": str(json_path)}


def rate(rows: Sequence[Mapping[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def summarize_rows(icao: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    market_wu = rate(rows, "market_matches_wu_web_v1")
    market_daily = rate(rows, "market_matches_daily_archive")
    wu_daily = rate(rows, "wu_web_matches_daily_archive")
    obs_names = Counter(str(row.get("wu_web_v1_obs_name") or "") for row in rows if row.get("wu_web_v1_obs_name"))
    if not rows:
        status = "MISSING_MARKET_SAMPLE"
    elif market_wu[1] < 20:
        status = "WU_WEB_SAMPLE_THIN"
    elif market_wu[2] >= 0.95:
        status = "WU_WEB_MARKET_ALIGNED"
    else:
        status = "WU_WEB_REVIEW_REQUIRED"
    return {
        "icao": icao,
        "city": THIN_BASE_CITIES[icao]["city"],
        "rows": len(rows),
        "status": status,
        "market_wu_matches": market_wu[0],
        "market_wu_sample": market_wu[1],
        "market_wu_rate": market_wu[2],
        "market_daily_matches": market_daily[0],
        "market_daily_sample": market_daily[1],
        "market_daily_rate": market_daily[2],
        "wu_daily_matches": wu_daily[0],
        "wu_daily_sample": wu_daily[1],
        "wu_daily_rate": wu_daily[2],
        "dominant_obs_name": obs_names.most_common(1)[0][0] if obs_names else "",
    }


def render_report(icao: str, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any]) -> str:
    return "\n".join(
        [
            f"# {summary['city']} WU-Web Settlement Probe",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Station: `{icao}`.",
            f"- Status: `{summary['status']}`.",
            f"- Market vs WU-web: `{summary['market_wu_matches']}/{summary['market_wu_sample']}` (`{summary['market_wu_rate']}`).",
            f"- Market vs local daily archive: `{summary['market_daily_matches']}/{summary['market_daily_sample']}` (`{summary['market_daily_rate']}`).",
            f"- WU-web vs local daily archive: `{summary['wu_daily_matches']}/{summary['wu_daily_sample']}` (`{summary['wu_daily_rate']}`).",
            f"- Dominant WU obs name: `{summary['dominant_obs_name']}`.",
            "",
            "Decision:",
            "",
            "- Keep shadow-only until this probe is reviewed with closeout rules and forward evidence.",
            "- No alerting or execution settings were changed.",
            "",
        ]
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe thin-base WU-web settlement sources.")
    parser.add_argument("--city", action="append", choices=sorted(THIN_BASE_CITIES), help="ICAO to probe. Repeatable.")
    parser.add_argument("--all-thin-base", action="store_true")
    parser.add_argument("--since-date", default="")
    parser.add_argument("--limit", type=int, default=80, help="Latest N market dates per city; 0 means all.")
    parser.add_argument("--timeout-sec", type=int, default=20)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    cities = sorted(THIN_BASE_CITIES) if args.all_thin_base or not args.city else [item.upper() for item in args.city]
    limit = None if int(args.limit or 0) <= 0 else int(args.limit)
    rows = [run_city(icao, since_date=str(args.since_date or ""), limit=limit, timeout=int(args.timeout_sec)) for icao in cities]
    write_csv(ANALYSIS_DIR / "thin_base_wu_web_settlement_probe_summary.csv", rows, sorted(rows[0].keys()) if rows else [])
    write_json(
        ANALYSIS_DIR / "thin_base_wu_web_settlement_probe_summary.json",
        {"generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "rows": rows},
    )
    print(
        "thin_base_wu_web_settlement_probe "
        + " ".join(f"{row['icao']}={row['market_wu_matches']}/{row['market_wu_sample']}:{row['status']}" for row in rows)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
