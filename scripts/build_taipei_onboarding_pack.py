#!/usr/bin/env python3
from __future__ import annotations

"""Build Taipei/RCSS shadow-onboarding evidence artifacts.

This pack is evidence-only: it joins Taipei market history, RCSS history,
WU-web closeout probes, and a readiness passport. It never enables alerts,
execution, or trading permissions.
"""

import argparse
import csv
import json
import math
import re
import sys
import urllib.parse
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_config import WU_HISTORY_API_KEY
from project_paths import BASE_DIR
from core.project_runtime import fetch_text
from scripts.sync_shadow_forward_snapshots import apply_runtime_forward_snapshots_to_rows


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CITY = "Taipei"
CITY_ALIASES = {"Taipei"}
ICAO = "RCSS"
LOCATION_ID = "RCSS:9:TW"
TIMEZONE = "Asia/Taipei"
SETTLEMENT_SOURCE = "WU_WEB_RCSS_WHOLE_DEGREE_CELSIUS"

MARKET_RESEARCH_PATH = BASE_DIR / "data" / "weather_city_day_research.jsonl"
HOURLY_PATH = ANALYSIS_DIR / "RCSS_hourly_archive.csv"
DAILY_PATH = ANALYSIS_DIR / "RCSS_daily_max_series.csv"
MARKET_REFRESH_PATH = ANALYSIS_DIR / "taipei_market_history_refresh.csv"
PROBE_CSV_PATH = ANALYSIS_DIR / "taipei_wu_web_settlement_probe.csv"
PROBE_REPORT_PATH = ANALYSIS_DIR / "taipei_wu_web_settlement_probe.md"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "taipei" / "taipei_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "taipei_shadow_journal.csv"
JOURNAL_REPORT_PATH = ANALYSIS_DIR / "taipei_shadow_journal.md"
PASSPORT_PATH = ANALYSIS_DIR / "taipei_readiness_passport.md"
NEARBY_CANDIDATES_PATH = ANALYSIS_DIR / "taipei_nearby_candidates.csv"
SHADOW_PLAN_PATH = ANALYSIS_DIR / "taipei_shadow_upgrade_plan.csv"
RAW_DIR = BASE_DIR / "data" / "taipei" / "raw"

WU_WEB_HISTORICAL_API_URL = f"https://api.weather.com/v1/location/{LOCATION_ID}/observations/historical.json"

PROBE_FIELDS = [
    "local_date",
    "market_winning_bucket",
    "winning_label_mode",
    "wu_web_v1_max_c",
    "wu_web_v1_bucket_c",
    "wu_web_v1_observation_count",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "iem_rcss_max_c",
    "iem_bucket_c",
    "iem_observation_count",
    "market_matches_wu_web_v1",
    "market_matches_iem_rcss",
    "wu_web_matches_iem",
    "endpoint_url_redacted",
]

JOURNAL_FIELDS = [
    "local_date",
    "city",
    "station",
    "journal_phase",
    "trade_permission",
    "settlement_source",
    "market_winning_bucket",
    "winning_label_mode",
    "wu_web_v1_bucket_c",
    "wu_web_v1_max_c",
    "wu_web_v1_observation_count",
    "wu_web_v1_status",
    "wu_web_v1_obs_name",
    "iem_rcss_max_c",
    "iem_bucket_c",
    "market_matches_wu_web_v1",
    "wu_web_matches_iem",
    "market_matches_iem_rcss",
    "closeout_status",
    "forecast_snapshot_status",
    "live_snapshot_status",
    "market_snapshot_status",
    "manual_review_status",
    "endpoint_url_redacted",
    "updated_at_utc",
    "operator_notes",
]

NEARBY_CANDIDATES = (
    {
        "icao": "RCSS",
        "name": "Taipei Songshan Airport",
        "lat": 25.0697,
        "lon": 121.5525,
        "role": "settlement_truth_airport",
        "status": "PRIMARY_SETTLEMENT_SOURCE",
        "caveat": "Declared Polymarket settlement station via WU RCSS.",
    },
    {
        "icao": "RCTP",
        "name": "Taiwan Taoyuan International",
        "lat": 25.0797,
        "lon": 121.2342,
        "role": "airport_support",
        "status": "SUPPORT_ONLY",
        "caveat": "Major nearby airport; not settlement truth for Taipei Songshan markets.",
    },
    {
        "icao": "RCMQ",
        "name": "Taichung Ching Chuan Kang",
        "lat": 24.2647,
        "lon": 120.6206,
        "role": "west_taiwan_context",
        "status": "CONTEXT_ONLY",
        "caveat": "Regional heat and monsoon context only.",
    },
)


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text.lower() in {"m", "nan", "none", "null"}:
        return None
    try:
        parsed = float(text)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def whole_c(value: Any) -> Optional[int]:
    temp_c = safe_float(value)
    return None if temp_c is None else int(round(temp_c))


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


def write_jsonl(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[dict[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def bool_rate(rows: Sequence[dict[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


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
    return "exact" if low == high else "range"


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


def market_rows_by_date() -> dict[str, dict[str, Any]]:
    return {
        str(row.get("contract_date_iso") or ""): row
        for row in read_jsonl(MARKET_RESEARCH_PATH)
        if str(row.get("city") or row.get("raw_city") or "") in CITY_ALIASES and row.get("contract_date_iso")
    }


def iem_rows_by_date() -> dict[str, dict[str, str]]:
    return {str(row.get("local_date") or ""): row for row in read_csv(DAILY_PATH) if row.get("local_date")}


def select_target_dates(*, since_date: str = "", limit: Optional[int] = 90) -> list[str]:
    dates = [
        local_date
        for local_date, row in market_rows_by_date().items()
        if local_date and row.get("winning_bucket") and (not since_date or local_date >= since_date)
    ]
    dates = sorted(set(dates))
    return dates[-limit:] if limit is not None else dates


def wu_web_history_url(local_date: str, *, api_key: str = WU_HISTORY_API_KEY) -> str:
    params = {
        "apiKey": api_key,
        "units": "m",
        "startDate": local_date.replace("-", ""),
        "endDate": local_date.replace("-", ""),
    }
    return f"{WU_WEB_HISTORICAL_API_URL}?{urllib.parse.urlencode(params)}"


def redacted_wu_web_history_url(local_date: str) -> str:
    return wu_web_history_url(local_date, api_key="<redacted>")


def raw_payload_path(local_date: str) -> Path:
    return RAW_DIR / f"wu_web_rcss_{local_date}.json"


def fetch_wu_web_history_payload(local_date: str, *, use_cache: bool = True) -> dict[str, Any]:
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
    raw = fetch_text(
        wu_web_history_url(local_date),
        timeout=20,
        user_agent="PolymeteoTaipeiWUWebSettlementProbe/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="TaipeiWUWebSettlementProbe",
    )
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


def observation_local_date(observation: dict[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None or ZoneInfo is None:
        return ""
    dt = datetime.fromtimestamp(float(valid_time), timezone.utc).astimezone(ZoneInfo(TIMEZONE))
    return dt.date().isoformat()


def summarize_wu_web_payload(payload: dict[str, Any], local_date: str) -> dict[str, Any]:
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


def build_probe_row(local_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    market = market_rows_by_date().get(local_date) or {}
    iem = iem_rows_by_date().get(local_date) or {}
    wu_web = summarize_wu_web_payload(payload, local_date)
    winning_label = market.get("winning_bucket", "")
    iem_max_c = safe_float(iem.get("daily_max_c"))
    web_max_c = wu_web.get("wu_web_v1_max_c")
    market_web_match = bucket_matches_label(winning_label, web_max_c)
    market_iem_match = bucket_matches_label(winning_label, iem_max_c)
    web_iem_match = None if whole_c(web_max_c) is None or whole_c(iem_max_c) is None else whole_c(web_max_c) == whole_c(iem_max_c)
    return {
        "local_date": local_date,
        "market_winning_bucket": winning_label,
        "winning_label_mode": bucket_label_mode(winning_label),
        "wu_web_v1_max_c": "" if web_max_c is None else f"{float(web_max_c):.1f}",
        "wu_web_v1_bucket_c": "" if whole_c(web_max_c) is None else int(whole_c(web_max_c) or 0),
        "wu_web_v1_observation_count": wu_web["wu_web_v1_observation_count"],
        "wu_web_v1_status": wu_web["wu_web_v1_status"],
        "wu_web_v1_obs_name": wu_web["wu_web_v1_obs_name"],
        "iem_rcss_max_c": "" if iem_max_c is None else f"{float(iem_max_c):.1f}",
        "iem_bucket_c": "" if whole_c(iem_max_c) is None else int(whole_c(iem_max_c) or 0),
        "iem_observation_count": iem.get("observation_count", ""),
        "market_matches_wu_web_v1": "" if market_web_match is None else str(market_web_match).lower(),
        "market_matches_iem_rcss": "" if market_iem_match is None else str(market_iem_match).lower(),
        "wu_web_matches_iem": "" if web_iem_match is None else str(web_iem_match).lower(),
        "endpoint_url_redacted": redacted_wu_web_history_url(local_date),
    }


def build_journal_entry(probe_row: dict[str, Any], *, updated_at_utc: str) -> dict[str, Any]:
    market_web = str(probe_row.get("market_matches_wu_web_v1") or "")
    web_iem = str(probe_row.get("wu_web_matches_iem") or "")
    if market_web == "true" and web_iem == "true":
        closeout_status = "matched_wu_web_market_iem"
    elif market_web == "true":
        closeout_status = "matched_wu_web_market"
    elif not probe_row.get("wu_web_v1_max_c"):
        closeout_status = "missing_wu_web_closeout"
    else:
        closeout_status = "closeout_mismatch_review"
    return {
        "local_date": probe_row.get("local_date", ""),
        "city": CITY,
        "station": ICAO,
        "journal_phase": "backfilled_closeout_seed",
        "trade_permission": "shadow_only",
        "settlement_source": SETTLEMENT_SOURCE,
        "market_winning_bucket": probe_row.get("market_winning_bucket", ""),
        "winning_label_mode": probe_row.get("winning_label_mode", ""),
        "wu_web_v1_bucket_c": probe_row.get("wu_web_v1_bucket_c", ""),
        "wu_web_v1_max_c": probe_row.get("wu_web_v1_max_c", ""),
        "wu_web_v1_observation_count": probe_row.get("wu_web_v1_observation_count", ""),
        "wu_web_v1_status": probe_row.get("wu_web_v1_status", ""),
        "wu_web_v1_obs_name": probe_row.get("wu_web_v1_obs_name", ""),
        "iem_rcss_max_c": probe_row.get("iem_rcss_max_c", ""),
        "iem_bucket_c": probe_row.get("iem_bucket_c", ""),
        "market_matches_wu_web_v1": probe_row.get("market_matches_wu_web_v1", ""),
        "wu_web_matches_iem": probe_row.get("wu_web_matches_iem", ""),
        "market_matches_iem_rcss": probe_row.get("market_matches_iem_rcss", ""),
        "closeout_status": closeout_status,
        "forecast_snapshot_status": "missing_forward_runtime_snapshot",
        "live_snapshot_status": "missing_forward_runtime_snapshot",
        "market_snapshot_status": "settled_market_backfill",
        "manual_review_status": "not_reviewed",
        "endpoint_url_redacted": probe_row.get("endpoint_url_redacted", ""),
        "updated_at_utc": updated_at_utc,
        "operator_notes": "",
    }


def summarize_history() -> dict[str, Any]:
    hourly = read_csv(HOURLY_PATH)
    daily = read_csv(DAILY_PATH)
    dates = [str(row.get("local_date") or "") for row in daily if row.get("local_date")]
    full_days = [row for row in daily if int(safe_float(row.get("observation_count")) or 0) >= 24]
    return {
        "hourly_rows": len(hourly),
        "daily_rows": len(daily),
        "full_days": len(full_days),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "latest_complete_date": full_days[-1].get("local_date", "") if full_days else "",
        "status": "OK" if len(full_days) >= 365 else ("WATCH" if len(full_days) >= 20 else "MISSING"),
    }


def summarize_market() -> dict[str, Any]:
    scoped = [row for row in read_jsonl(MARKET_RESEARCH_PATH) if str(row.get("city") or row.get("raw_city") or "") in CITY_ALIASES]
    positions = Counter(str(row.get("winning_position") or "unknown") for row in scoped)
    sources = Counter(source for row in scoped for source in row.get("source_hints") or [])
    dates = sorted(str(row.get("contract_date_iso") or "") for row in scoped if row.get("contract_date_iso"))
    return {
        "city_days": len(scoped),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "positions": dict(sorted(positions.items())),
        "source_hints": dict(sorted(sources.items())),
        "status": "OK" if len(scoped) >= 30 else "WATCH",
    }


def summarize_probe(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    iem_matches, iem_sample, iem_rate = bool_rate(rows, "market_matches_iem_rcss")
    web_iem_matches, web_iem_sample, web_iem_rate = bool_rate(rows, "wu_web_matches_iem")
    status = "WU_WEB_MARKET_ALIGNED" if web_sample >= 30 and web_rate >= 0.95 else ("WU_WEB_NEEDS_MORE_REVIEW" if web_sample else "MISSING")
    return {
        "status": status,
        "sample_size": web_sample,
        "market_wu_web_matches": web_matches,
        "market_wu_web_match_rate": web_rate,
        "market_iem_matches": iem_matches,
        "market_iem_sample": iem_sample,
        "market_iem_match_rate": iem_rate,
        "wu_web_iem_matches": web_iem_matches,
        "wu_web_iem_sample": web_iem_sample,
        "wu_web_iem_match_rate": web_iem_rate,
    }


def summarize_journal(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    dates = sorted(str(row.get("local_date") or "") for row in rows if row.get("local_date"))
    web_matches, web_sample, web_rate = bool_rate(rows, "market_matches_wu_web_v1")
    forward_rows = [row for row in rows if str(row.get("forecast_snapshot_status") or "") not in {"", "missing_forward_runtime_snapshot"}]
    status = "READY_FOR_MANUAL_TRADE_REVIEW" if web_sample >= 30 and web_rate >= 0.95 and len(forward_rows) >= 20 else (
        "SEEDED_COLLECTING_FORWARD" if web_sample >= 30 and web_rate >= 0.95 else ("COLLECTING_REVIEW_REQUIRED" if web_sample else "MISSING")
    )
    return {
        "status": status,
        "entries": len(rows),
        "first_date": dates[0] if dates else "",
        "latest_date": dates[-1] if dates else "",
        "market_wu_web_matches": web_matches,
        "market_wu_web_sample": web_sample,
        "market_wu_web_match_rate": web_rate,
        "forward_snapshot_entries": len(forward_rows),
    }


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_km = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return radius_km * 2 * math.asin(math.sqrt(a))


def build_nearby_rows() -> list[dict[str, Any]]:
    rows = []
    for item in NEARBY_CANDIDATES:
        row = dict(item)
        row["distance_km"] = round(haversine_km(25.0697, 121.5525, float(row["lat"]), float(row["lon"])), 1)
        rows.append(row)
    return rows


def build_shadow_plan_rows(history: dict[str, Any], market: dict[str, Any], probe: dict[str, Any], journal: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"rank": "1", "workstream": "rcss_history", "status": history["status"], "next_action": "Extend RCSS archive beyond the initial May 2026 seed."},
        {"rank": "2", "workstream": "market_history_refresh", "status": market["status"], "next_action": "Keep Taipei Gamma series refresh current."},
        {"rank": "3", "workstream": "wu_web_closeout", "status": probe["status"], "next_action": "Maintain market-vs-WU closeout proof before any promotion review."},
        {"rank": "4", "workstream": "shadow_journal", "status": journal["status"], "next_action": "Collect forward forecast/live/market snapshots before promotion review."},
        {"rank": "5", "workstream": "trade_alerts", "status": "GATED", "next_action": "Keep Taipei out of trade alerts until source proof and forward evidence mature."},
    ]


def fmt_counter(payload: dict[str, Any]) -> str:
    return ", ".join(f"{key}={value}" for key, value in payload.items()) if payload else "none"


def render_probe_report(summary: dict[str, Any], *, rows: Sequence[dict[str, Any]]) -> str:
    return "\n".join(
        [
            "# Taipei WU-Web Settlement Probe",
            "",
            f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
            f"- Status: `{summary['status']}`.",
            f"- Rows: `{len(rows)}`.",
            f"- Market vs WU-web RCSS: `{summary['market_wu_web_matches']}/{summary['sample_size']}` = `{summary['market_wu_web_match_rate']}`.",
            f"- Market vs IEM/RCSS: `{summary['market_iem_matches']}/{summary['market_iem_sample']}` = `{summary['market_iem_match_rate']}`.",
            f"- WU-web vs IEM whole-C same bucket: `{summary['wu_web_iem_matches']}/{summary['wu_web_iem_sample']}` = `{summary['wu_web_iem_match_rate']}`.",
            "- Evidence-only; no live alerts or execution rules changed.",
            "",
        ]
    )


def render_journal_report(summary: dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Taipei Shadow Journal",
            "",
            f"- Status: `{summary['status']}`.",
            f"- Entries: `{summary['entries']}`; range `{summary['first_date']}` to `{summary['latest_date']}`.",
            f"- Market vs WU-web RCSS: `{summary['market_wu_web_matches']}/{summary['market_wu_web_sample']}` = `{summary['market_wu_web_match_rate']}`.",
            f"- Forward runtime snapshots: `{summary['forward_snapshot_entries']}`.",
            "- Taipei remains shadow-only.",
            "",
        ]
    )


def render_passport(history: dict[str, Any], market: dict[str, Any], probe: dict[str, Any], journal: dict[str, Any], nearby_rows: Sequence[dict[str, Any]]) -> str:
    if probe["status"] == "WU_WEB_MARKET_ALIGNED" and journal["status"] in {"SEEDED_COLLECTING_FORWARD", "READY_FOR_MANUAL_TRADE_REVIEW"}:
        final_status = "BLOCKED_SHADOW_FORWARD_COLLECTION"
    elif probe["sample_size"]:
        final_status = "BLOCKED_CLOSEOUT_REVIEW_REQUIRED"
    else:
        final_status = "BLOCKED_SHADOW_ONLY"
    nearby_line = "; ".join(f"{row['icao']} {row['name']} {row['distance_km']} km ({row['status']})" for row in nearby_rows)
    return "\n".join(
        [
            "# Taipei / RCSS Readiness Passport",
            "",
            f"- Generated: `{date.today().isoformat()}`.",
            f"- Final readiness status: `{final_status}`.",
            "- Trading posture: `shadow/research only`; do not enable execution or trade alerts.",
            "- Settlement source: `Weather Underground RCSS Taipei Songshan`, whole-degree Celsius.",
            "",
            "## Evidence Snapshot",
            "",
            f"- RCSS history: `{history['status']}`; hourly rows `{history['hourly_rows']}`, daily rows `{history['daily_rows']}`, range `{history['first_date']}` to `{history['latest_date']}`.",
            f"- Market research: `{market['status']}`; Taipei city-days `{market['city_days']}`, range `{market['first_date']}` to `{market['latest_date']}`.",
            f"- Winner positions: {fmt_counter(market['positions'])}; source hints: {fmt_counter(market['source_hints'])}.",
            f"- WU-web probe: `{probe['status']}`; sample `{probe['sample_size']}`, market vs WU-web `{probe['market_wu_web_match_rate']}`.",
            f"- Shadow journal: `{journal['status']}`; entries `{journal['entries']}`, forward snapshots `{journal['forward_snapshot_entries']}`.",
            f"- Nearby candidates: {nearby_line}.",
            "",
            "## Upgrade Gates",
            "",
            "| Gate | Status | Decision |",
            "| --- | --- | --- |",
            f"| Historical archive | `{history['status']}` | Extend beyond initial seed before promotion. |",
            f"| Market history | `{market['status']}` | Gamma series is seeded locally. |",
            f"| WU closeout proof | `{probe['status']}` | Must stay aligned and recent. |",
            f"| Shadow journal | `{journal['status']}` | Needs forward snapshots before promotion review. |",
            "| Alert/execution | `GATED` | Keep Taipei out of trading alerts. |",
            "",
        ]
    )


def build_pack(*, since_date: str = "", limit: Optional[int] = 90) -> dict[str, Any]:
    dates = select_target_dates(since_date=since_date, limit=limit)
    probe_rows = [build_probe_row(local_date, fetch_wu_web_history_payload(local_date)) for local_date in dates]
    write_csv(PROBE_CSV_PATH, probe_rows, PROBE_FIELDS)
    probe_summary = summarize_probe(probe_rows)
    PROBE_REPORT_PATH.write_text(render_probe_report(probe_summary, rows=probe_rows), encoding="utf-8")

    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    journal_rows = [build_journal_entry(row, updated_at_utc=updated_at) for row in probe_rows]
    journal_rows, _forward_sync = apply_runtime_forward_snapshots_to_rows(
        journal_rows,
        station=ICAO,
        city=CITY,
        fields=JOURNAL_FIELDS,
        settlement_source=SETTLEMENT_SOURCE,
    )
    write_jsonl(JOURNAL_JSONL_PATH, journal_rows)
    write_csv(JOURNAL_CSV_PATH, journal_rows, JOURNAL_FIELDS)
    journal_summary = summarize_journal(journal_rows)
    JOURNAL_REPORT_PATH.write_text(render_journal_report(journal_summary), encoding="utf-8")

    history = summarize_history()
    market = summarize_market()
    nearby_rows = build_nearby_rows()
    write_csv(NEARBY_CANDIDATES_PATH, nearby_rows, ["icao", "name", "lat", "lon", "distance_km", "role", "status", "caveat"])
    write_csv(SHADOW_PLAN_PATH, build_shadow_plan_rows(history, market, probe_summary, journal_summary), ["rank", "workstream", "status", "next_action"])
    PASSPORT_PATH.write_text(render_passport(history, market, probe_summary, journal_summary, nearby_rows), encoding="utf-8")
    return {
        "dates": len(dates),
        "history": history,
        "market": market,
        "probe": probe_summary,
        "journal": journal_summary,
        "passport": str(PASSPORT_PATH),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Taipei/RCSS shadow onboarding pack.")
    parser.add_argument("--since-date", default="", help="Only probe market dates on/after YYYY-MM-DD.")
    parser.add_argument("--limit", type=int, default=90, help="Probe latest N market dates; use 0 for all.")
    args = parser.parse_args()
    result = build_pack(since_date=str(args.since_date or ""), limit=None if int(args.limit or 0) <= 0 else int(args.limit))
    print(
        "Taipei onboarding pack OK: "
        f"dates={result['dates']} "
        f"history={result['history']['status']} "
        f"market={result['market']['status']} "
        f"probe={result['probe']['status']} "
        f"journal={result['journal']['status']} "
        f"passport={result['passport']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
