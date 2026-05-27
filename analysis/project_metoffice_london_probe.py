from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only Met Office SiteSpecific London probe.

This script never changes runtime truth, thresholds, alerts, Telegram routing, or
trading logic. It only checks whether the Met Office SiteSpecific API key is
available and whether London/EGLC forecast data can be retrieved for analysis.
"""

import csv
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from project_paths import BASE_DIR
from analysis.project_source_quota_guard import DEFAULT_LEDGER, quota_decision, record_source_call


BASE = BASE_DIR
OUT_DIR = BASE / "reports" / "ensemble" / "expansion"
RUN_DATE = os.environ.get("RUN_DATE", "2026-04-28")
LAT = 51.5050
LON = 0.0553
CITY = "EGLC"
API_KEY_ENV = "METOFFICE_SITESPECIFIC_API_KEY"
QUOTA_SOURCE = "metoffice_sitespecific"


def load_local_env_file(base: Path = BASE) -> None:
    path = base / ".env"
    if not path.exists():
        return
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        if not key or key in os.environ:
            continue
        os.environ[key] = value.strip().strip('"').strip("'")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fetch_json(url: str, api_key: str) -> Dict[str, Any]:
    start = time.monotonic()
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "polymeteo-metoffice-london-probe/1.0",
            "apikey": api_key,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=12.0) as response:
            raw = response.read()
            status_code = int(getattr(response, "status", 200) or 200)
        text = raw.decode("utf-8", errors="replace")
        try:
            payload: Any = json.loads(text)
        except json.JSONDecodeError:
            payload = {"raw_preview": text[:1000]}
        return {
            "ok": 200 <= status_code < 300,
            "status_code": status_code,
            "latency_ms": round((time.monotonic() - start) * 1000, 1),
            "url": url,
            "payload": payload,
        }
    except urllib.error.HTTPError as exc:
        body = exc.read(1000).decode("utf-8", errors="replace") if hasattr(exc, "read") else ""
        return {
            "ok": False,
            "status_code": int(getattr(exc, "code", 0) or 0),
            "latency_ms": round((time.monotonic() - start) * 1000, 1),
            "url": url,
            "error": f"HTTPError {getattr(exc, 'code', 'n/a')}: {getattr(exc, 'reason', exc)}",
            "raw_preview": body,
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "ok": False,
            "status_code": "n/a",
            "latency_ms": round((time.monotonic() - start) * 1000, 1),
            "url": url,
            "error": f"{type(exc).__name__}: {exc}",
        }


def endpoint_url(kind: str) -> str:
    query = urllib.parse.urlencode({"latitude": f"{LAT:.4f}", "longitude": f"{LON:.4f}"})
    return f"https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/{kind}?{query}"


def guarded_fetch_json(kind: str, url: str, api_key: str) -> Dict[str, Any]:
    decision = quota_decision(QUOTA_SOURCE, planned_calls=1)
    if not decision.allowed:
        return {
            "ok": False,
            "status_code": "n/a",
            "latency_ms": 0,
            "url": url,
            "quota_status": decision.status,
            "quota_used_today": decision.used_today,
            "error": decision.reason,
        }
    result = fetch_json(url, api_key)
    result["quota_status"] = decision.status
    result["quota_used_today_before_call"] = decision.used_today
    record_source_call(
        source=QUOTA_SOURCE,
        endpoint=kind,
        city=CITY,
        status_code=result.get("status_code", "n/a"),
        ok=bool(result.get("ok")),
        quota_status=decision.status,
        path=DEFAULT_LEDGER,
    )
    return result


def walk_values(value: Any, parent_key: str = "") -> Iterable[Tuple[str, float]]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            yield from walk_values(child, str(key))
    elif isinstance(value, list):
        for child in value:
            yield from walk_values(child, parent_key)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        key = parent_key.lower()
        if any(marker in key for marker in ("temperature", "temp", "screent", "airtemp")):
            yield parent_key, float(value)


def extract_temperature_values(results: Mapping[str, Any]) -> List[float]:
    values: List[float] = []
    for result in results.values():
        payload = result.get("payload") if isinstance(result, Mapping) else None
        if payload is None:
            continue
        values.extend(value for _, value in walk_values(payload))
    return [value for value in values if -50.0 <= value <= 60.0]


def metoffice_time_series(results: Mapping[str, Any], endpoint: str) -> List[Mapping[str, Any]]:
    result = results.get(endpoint)
    payload = result.get("payload") if isinstance(result, Mapping) else None
    if not isinstance(payload, Mapping):
        return []
    features = payload.get("features")
    if not isinstance(features, list) or not features:
        return []
    properties = features[0].get("properties") if isinstance(features[0], Mapping) else None
    if not isinstance(properties, Mapping):
        return []
    series = properties.get("timeSeries")
    if not isinstance(series, list):
        return []
    return [row for row in series if isinstance(row, Mapping)]


def extract_metoffice_signal(results: Mapping[str, Any]) -> Dict[str, Optional[float]]:
    daily_series = metoffice_time_series(results, "daily")
    hourly_series = metoffice_time_series(results, "hourly")
    daily_tmax = [safe_float(row.get("dayMaxScreenTemperature")) for row in daily_series]
    daily_tmax = [value for value in daily_tmax if value is not None]
    hourly_screen = [safe_float(row.get("screenTemperature")) for row in hourly_series]
    hourly_screen = [value for value in hourly_screen if value is not None]
    hourly_max_screen = [safe_float(row.get("maxScreenAirTemp")) for row in hourly_series]
    hourly_max_screen = [value for value in hourly_max_screen if value is not None]
    first_five = daily_tmax[:5]
    return {
        "daily_tmax_mean_5d": sum(first_five) / len(first_five) if first_five else None,
        "daily_tmax_min": min(daily_tmax) if daily_tmax else None,
        "daily_tmax_max": max(daily_tmax) if daily_tmax else None,
        "daily_days": float(len(daily_tmax)),
        "hourly_screen_max": max(hourly_screen) if hourly_screen else None,
        "hourly_max_screen_air_temp": max(hourly_max_screen) if hourly_max_screen else None,
        "hourly_points": float(len(hourly_screen)),
    }


def read_primary_baseline() -> Dict[str, Optional[float]]:
    path = OUT_DIR / "comparison_matrix_2026-04-28.csv"
    baseline = {"primary_mean_5d": None, "primary_spread_5d": None, "dwd_delta": None, "meteoblue_delta": None}
    if not path.exists():
        return baseline
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except Exception:
        return baseline

    for row in rows:
        if row.get("city") != CITY:
            continue
        source = row.get("source", "")
        if source == "DWD ICON-EU":
            baseline["primary_mean_5d"] = safe_float(row.get("primary_mean_5d_c"))
            baseline["primary_spread_5d"] = safe_float(row.get("primary_spread_5d_c"))
            baseline["dwd_delta"] = safe_float(row.get("delta_vs_primary_c"))
        if source == "Meteoblue multimodel-1h":
            baseline["meteoblue_delta"] = safe_float(row.get("delta_vs_primary_c"))
    return baseline


def safe_float(value: Any) -> Optional[float]:
    try:
        if value in (None, "", "n/a"):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def render_stats(
    status: str,
    results: Mapping[str, Any],
    temps: List[float],
    baseline: Mapping[str, Optional[float]],
    signal: Mapping[str, Optional[float]],
) -> str:
    daily_tmax_mean = signal.get("daily_tmax_mean_5d")
    delta = (
        daily_tmax_mean - baseline["primary_mean_5d"]
        if daily_tmax_mean is not None and baseline.get("primary_mean_5d") is not None
        else None
    )

    endpoint_rows = []
    for name, result in results.items():
        ok = "`OK`" if result.get("ok") else "`FAIL`"
        endpoint_rows.append(
            f"| {name} | {ok} | {result.get('status_code', 'n/a')} | {result.get('latency_ms', 'n/a')} | "
            f"{result.get('error') or result.get('raw_preview', 'n/a')} |"
        )

    verdict = "TOKEN_MISSING"
    recommendation = "Add METOFFICE_SITESPECIFIC_API_KEY to local .env or automation env, then rerun probe."
    if status == "OK" and daily_tmax_mean is not None:
        verdict = "USEFUL_CHECK"
        recommendation = "Use as London/EGLC provider-direct shadow forecast; compare against WU settlement and Open-Meteo before any gate uplift."
    elif status == "OK":
        verdict = "NO_TMAX_PARSED"
        recommendation = "Endpoint works, but parser did not find dayMaxScreenTemperature; update schema mapping before edge use."
    elif status != "TOKEN_MISSING":
        verdict = "ACCESS_FAILED"
        recommendation = "Keep Met Office disabled until endpoint/auth details are corrected."

    def fmt(value: Optional[float]) -> str:
        return "n/a" if value is None else f"{value:.2f}"

    return "\n".join(
        [
            f"# UK Met Office SiteSpecific London Probe - {RUN_DATE}",
            "",
            f"- City: `{CITY}` London City Airport shadow forecast",
            f"- Coordinates: `{LAT:.4f}, {LON:.4f}`",
            f"- Status: `{status}`",
            f"- Verdict: `{verdict}`",
            f"- Temperature values parsed: `{len(temps)}`",
            f"- Daily Tmax mean 5d: `{fmt(daily_tmax_mean)}` C",
            f"- Daily Tmax min/max in response: `{fmt(signal.get('daily_tmax_min'))} / {fmt(signal.get('daily_tmax_max'))}` C",
            f"- Hourly screen/maxScreenAirTemp max: `{fmt(signal.get('hourly_screen_max'))} / {fmt(signal.get('hourly_max_screen_air_temp'))}` C",
            f"- Primary mean/spread from comparison matrix: `{fmt(baseline.get('primary_mean_5d'))} / {fmt(baseline.get('primary_spread_5d'))}` C",
            f"- Delta vs primary mean: `{fmt(delta)}` C",
            f"- Quota ledger: `data/source_quota_ledger.jsonl`",
            "",
            "## Endpoint Checks",
            "",
            "| Endpoint | Result | HTTP | Latency ms | Detail |",
            "| --- | --- | ---: | ---: | --- |",
            *endpoint_rows,
            "",
            "## Recommendation",
            "",
            recommendation,
            "",
            "## Guardrail",
            "",
            "Shadow/report-only source. Do not use as WU settlement truth and do not change London runtime gates from this probe alone.",
            "",
        ]
    )


def main() -> None:
    load_local_env_file()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    api_key = os.environ.get(API_KEY_ENV, "").strip()
    if not api_key:
        raw = {
            "source": "UK Met Office SiteSpecific",
            "city": CITY,
            "generated_at_utc": now_iso(),
            "status": "TOKEN_MISSING",
            "env_key": API_KEY_ENV,
            "secret_saved": False,
            "results": {},
        }
        temps: List[float] = []
    else:
        results = {
            "hourly": guarded_fetch_json("hourly", endpoint_url("hourly"), api_key),
            "daily": guarded_fetch_json("daily", endpoint_url("daily"), api_key),
        }
        status = "OK" if any(result.get("ok") for result in results.values()) else "DOWN"
        temps = extract_temperature_values(results)
        raw = {
            "source": "UK Met Office SiteSpecific",
            "city": CITY,
            "generated_at_utc": now_iso(),
            "status": status,
            "env_key": API_KEY_ENV,
            "secret_saved": False,
            "results": results,
        }

    baseline = read_primary_baseline()
    raw_path = OUT_DIR / f"uk_metoffice_sitespecific_london_{RUN_DATE}.json"
    stats_path = OUT_DIR / f"uk_metoffice_sitespecific_stats_{RUN_DATE}.md"
    raw_path.write_text(json.dumps(raw, indent=2, sort_keys=True), encoding="utf-8")
    signal = extract_metoffice_signal(raw["results"])
    stats_path.write_text(render_stats(str(raw["status"]), raw["results"], temps, baseline, signal), encoding="utf-8")
    print(f"wrote {raw_path}")
    print(f"wrote {stats_path}")


if __name__ == "__main__":
    main()
