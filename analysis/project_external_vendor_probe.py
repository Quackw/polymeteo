from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: external vendor API readiness probe for Xweather / WeatherDesk
and Atmospheric G2.

This module does not bypass vendor access controls. It only checks whether
credentials are configured, builds official API URLs, optionally performs a
single authenticated probe, and writes an operator report.
"""

import json
import os
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from project_paths import BASE_DIR
from core.project_runtime import fetch_text


XWEATHER_CONDITIONS_BASE = "https://data.api.xweather.com/conditions"
XWEATHER_FORECASTS_BASE = "https://data.api.xweather.com/forecasts"

EXTERNAL_VENDOR_API_PROBE_MD = Path("reports/analysis/external_vendor_api_probe.md")
EXTERNAL_VENDOR_API_PROBE_JSON = Path("reports/analysis/external_vendor_api_probe.json")
EXTERNAL_VENDOR_API_PROBE_CSV = Path("reports/analysis/external_vendor_api_probe.csv")


DEFAULT_VENDOR_LOCATIONS: Dict[str, Dict[str, Any]] = {
    "LLBG": {"city": "Tel Aviv", "lat": 32.0114, "lon": 34.8867},
    "LTFM": {"city": "Istanbul", "lat": 41.2753, "lon": 28.7519},
    "UUWW": {"city": "Moscow", "lat": 55.5915, "lon": 37.2615},
    "LTAC": {"city": "Ankara", "lat": 40.1281, "lon": 32.9951},
    "EGLC": {"city": "London", "lat": 51.5053, "lon": 0.0553},
    "LFPB": {"city": "Paris Le Bourget", "lat": 48.9694, "lon": 2.4414},
}


def _clean_vendor_secret(value: object) -> str:
    text = str(value or "").strip()
    lowered = text.lower()
    if not text:
        return ""
    if lowered.startswith("your-") or lowered in {"changeme", "change-me", "placeholder", "none", "null"}:
        return ""
    return text


def external_vendor_credentials(env: Optional[Dict[str, str]] = None) -> Dict[str, Dict[str, str]]:
    env = os.environ if env is None else env
    return {
        "xweather": {
            "client_id": _clean_vendor_secret(env.get("XWEATHER_CLIENT_ID") or env.get("AERIS_CLIENT_ID")),
            "client_secret": _clean_vendor_secret(env.get("XWEATHER_CLIENT_SECRET") or env.get("AERIS_CLIENT_SECRET")),
        },
        "ag2": {
            "api_key": _clean_vendor_secret(env.get("AG2_API_KEY") or env.get("ATMOSPHERIC_G2_API_KEY")),
            "base_url": _clean_vendor_secret(env.get("AG2_BASE_URL") or env.get("ATMOSPHERIC_G2_BASE_URL")),
        },
    }


def build_xweather_url(
    endpoint: str,
    *,
    lat: float,
    lon: float,
    client_id: str,
    client_secret: str,
    params: Optional[Dict[str, Any]] = None,
) -> str:
    base = XWEATHER_CONDITIONS_BASE if endpoint == "conditions" else XWEATHER_FORECASTS_BASE
    query = {
        "client_id": client_id,
        "client_secret": client_secret,
    }
    if params:
        query.update({key: value for key, value in params.items() if value is not None and value != ""})
    return f"{base}/{lat:.4f},{lon:.4f}?{urllib.parse.urlencode(query)}"


def redacted_xweather_url(
    endpoint: str,
    *,
    lat: float,
    lon: float,
    params: Optional[Dict[str, Any]] = None,
) -> str:
    return build_xweather_url(
        endpoint,
        lat=lat,
        lon=lon,
        client_id="{XWEATHER_CLIENT_ID}",
        client_secret="{XWEATHER_CLIENT_SECRET}",
        params=params,
    )


def parse_xweather_probe_payload(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {"ok": False, "error": "empty_response"}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {"ok": False, "error": "invalid_json"}
    success = bool(payload.get("success")) if isinstance(payload, dict) else False
    response = payload.get("response") if isinstance(payload, dict) else None
    periods = []
    if isinstance(response, list) and response:
        periods = response[0].get("periods") or []
    elif isinstance(response, dict):
        periods = response.get("periods") or []
    sample = periods[0] if isinstance(periods, list) and periods else {}
    return {
        "ok": success and bool(periods),
        "error": "" if success else str(payload.get("error") or payload.get("message") or "api_error"),
        "period_count": len(periods) if isinstance(periods, list) else 0,
        "sample_time": sample.get("dateTimeISO") if isinstance(sample, dict) else "",
        "sample_temp_c": sample.get("tempC") if isinstance(sample, dict) else "",
        "sample_dewpoint_c": sample.get("dewpointC") if isinstance(sample, dict) else "",
        "sample_humidity": sample.get("humidity") if isinstance(sample, dict) else "",
        "sample_wind_speed_kts": sample.get("windSpeedKTS") if isinstance(sample, dict) else "",
    }


def probe_xweather(
    *,
    city_key: str = "LFPB",
    endpoint: str = "conditions",
    env: Optional[Dict[str, str]] = None,
    live: bool = False,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
) -> Dict[str, Any]:
    creds = external_vendor_credentials(env)["xweather"]
    location = DEFAULT_VENDOR_LOCATIONS.get(city_key, DEFAULT_VENDOR_LOCATIONS["LFPB"])
    params = {"filter": "1hr", "limit": 3}
    redacted_url = redacted_xweather_url(endpoint, lat=location["lat"], lon=location["lon"], params=params)

    if not creds["client_id"] or not creds["client_secret"]:
        return {
            "vendor": "xweather",
            "city_key": city_key,
            "city": location["city"],
            "endpoint": endpoint,
            "status": "missing_credentials",
            "live_attempted": False,
            "redacted_url": redacted_url,
            "note": "Set XWEATHER_CLIENT_ID and XWEATHER_CLIENT_SECRET to run a live probe.",
        }

    if not live:
        return {
            "vendor": "xweather",
            "city_key": city_key,
            "city": location["city"],
            "endpoint": endpoint,
            "status": "credentials_present_dry_run",
            "live_attempted": False,
            "redacted_url": redacted_url,
            "note": "Credentials exist; live probe skipped by default.",
        }

    url = build_xweather_url(
        endpoint,
        lat=location["lat"],
        lon=location["lon"],
        client_id=creds["client_id"],
        client_secret=creds["client_secret"],
        params=params,
    )
    fetch = fetcher or (
        lambda request_url: fetch_text(
            request_url,
            timeout=10,
            user_agent="PolymeteoExternalVendorProbe/1.0",
            accept="application/json",
            retries=0,
            source="XweatherProbe",
        )
    )
    parsed = parse_xweather_probe_payload(fetch(url))
    status = "ok" if parsed.get("ok") else "live_probe_failed"
    return {
        "vendor": "xweather",
        "city_key": city_key,
        "city": location["city"],
        "endpoint": endpoint,
        "status": status,
        "live_attempted": True,
        "redacted_url": redacted_url,
        **parsed,
    }


def probe_ag2(env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    creds = external_vendor_credentials(env)["ag2"]
    if not creds["api_key"] or not creds["base_url"]:
        return {
            "vendor": "ag2",
            "status": "vendor_gated_missing_credentials",
            "live_attempted": False,
            "note": "AG2 public product pages describe REST APIs, but base URL and auth are subscription/vendor-provided.",
        }
    return {
        "vendor": "ag2",
        "status": "credentials_present_manual_schema_needed",
        "live_attempted": False,
        "redacted_url": creds["base_url"].rstrip("/") + "/...",
        "note": "Credentials are present, but request schema must be confirmed from AG2/IBM contract docs before probing.",
    }


def build_external_vendor_probe(env: Optional[Dict[str, str]] = None, live: bool = False) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    for city_key in ("LFPB", "LLBG", "LTFM", "UUWW", "LTAC", "EGLC"):
        rows.append(probe_xweather(city_key=city_key, endpoint="conditions", env=env, live=live))
        rows.append(probe_xweather(city_key=city_key, endpoint="forecasts", env=env, live=live))
    rows.append(probe_ag2(env))
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "live_probe": live,
        "rows": rows,
        "verdict": external_vendor_probe_verdict(rows),
    }


def external_vendor_probe_verdict(rows: List[Dict[str, Any]]) -> str:
    statuses = {str(row.get("status")) for row in rows}
    if "ok" in statuses:
        return "PARTIAL_API_CONNECTED"
    if "credentials_present_dry_run" in statuses:
        return "CREDENTIALS_PRESENT_READY_FOR_LIVE_PROBE"
    if statuses == {"missing_credentials", "vendor_gated_missing_credentials"}:
        return "BLOCKED_MISSING_VENDOR_CREDENTIALS"
    return "PENDING_VENDOR_ACCESS"


def render_external_vendor_probe_md(payload: Dict[str, Any]) -> str:
    rows = payload.get("rows") or []
    xweather_rows = [row for row in rows if row.get("vendor") == "xweather"]
    ag2_rows = [row for row in rows if row.get("vendor") == "ag2"]
    xweather_statuses = sorted({str(row.get("status")) for row in xweather_rows})
    ag2_statuses = sorted({str(row.get("status")) for row in ag2_rows})
    sample_url = ""
    for row in xweather_rows:
        sample_url = str(row.get("redacted_url") or "")
        if sample_url:
            break

    lines = [
        "# External Vendor API Probe",
        "",
        f"Generated at UTC: {payload.get('generated_at_utc')}",
        f"Verdict: **{payload.get('verdict')}**",
        "",
        "## Xweather / WeatherDesk",
        "",
        f"- Statuses: {', '.join(xweather_statuses) if xweather_statuses else 'none'}",
        "- Required env: `XWEATHER_CLIENT_ID`, `XWEATHER_CLIENT_SECRET`.",
        "- Useful endpoints for us: `/conditions` for current/historical hourly conditions and `/forecasts` for up to 15-day forecasts.",
        f"- Example redacted URL: `{sample_url}`",
        "",
        "What it can give us:",
        "",
        "- station/point current conditions and historical hourly series;",
        "- hourly forecast variables for Tmax/Tmin reasoning;",
        "- dew point, humidity, wind, pressure, solar radiation fields where available;",
        "- external support/challenger layer, not settlement truth.",
        "",
        "## Atmospheric G2",
        "",
        f"- Statuses: {', '.join(ag2_statuses) if ag2_statuses else 'none'}",
        "- Required env if contract docs provide it: `AG2_API_KEY`, `AG2_BASE_URL`.",
        "- Public pages describe REST-based APIs, but request schema/auth are vendor-gated.",
        "- WeatherMaker can export forecasts as CSV/PNG; that may be the first practical ingestion path before API.",
        "",
        "## Safety",
        "",
        "- No vendor output should become settlement truth.",
        "- Vendor data should enter only as `external_vendor_signal` / `challenger` for at least 30 stable days.",
        "- If vendor and source truth disagree, source/settlement truth remains higher priority.",
    ]
    return "\n".join(lines) + "\n"


def write_external_vendor_probe_outputs(
    repo_root: Optional[Path] = None,
    *,
    env: Optional[Dict[str, str]] = None,
    live: bool = False,
) -> Dict[str, Path]:
    root = repo_root or BASE_DIR
    payload = build_external_vendor_probe(env=env, live=live)
    md_path = root / EXTERNAL_VENDOR_API_PROBE_MD
    json_path = root / EXTERNAL_VENDOR_API_PROBE_JSON
    csv_path = root / EXTERNAL_VENDOR_API_PROBE_CSV
    _write_text(md_path, render_external_vendor_probe_md(payload))
    _write_text(json_path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    _write_csv(csv_path, payload.get("rows") or [])
    return {"md": md_path, "json": json_path, "csv": csv_path}


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        import csv

        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    write_external_vendor_probe_outputs(live=False)
