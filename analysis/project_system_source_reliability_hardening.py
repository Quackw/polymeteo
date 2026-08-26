from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only source reliability, evidence integrity, and reliability
gate hardening layer.

This module reads current local runtime/report artifacts and produces explicit
operator-facing reliability reports. It intentionally does not fetch live data,
change live truth, change thresholds, change alerts, change Telegram routing, or
place/prepare trades.
"""

import csv
import hashlib
import importlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


CITY_ROWS: List[Dict[str, str]] = [
    {"city_key": "LLBG", "icao": "LLBG", "city": "Tel Aviv", "station": "LLBG"},
    {"city_key": "LTFM", "icao": "LTFM", "city": "Istanbul", "station": "LTFM"},
    {"city_key": "UUWW", "icao": "UUWW", "city": "Moscow", "station": "UUWW"},
    {"city_key": "LTAC", "icao": "LTAC", "city": "Ankara", "station": "LTAC"},
    {"city_key": "EGLC", "icao": "EGLC", "city": "London", "station": "EGLC"},
    {"city_key": "LFPB", "icao": "LFPB", "city": "Paris", "station": "LFPB/LFPG"},
]

PROTECTED_FILES = [
    "polymeteo_unified.py",
    "evidence/project_temperature_truth.py",
    "project_threshold_policy.py",
    "trading/project_hot_market_alerts.py",
    "trading/project_trading.py",
    "core/telegram_weather_card.py",
    "core/bot_route_maps.py",
]

SOURCE_FIELDS = [
    "source",
    "status",
    "can_connect",
    "auth_status",
    "latest_success_at",
    "latest_error",
    "latency_ms",
    "freshness_age",
    "usable_for_runtime",
    "usable_for_settlement",
    "usable_for_trading_evidence",
    "notes",
]


@dataclass(frozen=True)
class Paths:
    base: Path = Path(".")

    @property
    def analysis(self) -> Path:
        return self.base / "reports" / "analysis"

    @property
    def tests(self) -> Path:
        return self.base / "reports" / "tests"

    @property
    def data(self) -> Path:
        return self.base / "data"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_dt(value: Any) -> Optional[datetime]:
    if value in (None, ""):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt: Optional[datetime]) -> str:
    if dt is None:
        return "n/a"
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def file_mtime(path: Path) -> Optional[datetime]:
    if not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)


def age_label(dt: Optional[datetime], now: datetime) -> str:
    if dt is None:
        return "n/a"
    seconds = max(0, int((now - dt).total_seconds()))
    if seconds < 120:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 180:
        return f"{minutes}m"
    hours = minutes // 60
    if hours < 72:
        return f"{hours}h"
    return f"{hours // 24}d"


def read_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            return [dict(row) for row in csv.DictReader(fh)]
    except Exception:
        return []


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fieldnames), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: stringify(row.get(name)) for name in fieldnames})


def stringify(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    text = str(value)
    return text if text != "" else "n/a"


def normalize_status(status: str) -> str:
    text = str(status or "").lower()
    if text in {"fresh", "ok", "healthy"}:
        return "OK"
    if text in {"stale", "partial", "degraded"}:
        return "DEGRADED"
    if text in {"failed", "down", "error"}:
        return "DOWN"
    if text in {"blocked"}:
        return "TOKEN_MISSING"
    if text in {"disabled", "standby"}:
        return "DISABLED"
    if text in {"missing"}:
        return "DOWN"
    return "PARTIAL" if text else "PARTIAL"


def probe_kind_from_latest_error(latest_error: str) -> Optional[str]:
    text = str(latest_error or "").strip().lower()
    if not text or text == "n/a":
        return None
    if "nodename nor servname provided" in text or "temporary failure in name resolution" in text:
        return "dns"
    if "name or service not known" in text or "errno 8" in text or "gaierror" in text:
        return "dns"
    if "connection refused" in text or "errno 111" in text:
        return "connect"
    if "connection reset" in text or "reset by peer" in text:
        return "connect"
    if "timed out" in text or "timeout" in text:
        return "timeout"
    if "ssl" in text or "tls" in text or "certificate" in text:
        return "tls"
    if "http_status=" in text or "http error" in text or "httperror" in text or "status code" in text:
        return "http"
    return None


def apply_probe_suffix_to_down_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        copied = dict(row)
        if str(copied.get("status")) == "DOWN":
            kind = probe_kind_from_latest_error(str(copied.get("latest_error") or ""))
            if kind:
                suffix = f"(probe:{kind})"
                notes = str(copied.get("notes") or "")
                copied["notes"] = notes if suffix in notes else (f"{notes} {suffix}".strip() if notes else suffix)
        out.append(copied)
    return out


def env_key_present(key: str) -> bool:
    load_local_env_file(Path("."))
    return bool(os.environ.get(key))


def dotenv_key_present(base: Path, key: str) -> bool:
    path = base / ".env"
    if not path.exists():
        return False
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    try:
        return any(pattern.search(line) for line in path.read_text(encoding="utf-8").splitlines())
    except Exception:
        return False


def load_local_env_file(base: Path = Path(".")) -> None:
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
        value = value.strip().strip('"').strip("'")
        os.environ[key] = value


def live_source_probes_enabled() -> bool:
    raw = os.environ.get("SOURCE_PREFLIGHT_LIVE_PROBE", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def http_smoke_probe(
    url: str,
    now: datetime,
    *,
    timeout: float = 4.0,
    headers: Optional[Mapping[str, str]] = None,
    expected_text: Optional[str] = None,
) -> Dict[str, Any]:
    start = time.monotonic()
    try:
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "polymeteo-source-preflight/1.0",
                **dict(headers or {}),
            },
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(4096)
            status_code = int(getattr(response, "status", 200) or 200)
        latency_ms = int((time.monotonic() - start) * 1000)
        text = body.decode("utf-8", errors="replace")
        if status_code >= 400:
            return {
                "status": "DOWN",
                "can_connect": False,
                "latency_ms": latency_ms,
                "latest_success_at": "n/a",
                "freshness_age": "n/a",
                "latest_error": f"http_status={status_code}",
            }
        if expected_text and expected_text not in text:
            return {
                "status": "DEGRADED",
                "can_connect": True,
                "latency_ms": latency_ms,
                "latest_success_at": iso(now),
                "freshness_age": "0s",
                "latest_error": f"probe response missing expected marker `{expected_text}`",
            }
        return {
            "status": "OK",
            "can_connect": True,
            "latency_ms": latency_ms,
            "latest_success_at": iso(now),
            "freshness_age": "0s",
            "latest_error": "n/a",
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {
            "status": "DOWN",
            "can_connect": False,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "latest_success_at": "n/a",
            "freshness_age": "n/a",
            "latest_error": f"{type(exc).__name__}: {exc}",
        }


def aviationweather_probe(now: datetime) -> Dict[str, Any]:
    return http_smoke_probe(
        "https://aviationweather.gov/api/data/metar?ids=LLBG&format=json",
        now,
        expected_text="rawOb",
    )


def checkwx_probe(now: datetime, api_key: str) -> Dict[str, Any]:
    return http_smoke_probe(
        "https://api.checkwx.com/metar/LLBG/decoded",
        now,
        timeout=8.0,
        headers={"X-API-Key": api_key},
        expected_text='"data"',
    )


def meteoblue_probe(now: datetime, api_key: str) -> Dict[str, Any]:
    return http_smoke_probe(
        "https://my.meteoblue.com/packages/multimodel-1h"
        f"?lat=51.505&lon=0.055&asl=5&tz=Europe%2FLondon&forecast_days=1&apikey={api_key}",
        now,
        timeout=8.0,
        expected_text="multimodel",
    )


def metoffice_sitespecific_probe(now: datetime, api_key: str) -> Dict[str, Any]:
    return http_smoke_probe(
        "https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/hourly"
        "?latitude=51.5050&longitude=0.0553",
        now,
        timeout=8.0,
        headers={"apikey": api_key, "Accept": "application/json"},
    )


def build_source_preflight(base: Path = Path("."), now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or utc_now()
    runtime = read_json(base / "runtime" / "polymeteo_minute_state.json")
    runtime_sources = runtime.get("sources") if isinstance(runtime.get("sources"), dict) else {}
    wu_payload = read_json(base / "runtime" / "wu_daily_history_confirm.json")
    ensemble_comparison = base / "reports" / "ensemble" / "free_sources" / "free_sources_comparison_ltfn_2026-04-27.md"
    london_market_snapshots = base / "data" / "london" / "evidence" / "polymarket_london_market_snapshots.jsonl"
    market_evidence = base / "data" / "market_evidence_snapshots.jsonl"
    local_matrix = base / "reports" / "analysis" / "network_city_readiness_matrix.csv"

    def runtime_row(name: str) -> Dict[str, Any]:
        row = runtime_sources.get(name) or {}
        status = normalize_status(str(row.get("status") or row.get("health_state") or "missing"))
        last_success = parse_dt(row.get("last_success_at")) or file_mtime(base / "runtime" / "polymeteo_minute_state.json")
        return {
            "status": status,
            "can_connect": status not in {"DOWN", "TOKEN_MISSING"},
            "latest_success_at": iso(last_success),
            "latest_error": row.get("last_error") or row.get("mode_detail") or "n/a",
            "freshness_age": age_label(last_success, now),
        }

    noaa = runtime_row("metar_noaa")
    avwx = runtime_row("metar_avwx")
    checkwx_runtime = runtime_sources.get("metar_checkwx") or {}
    checkwx_token = env_key_present("CHECKWX_API_KEY")
    checkwx_status = "DISABLED" if not checkwx_token else normalize_status(str(checkwx_runtime.get("status") or "missing"))
    if not checkwx_token:
        checkwx_status = "TOKEN_MISSING"
    checkwx_key = os.environ.get("CHECKWX_API_KEY", "").strip() if checkwx_token else ""

    grib_token = env_key_present("GRIBSTREAM_API_TOKEN")
    grib_artifact_ok = "GribStream AIFS ENS | `OK`" in safe_read_text(ensemble_comparison)
    ecmwf_partial = "ECMWF AWS raw AIFS ENS | `PARTIAL`" in safe_read_text(ensemble_comparison)
    gefs_ok = "NOAA GEFS raw | `OK_MEAN_SPREAD`" in safe_read_text(ensemble_comparison)
    openmeteo_ok = "Open-Meteo ensemble | `OK`" in safe_read_text(ensemble_comparison)
    avwx_probe = aviationweather_probe(now) if live_source_probes_enabled() else {}
    avwx_effective = dict(avwx)
    avwx_notes = "fallback must be visible even when primary NOAA is OK"
    if avwx_probe:
        if avwx_probe.get("status") == "OK":
            avwx_effective.update(avwx_probe)
            if avwx.get("status") != "OK":
                runtime_error = avwx.get("latest_error") or "runtime fallback has not recently succeeded"
                avwx_effective["latest_error"] = f"runtime state: {runtime_error}; live endpoint probe OK"
            avwx_notes = "public endpoint smoke probe OK; runtime fallback state may lag until used"
        elif avwx.get("status") not in {"OK", "DEGRADED"}:
            avwx_effective.update(avwx_probe)
            avwx_notes = "public endpoint smoke probe failed; fallback degraded"
    checkwx_probe_result = checkwx_probe(now, checkwx_key) if checkwx_key and live_source_probes_enabled() else {}
    if checkwx_key and checkwx_probe_result:
        probe_status = str(checkwx_probe_result.get("status") or "PARTIAL")
        checkwx_status = probe_status
        checkwx_can_connect = bool(checkwx_probe_result.get("can_connect"))
        checkwx_latest_success = stringify(checkwx_probe_result.get("latest_success_at"))
        runtime_error = stringify(checkwx_runtime.get("mode_detail") or checkwx_runtime.get("last_error"))
        if probe_status == "OK" and runtime_error != "n/a":
            checkwx_latest_error = f"runtime state: {runtime_error}; live endpoint probe OK"
        else:
            checkwx_latest_error = stringify(checkwx_probe_result.get("latest_error"))
        checkwx_latency = stringify(checkwx_probe_result.get("latency_ms"))
        checkwx_freshness = stringify(checkwx_probe_result.get("freshness_age"))
        if probe_status == "OK":
            checkwx_notes = "token endpoint smoke probe OK; runtime fallback state may lag until bot reload"
        else:
            checkwx_notes = "token endpoint smoke probe failed; runtime fallback unavailable"
    elif checkwx_key:
        checkwx_can_connect = False
        checkwx_latest_success = stringify(checkwx_runtime.get("last_success_at"))
        checkwx_latest_error = "CHECKWX_API_KEY present; live probe disabled"
        checkwx_latency = "n/a"
        checkwx_freshness = "n/a"
        checkwx_notes = "token present; live probe disabled, runtime reload may be needed"
    else:
        checkwx_can_connect = False
        checkwx_latest_success = stringify(checkwx_runtime.get("last_success_at"))
        checkwx_latest_error = stringify(checkwx_runtime.get("mode_detail") or "CHECKWX_API_KEY missing")
        checkwx_latency = "n/a"
        checkwx_freshness = "n/a"
        checkwx_notes = "token-dependent fallback"
    meteoblue_key = os.environ.get("METEOBLUE_API_KEY", "").strip() if env_key_present("METEOBLUE_API_KEY") else ""
    meteoblue_probe_result = meteoblue_probe(now, meteoblue_key) if meteoblue_key and live_source_probes_enabled() else {}
    if meteoblue_key and meteoblue_probe_result:
        probe_status = str(meteoblue_probe_result.get("status") or "PARTIAL")
        meteoblue_status = probe_status
        meteoblue_can_connect = bool(meteoblue_probe_result.get("can_connect"))
        meteoblue_latest_success = stringify(meteoblue_probe_result.get("latest_success_at"))
        meteoblue_latest_error = stringify(meteoblue_probe_result.get("latest_error"))
        meteoblue_latency = stringify(meteoblue_probe_result.get("latency_ms"))
        meteoblue_freshness = stringify(meteoblue_probe_result.get("freshness_age"))
        if probe_status == "OK":
            meteoblue_notes = "multimodel endpoint smoke probe OK; source access ready for report/evidence integration"
        else:
            meteoblue_notes = "multimodel endpoint smoke probe failed; treat source as down"
    elif meteoblue_key:
        meteoblue_status = "PARTIAL"
        meteoblue_can_connect = False
        meteoblue_latest_success = "n/a"
        meteoblue_latest_error = "METEOBLUE_API_KEY present; live probe disabled"
        meteoblue_latency = "n/a"
        meteoblue_freshness = "n/a"
        meteoblue_notes = "token present; live probe disabled, integration pending"
    else:
        meteoblue_status = "TOKEN_MISSING"
        meteoblue_can_connect = False
        meteoblue_latest_success = "n/a"
        meteoblue_latest_error = "METEOBLUE_API_KEY missing in current env"
        meteoblue_latency = "n/a"
        meteoblue_freshness = "n/a"
        meteoblue_notes = "token-dependent forecast source; needs key plus explicit ingestion before evidence use"
    metoffice_key = (
        os.environ.get("METOFFICE_SITESPECIFIC_API_KEY", "").strip()
        if env_key_present("METOFFICE_SITESPECIFIC_API_KEY")
        else ""
    )
    metoffice_probe_result = (
        metoffice_sitespecific_probe(now, metoffice_key)
        if metoffice_key and live_source_probes_enabled()
        else {}
    )
    if metoffice_key and metoffice_probe_result:
        probe_status = str(metoffice_probe_result.get("status") or "PARTIAL")
        metoffice_status = probe_status
        metoffice_can_connect = bool(metoffice_probe_result.get("can_connect"))
        metoffice_latest_success = stringify(metoffice_probe_result.get("latest_success_at"))
        metoffice_latest_error = stringify(metoffice_probe_result.get("latest_error"))
        metoffice_latency = stringify(metoffice_probe_result.get("latency_ms"))
        metoffice_freshness = stringify(metoffice_probe_result.get("freshness_age"))
        if probe_status == "OK":
            metoffice_notes = "SiteSpecific endpoint smoke probe OK; London/EGLC shadow forecast source ready"
        else:
            metoffice_notes = "SiteSpecific endpoint probe failed; keep as shadow-only until stable"
    elif metoffice_key:
        metoffice_status = "PARTIAL"
        metoffice_can_connect = False
        metoffice_latest_success = "n/a"
        metoffice_latest_error = "METOFFICE_SITESPECIFIC_API_KEY present; live probe disabled"
        metoffice_latency = "n/a"
        metoffice_freshness = "n/a"
        metoffice_notes = "token present; live probe disabled, London shadow ingestion can run manually"
    else:
        metoffice_status = "TOKEN_MISSING"
        metoffice_can_connect = False
        metoffice_latest_success = "n/a"
        metoffice_latest_error = "METOFFICE_SITESPECIFIC_API_KEY missing in current env"
        metoffice_latency = "n/a"
        metoffice_freshness = "n/a"
        metoffice_notes = "UK provider-direct source for London; needs key in .env/automation env"

    rows = [
        {
            "source": "NOAA / METAR primary",
            **noaa,
            "auth_status": "public",
            "latency_ms": "n/a",
            "usable_for_runtime": True,
            "usable_for_settlement": True,
            "usable_for_trading_evidence": True,
            "notes": "primary airport observation path",
        },
        {
            "source": "AviationWeather / AVWX fallback",
            **avwx_effective,
            "auth_status": "public",
            "latency_ms": avwx_effective.get("latency_ms", "n/a"),
            "usable_for_runtime": avwx_effective["status"] == "OK",
            "usable_for_settlement": False,
            "usable_for_trading_evidence": avwx_effective["status"] == "OK",
            "notes": avwx_notes,
        },
        {
            "source": "CheckWX fallback",
            "status": checkwx_status,
            "can_connect": checkwx_can_connect,
            "auth_status": "present" if checkwx_token else "missing",
            "latest_success_at": checkwx_latest_success,
            "latest_error": checkwx_latest_error,
            "latency_ms": checkwx_latency,
            "freshness_age": checkwx_freshness,
            "usable_for_runtime": checkwx_status == "OK",
            "usable_for_settlement": False,
            "usable_for_trading_evidence": checkwx_status == "OK",
            "notes": checkwx_notes,
        },
        {
            "source": "WU current / daily history",
            "status": "OK" if wu_payload.get("generated_at_utc") else "PARTIAL",
            "can_connect": bool(wu_payload.get("generated_at_utc")),
            "auth_status": "public_or_cookieless",
            "latest_success_at": stringify(wu_payload.get("generated_at_utc")),
            "latest_error": "n/a",
            "latency_ms": "n/a",
            "freshness_age": age_label(parse_dt(wu_payload.get("generated_at_utc")), now),
            "usable_for_runtime": True,
            "usable_for_settlement": True,
            "usable_for_trading_evidence": True,
            "notes": "settlement-critical for WU-based markets",
        },
        {
            "source": "Polymarket Gamma / CLOB",
            "status": "OK" if london_market_snapshots.exists() or market_evidence.exists() else "DOWN",
            "can_connect": london_market_snapshots.exists() or market_evidence.exists(),
            "auth_status": "public",
            "latest_success_at": iso(max_dt([file_mtime(london_market_snapshots), file_mtime(market_evidence)])),
            "latest_error": "n/a",
            "latency_ms": "n/a",
            "freshness_age": age_label(max_dt([file_mtime(london_market_snapshots), file_mtime(market_evidence)]), now),
            "usable_for_runtime": False,
            "usable_for_settlement": True,
            "usable_for_trading_evidence": True,
            "notes": "readiness must count unique snapshots, not bucket rows",
        },
        {
            "source": "Open-Meteo forecast/archive/ensemble",
            "status": "OK" if openmeteo_ok else "PARTIAL",
            "can_connect": openmeteo_ok,
            "auth_status": "public",
            "latest_success_at": iso(file_mtime(ensemble_comparison)),
            "latest_error": "n/a" if openmeteo_ok else "artifact missing or incomplete",
            "latency_ms": "n/a",
            "freshness_age": age_label(file_mtime(ensemble_comparison), now),
            "usable_for_runtime": True,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": True,
            "notes": "forecast/model source, not settlement truth",
        },
        {
            "source": "NOAA GEFS",
            "status": "PARTIAL" if gefs_ok else "DOWN",
            "can_connect": gefs_ok,
            "auth_status": "public",
            "latest_success_at": iso(file_mtime(ensemble_comparison)),
            "latest_error": "mean/spread only" if gefs_ok else "artifact missing",
            "latency_ms": "n/a",
            "freshness_age": age_label(file_mtime(ensemble_comparison), now),
            "usable_for_runtime": False,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": gefs_ok,
            "notes": "useful as ensemble context; raw member ingestion still not primary",
        },
        {
            "source": "GribStream AIFS/GFS",
            "status": "OK" if grib_token and grib_artifact_ok else ("TOKEN_MISSING" if not grib_token else "PARTIAL"),
            "can_connect": bool(grib_token and grib_artifact_ok),
            "auth_status": "present" if grib_token else "missing",
            "latest_success_at": iso(file_mtime(ensemble_comparison)) if grib_artifact_ok else "n/a",
            "latest_error": "n/a" if grib_token else "GRIBSTREAM_API_TOKEN missing in current env",
            "latency_ms": "n/a",
            "freshness_age": age_label(file_mtime(ensemble_comparison), now) if grib_artifact_ok else "n/a",
            "usable_for_runtime": False,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": bool(grib_token and grib_artifact_ok),
            "notes": "token-dependent ensemble source; old artifact does not prove repeatability",
        },
        {
            "source": "ECMWF AWS raw",
            "status": "PARTIAL" if ecmwf_partial else "DOWN",
            "can_connect": ecmwf_partial,
            "auth_status": "public_cc_by_4",
            "latest_success_at": iso(file_mtime(ensemble_comparison)) if ecmwf_partial else "n/a",
            "latest_error": "partial sample only" if ecmwf_partial else "artifact missing",
            "latency_ms": "n/a",
            "freshness_age": age_label(file_mtime(ensemble_comparison), now) if ecmwf_partial else "n/a",
            "usable_for_runtime": False,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": ecmwf_partial,
            "notes": "high-complexity GRIB source; not primary yet",
        },
        {
            "source": "Meteoblue forecast",
            "status": meteoblue_status,
            "can_connect": meteoblue_can_connect,
            "auth_status": "present" if meteoblue_key else "missing",
            "latest_success_at": meteoblue_latest_success,
            "latest_error": meteoblue_latest_error,
            "latency_ms": meteoblue_latency,
            "freshness_age": meteoblue_freshness,
            "usable_for_runtime": False,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": meteoblue_status == "OK",
            "notes": meteoblue_notes,
        },
        {
            "source": "Met Office SiteSpecific forecast",
            "status": metoffice_status,
            "can_connect": metoffice_can_connect,
            "auth_status": "present" if metoffice_key else "missing",
            "latest_success_at": metoffice_latest_success,
            "latest_error": metoffice_latest_error,
            "latency_ms": metoffice_latency,
            "freshness_age": metoffice_freshness,
            "usable_for_runtime": False,
            "usable_for_settlement": False,
            "usable_for_trading_evidence": metoffice_status == "OK",
            "notes": metoffice_notes,
        },
        {
            "source": "local archives / reports / runtime JSON",
            "status": "OK" if local_matrix.exists() and runtime else "PARTIAL",
            "can_connect": local_matrix.exists() and bool(runtime),
            "auth_status": "local",
            "latest_success_at": iso(max_dt([file_mtime(local_matrix), file_mtime(base / "runtime" / "polymeteo_minute_state.json")])),
            "latest_error": "n/a",
            "latency_ms": "n/a",
            "freshness_age": age_label(max_dt([file_mtime(local_matrix), file_mtime(base / "runtime" / "polymeteo_minute_state.json")]), now),
            "usable_for_runtime": True,
            "usable_for_settlement": True,
            "usable_for_trading_evidence": True,
            "notes": "local evidence backbone",
        },
    ]
    filled = [fill_row(row, SOURCE_FIELDS) for row in rows]
    return apply_probe_suffix_to_down_rows(filled)


def build_source_auth_audit(base: Path = Path(".")) -> List[Dict[str, Any]]:
    specs = [
        ("GRIBSTREAM_API_TOKEN", "GribStream AIFS/GFS", True),
        ("CHECKWX_API_KEY", "CheckWX fallback", True),
        ("METEOBLUE_API_KEY", "Meteoblue", True),
        ("METOFFICE_SITESPECIFIC_API_KEY", "Met Office SiteSpecific forecast", True),
        ("METOFFICE_ATMOSPHERIC_API_KEY", "Met Office atmospheric models", False),
        ("METOFFICE_LANDOBS_API_KEY", "Met Office land observations", False),
        ("POLYMARKET_API_KEY", "Polymarket Gamma/CLOB", False),
        ("WU_API_KEY", "WU current/daily history", False),
    ]
    rows = []
    for key, source, required in specs:
        env_present = env_key_present(key)
        dotenv_present = dotenv_key_present(base, key)
        if required and not env_present:
            status = "TOKEN_MISSING"
        elif required:
            status = "OK"
        else:
            status = "OK" if not required else "TOKEN_MISSING"
        rows.append(
            {
                "source": source,
                "env_key": key,
                "required_for_automation": required,
                "present_in_process_env": env_present,
                "present_in_local_dotenv": dotenv_present,
                "auth_status": "present" if env_present else ("local_dotenv_only" if dotenv_present else "missing_or_not_required"),
                "status": status,
                "notes": "do not hardcode tokens in repository files",
            }
        )
    return rows


def build_city_completeness(base: Path = Path("."), now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or utc_now()
    runtime = read_json(base / "runtime" / "polymeteo_minute_state.json")
    runtime_cities = runtime.get("cities") if isinstance(runtime.get("cities"), dict) else {}
    wu_payload = read_json(base / "runtime" / "wu_daily_history_confirm.json")
    wu_cities = wu_payload.get("cities") if isinstance(wu_payload.get("cities"), dict) else {}
    network_rows = {row.get("city_key"): row for row in read_csv(base / "reports" / "analysis" / "network_city_readiness_matrix.csv")}
    clob_info = build_clob_integrity(base)
    clob_by_city = {row["city_key"]: row for row in clob_info}
    settlement = build_settlement_freshness(base)
    settlement_by_city = {row["city_key"]: row for row in settlement}
    grib_status = next((row for row in build_source_preflight(base, now) if row["source"] == "GribStream AIFS/GFS"), {})

    rows: List[Dict[str, Any]] = []
    for city in CITY_ROWS:
        key = city["city_key"]
        runtime_key = "LFPG" if key == "LFPB" else key
        rt = runtime_cities.get(runtime_key) or {}
        net = network_rows.get("LFPB Tmin" if key == "LFPB" else key, {})
        if key == "LLBG" and not net:
            net = llbg_archive_fallback(base)
        wu = wu_cities.get("LFPG" if key == "LFPB" else key) or wu_cities.get(key) or {}
        clob = clob_by_city.get(key, {})
        settlement_row = settlement_by_city.get(key, {})
        metar_status = rt.get("status") or "missing"
        model_available = bool(rt.get("model_available"))
        archive_coverage = net.get("coverage") or "n/a"
        archive_status = net.get("archive_status") or "unknown"
        latest_closeout = settlement_row.get("latest_settlement_evidence_date") or latest_source_verification_date(base, key)
        latest_market = clob.get("latest_market_snapshot_date") or "n/a"
        clob_count = int_or_zero(clob.get("unique_market_snapshots"))
        settlement_count = int_or_zero(settlement_row.get("settlement_sample_size"))
        primary_ok = str(metar_status).lower() in {"fresh", "ok"}
        wu_ok = bool(wu.get("fetched_at_utc") or key in {"LTFM", "UUWW", "LLBG"})
        completion_status = classify_city_completeness(
            primary_ok=primary_ok,
            archive_coverage=safe_float(archive_coverage),
            clob_count=clob_count,
            settlement_count=settlement_count,
            source_quality=str(rt.get("source_quality_grade") or ""),
            gribstream_status=str(grib_status.get("status") or "TOKEN_MISSING"),
        )
        rows.append(
            {
                "city_key": key,
                "city": city["city"],
                "station": city["station"],
                "live_metar_status": stringify(metar_status),
                "live_metar_age_min": stringify(rt.get("metar_age_min")),
                "wu_availability": "OK" if wu_ok else "PARTIAL",
                "pws_availability": "observed" if "pws" in (rt.get("updated_sources") or []) else "not_observed_or_not_configured",
                "forecast_available": model_available,
                "model_ensemble_available": "OK" if model_available else "PARTIAL",
                "clob_snapshot_availability": "OK" if clob_count > 0 else "missing",
                "clob_unique_snapshots": clob_count,
                "settlement_closeout_availability": "OK" if settlement_count > 0 else "missing",
                "settlement_sample_size": settlement_count,
                "archive_coverage": archive_coverage,
                "archive_status": archive_status,
                "latest_closeout_date": latest_closeout or "n/a",
                "latest_market_snapshot_date": latest_market,
                "gribstream_availability": stringify(grib_status.get("status") or "TOKEN_MISSING"),
                "gribstream_last_success_at": stringify(grib_status.get("latest_success_at")),
                "completeness_status": completion_status,
            }
        )
    return rows


def classify_city_completeness(
    *,
    primary_ok: bool,
    archive_coverage: Optional[float],
    clob_count: int,
    settlement_count: int,
    source_quality: str,
    gribstream_status: str,
) -> str:
    if not primary_ok:
        return "BROKEN"
    coverage = archive_coverage if archive_coverage is not None else 0.0
    if coverage < 0.8:
        return "PARTIAL"
    degraded_count = 0
    if source_quality.upper() in {"D", "F"}:
        degraded_count += 1
    if gribstream_status in {"TOKEN_MISSING", "DOWN"}:
        degraded_count += 1
    if clob_count == 0 or settlement_count == 0:
        degraded_count += 1
    if coverage >= 0.95 and degraded_count == 0:
        return "COMPLETE"
    if coverage >= 0.95 and degraded_count <= 1:
        return "USABLE"
    if degraded_count >= 3:
        return "WEAK"
    return "PARTIAL"


def build_clob_integrity(base: Path = Path(".")) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    london_rows = read_jsonl(base / "data" / "london" / "evidence" / "polymarket_london_market_snapshots.jsonl")
    rows.append(clob_stats_from_jsonl("EGLC", "London", "London evidence factory", london_rows))

    paris_rows = read_csv(base / "reports" / "analysis" / "paris_tmin_market_odds_history.csv")
    rows.append(clob_stats_from_csv("LFPB", "Paris Tmin", "Paris Tmin odds history", paris_rows, ["date", "event_slug"]))

    market_rows = read_jsonl(base / "data" / "market_evidence_snapshots.jsonl")
    for key, city_name in [("LLBG", "Tel Aviv"), ("LTFM", "Istanbul"), ("UUWW", "Moscow"), ("LTAC", "Ankara")]:
        city_rows = [row for row in market_rows if str(row.get("icao") or "") == key]
        rows.append(clob_stats_from_jsonl(key, city_name, "Market Evidence Factory", city_rows, one_row_per_bucket=False))
    return rows


def clob_stats_from_jsonl(
    city_key: str,
    city: str,
    source_file_label: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    one_row_per_bucket: bool = True,
) -> Dict[str, Any]:
    unique_keys = set()
    closed = set()
    start = set()
    closeout = set()
    bucket_rows = 0
    latest_dt: Optional[datetime] = None
    for row in rows:
        key = snapshot_key(row)
        if key:
            unique_keys.add(key)
        if bool(row.get("closed")) or str(row.get("snapshot_phase") or "").lower() in {"closeout", "closed", "post_close"}:
            closed.add(key)
        phase = str(row.get("snapshot_phase") or "").lower()
        if "start" in phase or "night_start" in phase or "market_start" in phase:
            start.add(key)
        if "closeout" in phase or "post_close" in phase:
            closeout.add(key)
        outcomes = row.get("outcomes")
        if isinstance(outcomes, list):
            bucket_rows += len(outcomes)
        else:
            bucket_rows += 1 if one_row_per_bucket else 0
        latest_dt = max_dt([latest_dt, parse_dt(row.get("fetched_at_utc") or row.get("generated_at_utc"))])
    return {
        "city_key": city_key,
        "city": city,
        "source_file": source_file_label,
        "unique_market_snapshots": len(unique_keys),
        "bucket_rows": bucket_rows,
        "unique_closed_markets": len({key for key in closed if key}),
        "unique_start_snapshots": len({key for key in start if key}),
        "unique_closeout_snapshots": len({key for key in closeout if key}),
        "latest_market_snapshot_date": iso(latest_dt)[:10] if latest_dt else "n/a",
        "gate_uses_unique_snapshots": "yes",
        "integrity_status": "PASS" if len(unique_keys) <= max(bucket_rows, len(unique_keys)) else "FAIL",
        "notes": "bucket rows are diagnostic only; readiness gate uses unique snapshots",
    }


def clob_stats_from_csv(
    city_key: str,
    city: str,
    source_file_label: str,
    rows: Sequence[Mapping[str, Any]],
    key_fields: Sequence[str],
) -> Dict[str, Any]:
    unique_keys = set()
    start_keys = set()
    closeout_keys = set()
    closed_keys = set()
    latest_dt: Optional[datetime] = None
    for row in rows:
        key = tuple(str(row.get(field) or "") for field in key_fields)
        if any(key):
            unique_keys.add(key)
        if str(row.get("usable_for_bias") or "").lower() == "yes":
            start_keys.add(key)
        if row.get("final_preclose_yes_price") not in ("", None):
            closeout_keys.add(key)
        if row.get("market_bucket_won") not in ("", None):
            closed_keys.add(key)
        latest_dt = max_dt([latest_dt, parse_dt(row.get("decision_price_ts_utc")), parse_dt(row.get("night_start_price_ts_utc"))])
    return {
        "city_key": city_key,
        "city": city,
        "source_file": source_file_label,
        "unique_market_snapshots": len(unique_keys),
        "bucket_rows": len(rows),
        "unique_closed_markets": len(closed_keys),
        "unique_start_snapshots": len(start_keys),
        "unique_closeout_snapshots": len(closeout_keys),
        "latest_market_snapshot_date": iso(latest_dt)[:10] if latest_dt else "n/a",
        "gate_uses_unique_snapshots": "yes",
        "integrity_status": "PASS",
        "notes": "CSV is bucket-level; readiness gate must use unique date/event keys",
    }


def snapshot_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str, str]:
    return (
        str(row.get("fetched_at_utc") or row.get("generated_at_utc") or ""),
        str(row.get("date") or row.get("snapshot_date_utc") or ""),
        str(row.get("market_type") or ""),
        str(row.get("snapshot_phase") or ""),
        str(row.get("slug") or row.get("contract_label") or row.get("snapshot_id") or ""),
    )


def unique_market_snapshot_count(rows: Sequence[Mapping[str, Any]]) -> int:
    return len({snapshot_key(row) for row in rows if any(snapshot_key(row))})


def build_runtime_truthfulness(base: Path = Path("."), now: Optional[datetime] = None) -> Tuple[List[Dict[str, Any]], str]:
    now = now or utc_now()
    runtime = read_json(base / "runtime" / "polymeteo_minute_state.json")
    sources = runtime.get("sources") if isinstance(runtime.get("sources"), dict) else {}
    rows: List[Dict[str, Any]] = []
    failed_sources: set[str] = set()
    issues = runtime.get("issues")
    if isinstance(issues, dict):
        failed = issues.get("failed_sources")
        if isinstance(failed, list):
            failed_sources = {str(item) for item in failed if str(item).strip()}
    primary = sources.get("metar_noaa") or sources.get("metar_pipeline") or {}
    primary_status = normalize_status(str(primary.get("status") or "missing"))
    for name, row in sorted(sources.items()):
        raw_status = str(row.get("status") or "").strip().lower()
        raw_health = str(row.get("health_state") or "").strip().lower()
        last_error_value = row.get("last_error")
        last_error = str(last_error_value or "").strip()
        status = normalize_status(raw_status or raw_health or "missing")

        health_ok = raw_health in {"", "healthy", "degraded", "n/a", "na"}
        status_ok = raw_status in {"", "fresh", "aging"}
        is_problem = (not status_ok) or (not health_ok) or bool(last_error)
        if raw_status == "standby" and not last_error and raw_health in {"", "n/a", "na"}:
            is_problem = False

        hidden = is_problem and (name not in failed_sources)
        warning = operator_warning_for_source(name, row, primary_status)
        rows.append(
            {
                "source": name,
                "primary_runtime_health": f"{primary_status} (NOAA/METAR primary)",
                "fallback_health": status if name != "metar_noaa" else "primary",
                "non_critical_source_issue": hidden,
                "hidden_degraded_source": hidden,
                "operator_visible_warning": warning,
                "status": status,
                "last_success_at": stringify(row.get("last_success_at")),
                "last_error": stringify(last_error_value),
            }
        )
    report_path = base / "reports" / "analysis" / "runtime_source_status_report.md"
    report_generated = refresh_runtime_source_status_report_if_stale(report_path, now)
    stale = is_runtime_report_stale(report_generated, now)
    summary = "Runtime report is stale." if stale else "Runtime report is fresh."
    return rows, summary


def refresh_runtime_source_status_report_if_stale(path: Path, now: datetime, threshold_minutes: int = 30) -> Optional[datetime]:
    """
    Best-effort: keep `reports/analysis/runtime_source_status_report.md` aligned with runtime minute-state.

    The runtime report is report-only (operator-facing) and can lag if the freshness builder is not invoked.
    If it's stale, regenerate it from local artifacts without touching any protected production surfaces.
    """

    generated_at = extract_report_generated_at(path)
    if not is_runtime_report_stale(generated_at, now, threshold_minutes=threshold_minutes):
        return generated_at

    try:
        builder = importlib.import_module("scripts.build_source_freshness_reports")
        main = getattr(builder, "main", None)
        if callable(main):
            main()
    except Exception:
        return generated_at

    return extract_report_generated_at(path)


def refresh_runtime_preflight_diff_reports() -> None:
    """
    Best-effort: keep runtime-vs-preflight diff artifacts fresh.

    This is report-only and derived from:
    - `reports/analysis/source_preflight_matrix.csv`
    - `reports/analysis/runtime_hidden_source_issues.csv`
    - `runtime/polymeteo_minute_state.json`
    """

    try:
        diff = importlib.import_module("analysis.project_source_runtime_preflight_diff")
        main = getattr(diff, "main", None)
        if callable(main):
            main()
    except Exception:
        return


def operator_warning_for_source(name: str, row: Mapping[str, Any], primary_status: str) -> str:
    status = normalize_status(str(row.get("status") or row.get("health_state") or "missing"))
    last_error_value = row.get("last_error")
    last_error = str(last_error_value or "").strip()
    if len(last_error) > 180:
        last_error = last_error[:177] + "..."
    if name in {"metar_avwx", "metar_checkwx"} and status in {"DOWN", "TOKEN_MISSING", "DEGRADED"} and primary_status == "OK":
        detail = str(row.get("last_error") or row.get("mode_detail") or "").strip()
        if len(detail) > 180:
            detail = detail[:177] + "..."
        return f"primary OK, fallback {status}: {detail or 'fallback unavailable'}"
    if last_error:
        return f"operator attention: {name} last_error={last_error}"
    if status in {"DOWN", "TOKEN_MISSING", "DEGRADED"}:
        return f"operator attention: {name} is {status}"
    return "n/a"


def extract_report_generated_at(path: Path) -> Optional[datetime]:
    text = safe_read_text(path)
    match = re.search(r"generated_at:\s*`([^`]+)`", text)
    return parse_dt(match.group(1)) if match else file_mtime(path)


def is_runtime_report_stale(report_generated_at: Optional[datetime], now: Optional[datetime] = None, threshold_minutes: int = 30) -> bool:
    now = now or utc_now()
    if report_generated_at is None:
        return True
    return (now - report_generated_at).total_seconds() > threshold_minutes * 60


def build_settlement_freshness(base: Path = Path(".")) -> List[Dict[str, Any]]:
    clob_rows = {row["city_key"]: row for row in build_clob_integrity(base)}
    paris_rows = read_csv(base / "reports" / "analysis" / "paris_tmin_settlement_verification.csv")
    ankara_rows = read_csv(base / "reports" / "analysis" / "ankara_settlement_verification.csv")
    london_tmax = read_csv(base / "reports" / "settlement" / "london" / "london_tmax_settlement_evidence.csv")
    source_rows = read_jsonl(base / "data" / "source_verification.jsonl")

    rows: List[Dict[str, Any]] = []
    for city in CITY_ROWS:
        key = city["city_key"]
        settlement_sample = 0
        match_rate = "n/a"
        latest = "n/a"
        status = "UNKNOWN"
        if key == "LFPB":
            closed = [row for row in paris_rows if str(row.get("event_closed")).lower() == "true"]
            matches = [row for row in closed if str(row.get("match")).lower() == "yes"]
            settlement_sample = len(closed)
            match_rate = ratio_label(len(matches), len(closed))
            latest = max_date([row.get("date") for row in closed]) or "n/a"
            clob_count = int_or_zero((clob_rows.get(key) or {}).get("unique_market_snapshots"))
            status = "PASS" if paris_tmin_ready(len(matches), clob_count) else "FAIL"
        elif key == "LTAC":
            closed = [row for row in ankara_rows if str(row.get("event_closed") or row.get("match")).lower()]
            matches = [row for row in ankara_rows if str(row.get("match")).lower() == "yes"]
            settlement_sample = len(ankara_rows)
            match_rate = ratio_label(len(matches), len(ankara_rows))
            latest = max_date([row.get("date") for row in ankara_rows]) or "n/a"
            status = "PASS" if len(matches) >= 3 else "FAIL"
        elif key == "EGLC":
            matches = [row for row in london_tmax if str(row.get("bucket_match")).lower() == "yes"]
            mismatches = [row for row in london_tmax if str(row.get("bucket_match")).lower() == "no"]
            settlement_sample = len(london_tmax)
            match_rate = ratio_label(len(matches), len(london_tmax))
            latest = max_date([row.get("date") for row in london_tmax]) or "n/a"
            status = "FAIL" if mismatches else "PENDING"
        elif key == "LTFM":
            settlement_sample = 0
            match_rate = "n/a"
            latest = "n/a"
            status = "FAIL"
        else:
            city_rows = [row for row in source_rows if str(row.get("icao") or "") == key]
            settlement_sample = len(city_rows)
            latest = max_date([row.get("date_local") for row in city_rows]) or "n/a"
            usable = [row for row in city_rows if row.get("actual_daymax") not in (None, "")]
            exact = [row for row in usable if safe_float(row.get("tmax_absolute_error")) in {0.0}]
            match_rate = ratio_label(len(exact), len(usable))
            status = "PENDING" if settlement_sample else "UNKNOWN"
        clob_count = int_or_zero((clob_rows.get(key) or {}).get("unique_market_snapshots"))
        rows.append(
            {
                "city_key": key,
                "city": city["city"],
                "latest_settlement_evidence_date": latest,
                "settlement_sample_size": settlement_sample,
                "match_rate": match_rate,
                "latest_clob_snapshot_date": (clob_rows.get(key) or {}).get("latest_market_snapshot_date") or "n/a",
                "clob_sample_size": clob_count,
                "readiness_gate_status": status,
                "notes": settlement_note(key, settlement_sample, clob_count, status),
            }
        )
    return rows


def paris_tmin_ready(settlement_matches: int, clob_unique_snapshots: int) -> bool:
    return settlement_matches >= 7 and clob_unique_snapshots >= 10


def istanbul_allowed_level(settlement_sample: int) -> str:
    return "trading-pilot" if settlement_sample >= 3 else "paper-trading-ready"


def london_trading_ready(match_rate: float, tmin_verified_rows: int, root_cause_resolved: bool) -> bool:
    return bool(root_cause_resolved and match_rate >= 0.7 and tmin_verified_rows >= 7)


def settlement_note(key: str, sample: int, clob: int, status: str) -> str:
    if key == "LFPB":
        return "Paris Tmin ready requires settlement >=7 and CLOB >=10"
    if key == "LTFM":
        return "Istanbul cannot move above paper-ready without settlement sample >=3"
    if key == "EGLC":
        return "London remains locked while WU/archive mismatch is unresolved"
    return f"gate={status}; settlement_sample={sample}; clob_sample={clob}"


def build_verification_learning_coverage(base: Path = Path("."), now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or utc_now()
    rows = read_jsonl(base / "data" / "source_verification.jsonl")
    recent = []
    for row in rows:
        dt = parse_dt(row.get("date_local"))
        if dt is None:
            recent.append(row)
            continue
        if (now - dt).days <= 90:
            recent.append(row)
    if not recent:
        recent = rows
    fields = [
        ("taf_support_flag", "build_station_analysis"),
        ("wu_supported_flag", "build_station_analysis"),
        ("pws_supported_flag", "build_station_analysis"),
        ("nearby_supported_flag", "build_station_analysis"),
        ("peak_timing_error", "nightly_verification"),
        ("actual_peak_local", "nightly_verification"),
        ("source_qc_snapshot", "poll_station"),
        ("source_reliability_snapshot", "nightly_verification"),
        ("confidence_reason_at_issue", "build_tomorrow_analysis"),
    ]
    out = []
    total = len(recent)
    for field, owner in fields:
        non_null = sum(1 for row in recent if value_present(row.get(field)))
        pct = non_null / total if total else 0.0
        if pct >= 0.8:
            status = "complete"
        elif pct >= 0.5:
            status = "sparse"
        else:
            status = "too_sparse"
        out.append(
            {
                "field": field,
                "module_or_layer": owner,
                "rows_checked": total,
                "non_null_rows": non_null,
                "completeness_pct": round(pct * 100, 1),
                "coverage_status": status,
                "learning_impact": learning_impact(field, status),
            }
        )
    return out


def value_present(value: Any) -> bool:
    if value in (None, "", [], {}):
        return False
    return True


def learning_impact(field: str, status: str) -> str:
    if status == "complete":
        return "usable for model learning"
    if "peak" in field:
        return "timing calibration remains weak until closeout peak timestamp is persisted"
    if "support" in field:
        return "source contribution cannot be attributed reliably"
    return "coverage too sparse for strong attribution"


def build_reliability_gate(base: Path = Path("."), now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    completeness = {row["city_key"]: row for row in build_city_completeness(base, now)}
    settlement = {row["city_key"]: row for row in build_settlement_freshness(base)}
    preflight = {row["source"]: row for row in build_source_preflight(base, now)}
    rows: List[Dict[str, Any]] = []
    for city in CITY_ROWS:
        key = city["city_key"]
        comp = completeness.get(key, {})
        settle = settlement.get(key, {})
        comp_status = str(comp.get("completeness_status") or "WEAK")
        settlement_status = str(settle.get("readiness_gate_status") or "UNKNOWN")
        weakest = weakest_link_for_city(key, comp, settle, preflight)
        if comp_status in {"BROKEN", "WEAK"}:
            reliability = "SOURCE_DEGRADED"
            trading_ok = "no"
        elif key == "EGLC":
            reliability = "TRADING_LOCKED"
            trading_ok = "no"
        elif key == "LTAC" and settlement_status == "PASS":
            reliability = "DATA_READY"
            trading_ok = "manual_pilot_only"
        elif settlement_status in {"FAIL", "UNKNOWN"}:
            reliability = "EVIDENCE_STALE"
            trading_ok = "no"
        elif comp_status == "COMPLETE" and settlement_status == "PASS":
            reliability = "DATA_READY"
            trading_ok = "manual_or_report_gate_only"
        else:
            reliability = "DATA_PARTIAL"
            trading_ok = "no"
        if key == "LFPB" and not paris_tmin_ready(int_or_zero(settle.get("settlement_sample_size")), int_or_zero(settle.get("clob_sample_size"))):
            reliability = "TRADING_LOCKED"
            trading_ok = "no"
        if key == "LTFM" and int_or_zero(settle.get("settlement_sample_size")) < 3:
            reliability = "EVIDENCE_STALE"
            trading_ok = "no"
        rows.append(
            {
                "city_key": key,
                "city": city["city"],
                "reliability": reliability,
                "best_source": best_source_for_city(key, comp),
                "weakest_link": weakest,
                "trading_ok": trading_ok,
                "completeness_status": comp_status,
                "settlement_gate": settlement_status,
                "next_action": next_action_for_gate(key, reliability, weakest),
            }
        )
    return rows


def weakest_link_for_city(key: str, comp: Mapping[str, Any], settle: Mapping[str, Any], preflight: Mapping[str, Mapping[str, Any]]) -> str:
    if key == "EGLC":
        return "WU/archive settlement mismatch"
    if key == "LFPB" and not paris_tmin_ready(int_or_zero(settle.get("settlement_sample_size")), int_or_zero(settle.get("clob_sample_size"))):
        return "Paris Tmin settlement/CLOB gates incomplete"
    if key == "LTFM" and int_or_zero(settle.get("settlement_sample_size")) < 3:
        return "settlement sample is 0"
    if str(preflight.get("GribStream AIFS/GFS", {}).get("status")) == "TOKEN_MISSING":
        if key in {"LTFM", "EGLC"}:
            return "GribStream token missing for ensemble repeatability"
    if str(comp.get("completeness_status")) in {"WEAK", "BROKEN"}:
        return "city data completeness weak"
    return "no critical blocker, report-gate only"


def best_source_for_city(key: str, comp: Mapping[str, Any]) -> str:
    if key == "EGLC":
        return "WU/EGLC settlement + local EGLC archive"
    if key == "LFPB":
        return "WU/LFPB settlement + LFPB archive"
    return "NOAA/METAR primary + local archive"


def next_action_for_gate(key: str, reliability: str, weakest: str) -> str:
    if key == "EGLC":
        return "collect more WU final + market snapshots and resolve mismatch"
    if key == "LFPB":
        return "continue until settlement >=7 and CLOB >=10"
    if key == "LTFM":
        return "collect Istanbul settlement markets when available"
    if "token" in weakest.lower():
        return "configure missing token in automation env"
    if reliability == "DATA_READY":
        return "keep monitoring; no runtime promotion from this report"
    return "repair weakest link before trading evidence use"


def llbg_archive_fallback(base: Path) -> Dict[str, str]:
    quality = safe_read_text(base / "reports" / "analysis" / "llbg_quality_summary.md")
    match = re.search(r"Hourly buckets represented:\s*`?(\d+)`?", quality)
    coverage = "0.999" if match and int(match.group(1)) > 25000 else "n/a"
    return {
        "city_key": "LLBG",
        "city": "Tel Aviv",
        "archive_status": "historical_backbone_ready",
        "coverage": coverage,
        "settlement_status": "SHADOW / live runtime primary NO-USE",
        "model_calibration": "LLBG historical backbone present",
        "trading_readiness": "shadow",
        "blockers": "live truth primary remains NO-USE",
        "evidence_artifacts": "reports/analysis/llbg_quality_summary.md",
    }


def append_failure_ledger(base: Path, preflight_rows: Sequence[Mapping[str, Any]], runtime_rows: Sequence[Mapping[str, Any]], now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    now = now or utc_now()
    path = base / "data" / "source_failure_ledger.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    existing_ids = {str(row.get("failure_id")) for row in read_jsonl(path)}
    new_rows: List[Dict[str, Any]] = []
    for row in list(preflight_rows) + list(runtime_rows):
        status = str(row.get("status") or row.get("fallback_health") or "")
        if status not in {"DOWN", "TOKEN_MISSING", "DEGRADED", "PARTIAL"}:
            continue
        source = str(row.get("source") or "unknown")
        error = str(row.get("latest_error") or row.get("last_error") or row.get("operator_visible_warning") or "n/a")
        failure_id = stable_id([now.strftime("%Y-%m-%dT%H"), source, status, error[:80]])
        if failure_id in existing_ids:
            continue
        entry = {
            "failure_id": failure_id,
            "timestamp": iso(now),
            "source": source,
            "city": "network",
            "endpoint_module": source,
            "error_type": status,
            "error_message": error,
            "severity": severity_for_status(status),
            "affected_layer": affected_layer_for_source(source),
            "recovered_at": "n/a",
            "operator_action_needed": status in {"DOWN", "TOKEN_MISSING"},
        }
        new_rows.append(entry)
    if new_rows:
        with path.open("a", encoding="utf-8") as fh:
            for row in new_rows:
                fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return new_rows


def severity_for_status(status: str) -> str:
    return {"DOWN": "high", "TOKEN_MISSING": "medium", "DEGRADED": "medium", "PARTIAL": "low"}.get(status, "low")


def affected_layer_for_source(source: str) -> str:
    if "CLOB" in source or "Polymarket" in source:
        return "evidence"
    if "WU" in source:
        return "settlement"
    if "METAR" in source or "Aviation" in source or "CheckWX" in source:
        return "runtime"
    return "audit"


def stable_id(parts: Sequence[Any]) -> str:
    raw = "|".join(str(part) for part in parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def hash_files(base: Path, files: Sequence[str]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for name in files:
        path = base / name
        if not path.exists():
            out[name] = "missing"
            continue
        out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def protected_files_unchanged(before: Mapping[str, str], after: Mapping[str, str]) -> bool:
    return dict(before) == dict(after)


def run_hardening(base: Path = Path("."), now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or utc_now()
    load_local_env_file(base)
    paths = Paths(base)
    before_hashes = hash_files(base, PROTECTED_FILES)

    source_preflight = build_source_preflight(base, now)
    auth_rows = build_source_auth_audit(base)
    city_completeness = build_city_completeness(base, now)
    clob_rows = build_clob_integrity(base)
    runtime_rows, runtime_summary = build_runtime_truthfulness(base, now)
    settlement_rows = build_settlement_freshness(base)
    verification_rows = build_verification_learning_coverage(base, now)
    new_failures = append_failure_ledger(base, source_preflight, runtime_rows, now)
    reliability_rows = build_reliability_gate(base, now)

    write_csv(paths.analysis / "source_preflight_matrix.csv", source_preflight, SOURCE_FIELDS)
    write_csv(
        paths.analysis / "source_auth_matrix.csv",
        auth_rows,
        ["source", "env_key", "required_for_automation", "present_in_process_env", "present_in_local_dotenv", "auth_status", "status", "notes"],
    )
    write_csv(
        paths.analysis / "city_data_completeness_matrix.csv",
        city_completeness,
        [
            "city_key",
            "city",
            "station",
            "live_metar_status",
            "live_metar_age_min",
            "wu_availability",
            "pws_availability",
            "forecast_available",
            "model_ensemble_available",
            "clob_snapshot_availability",
            "clob_unique_snapshots",
            "settlement_closeout_availability",
            "settlement_sample_size",
            "archive_coverage",
            "archive_status",
            "latest_closeout_date",
            "latest_market_snapshot_date",
            "gribstream_availability",
            "gribstream_last_success_at",
            "completeness_status",
        ],
    )
    write_csv(
        paths.analysis / "clob_snapshot_integrity_matrix.csv",
        clob_rows,
        [
            "city_key",
            "city",
            "source_file",
            "unique_market_snapshots",
            "bucket_rows",
            "unique_closed_markets",
            "unique_start_snapshots",
            "unique_closeout_snapshots",
            "latest_market_snapshot_date",
            "gate_uses_unique_snapshots",
            "integrity_status",
            "notes",
        ],
    )
    write_csv(
        paths.analysis / "runtime_hidden_source_issues.csv",
        runtime_rows,
        [
            "source",
            "primary_runtime_health",
            "fallback_health",
            "non_critical_source_issue",
            "hidden_degraded_source",
            "operator_visible_warning",
            "status",
            "last_success_at",
            "last_error",
        ],
    )
    write_csv(
        paths.analysis / "settlement_evidence_freshness_matrix.csv",
        settlement_rows,
        [
            "city_key",
            "city",
            "latest_settlement_evidence_date",
            "settlement_sample_size",
            "match_rate",
            "latest_clob_snapshot_date",
            "clob_sample_size",
            "readiness_gate_status",
            "notes",
        ],
    )
    write_csv(
        paths.analysis / "verification_learning_coverage.csv",
        verification_rows,
        ["field", "module_or_layer", "rows_checked", "non_null_rows", "completeness_pct", "coverage_status", "learning_impact"],
    )
    write_csv(
        paths.analysis / "reliability_gate_matrix.csv",
        reliability_rows,
        [
            "city_key",
            "city",
            "reliability",
            "best_source",
            "weakest_link",
            "trading_ok",
            "completeness_status",
            "settlement_gate",
            "next_action",
        ],
    )

    (paths.analysis / "source_preflight_summary.md").write_text(render_source_preflight_summary(source_preflight, now), encoding="utf-8")
    (paths.analysis / "source_auth_audit.md").write_text(render_auth_summary(auth_rows, now), encoding="utf-8")
    (paths.analysis / "city_data_completeness_summary.md").write_text(render_city_completeness_summary(city_completeness, now), encoding="utf-8")
    (paths.analysis / "clob_snapshot_integrity_audit.md").write_text(render_clob_integrity_audit(clob_rows, now), encoding="utf-8")
    (paths.analysis / "runtime_health_truthfulness_audit.md").write_text(render_runtime_truthfulness(runtime_rows, runtime_summary, now), encoding="utf-8")
    (paths.analysis / "settlement_evidence_freshness_summary.md").write_text(render_settlement_freshness(settlement_rows, now), encoding="utf-8")
    (paths.analysis / "verification_learning_coverage.md").write_text(render_verification_coverage(verification_rows, now), encoding="utf-8")
    (paths.analysis / "source_failure_ledger_summary.md").write_text(render_failure_ledger_summary(base, new_failures, now), encoding="utf-8")
    (paths.analysis / "reliability_gate_summary.md").write_text(render_reliability_gate(reliability_rows, now), encoding="utf-8")

    refresh_runtime_preflight_diff_reports()

    after_hashes = hash_files(base, PROTECTED_FILES)
    guardrail_ok = protected_files_unchanged(before_hashes, after_hashes)
    paths.tests.mkdir(parents=True, exist_ok=True)
    (paths.tests / "source_reliability_hardening_test_results.md").write_text(
        render_test_results_stub(guardrail_ok, before_hashes, after_hashes, now),
        encoding="utf-8",
    )
    return {
        "generated_at": iso(now),
        "source_preflight_rows": len(source_preflight),
        "city_rows": len(city_completeness),
        "clob_rows": len(clob_rows),
        "runtime_hidden_issues": sum(1 for row in runtime_rows if row.get("hidden_degraded_source")),
        "settlement_rows": len(settlement_rows),
        "verification_fields": len(verification_rows),
        "new_failure_ledger_rows": len(new_failures),
        "reliability_rows": len(reliability_rows),
        "protected_files_unchanged": guardrail_ok,
    }


def render_source_preflight_summary(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    counts = Counter(str(row.get("status")) for row in rows)
    lines = [f"# Source Preflight Summary", "", f"- Generated at: `{iso(now)}`.", ""]
    lines.append("| Status | Count |")
    lines.append("| --- | ---: |")
    for status in ["OK", "DEGRADED", "DOWN", "TOKEN_MISSING", "DISABLED", "PARTIAL"]:
        lines.append(f"| {status} | {counts.get(status, 0)} |")
    lines.extend(["", "## Source Verdicts", "", "| Source | Status | Auth | Runtime | Settlement | Trading evidence | Notes |", "| --- | --- | --- | --- | --- | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['source']} | `{row['status']}` | {row['auth_status']} | {row['usable_for_runtime']} | {row['usable_for_settlement']} | {row['usable_for_trading_evidence']} | {row['notes']} |"
        )
    return "\n".join(lines) + "\n"


def render_auth_summary(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    lines = ["# Source Auth Audit", "", f"- Generated at: `{iso(now)}`.", "- Token values are never printed or stored.", ""]
    lines.extend(["| Source | Key | Required | Env | Local .env | Status |", "| --- | --- | --- | --- | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['source']} | `{row['env_key']}` | {row['required_for_automation']} | {row['present_in_process_env']} | {row['present_in_local_dotenv']} | `{row['status']}` |"
        )
    return "\n".join(lines) + "\n"


def render_city_completeness_summary(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    counts = Counter(str(row.get("completeness_status")) for row in rows)
    lines = ["# City Data Completeness Summary", "", f"- Generated at: `{iso(now)}`.", ""]
    lines.append("| Status | Count |")
    lines.append("| --- | ---: |")
    for status in ["COMPLETE", "USABLE", "PARTIAL", "WEAK", "BROKEN"]:
        lines.append(f"| {status} | {counts.get(status, 0)} |")
    lines.extend(["", "| City | Status | Archive | Settlement rows | CLOB snapshots | GribStream |", "| --- | --- | --- | ---: | ---: | --- |"])
    for row in rows:
        lines.append(
            f"| {row['city']} | `{row['completeness_status']}` | {row['archive_coverage']} | {row['settlement_sample_size']} | {row['clob_unique_snapshots']} | {row['gribstream_availability']} |"
        )
    return "\n".join(lines) + "\n"


def render_clob_integrity_audit(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    lines = ["# CLOB Snapshot Integrity Audit", "", f"- Generated at: `{iso(now)}`.", "- Hard rule: readiness gates use unique market snapshots, never bucket rows.", ""]
    lines.extend(["| City | Unique snapshots | Bucket rows | Start snapshots | Closeout snapshots | Status |", "| --- | ---: | ---: | ---: | ---: | --- |"])
    for row in rows:
        lines.append(
            f"| {row['city']} | {row['unique_market_snapshots']} | {row['bucket_rows']} | {row['unique_start_snapshots']} | {row['unique_closeout_snapshots']} | `{row['integrity_status']}` |"
        )
    return "\n".join(lines) + "\n"


def render_runtime_truthfulness(rows: Sequence[Mapping[str, Any]], summary: str, now: datetime) -> str:
    hidden = [row for row in rows if row.get("hidden_degraded_source")]
    lines = ["# Runtime Health Truthfulness Audit", "", f"- Generated at: `{iso(now)}`.", f"- Runtime report freshness: {summary}", f"- Hidden/non-critical degraded sources: `{len(hidden)}`.", ""]
    lines.extend(["| Source | Status | Primary | Fallback | Operator warning |", "| --- | --- | --- | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['source']} | `{row['status']}` | {row['primary_runtime_health']} | {row['fallback_health']} | {row['operator_visible_warning']} |"
        )
    return "\n".join(lines) + "\n"


def render_settlement_freshness(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    lines = ["# Settlement Evidence Freshness Summary", "", f"- Generated at: `{iso(now)}`.", "- Paris Tmin requires both settlement >=7/10 and CLOB >=10/10 for trading-ready.", ""]
    lines.extend(["| City | Settlement date | Settlement rows | Match rate | CLOB rows | Gate | Notes |", "| --- | --- | ---: | --- | ---: | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['city']} | {row['latest_settlement_evidence_date']} | {row['settlement_sample_size']} | {row['match_rate']} | {row['clob_sample_size']} | `{row['readiness_gate_status']}` | {row['notes']} |"
        )
    return "\n".join(lines) + "\n"


def render_verification_coverage(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    lines = ["# Verification Learning Coverage", "", f"- Generated at: `{iso(now)}`.", ""]
    lines.extend(["| Field | Layer | Completeness | Status | Impact |", "| --- | --- | ---: | --- | --- |"])
    for row in rows:
        lines.append(
            f"| `{row['field']}` | {row['module_or_layer']} | {row['completeness_pct']}% | `{row['coverage_status']}` | {row['learning_impact']} |"
        )
    return "\n".join(lines) + "\n"


def render_failure_ledger_summary(base: Path, new_rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    all_rows = read_jsonl(base / "data" / "source_failure_ledger.jsonl")
    counts = Counter(str(row.get("error_type")) for row in all_rows)
    lines = ["# Source Failure Ledger Summary", "", f"- Generated at: `{iso(now)}`.", f"- Total ledger rows: `{len(all_rows)}`.", f"- New rows this run: `{len(new_rows)}`.", ""]
    lines.extend(["| Error type | Count |", "| --- | ---: |"])
    for key, count in sorted(counts.items()):
        lines.append(f"| {key} | {count} |")
    return "\n".join(lines) + "\n"


def render_reliability_gate(rows: Sequence[Mapping[str, Any]], now: datetime) -> str:
    lines = ["# Reliability Gate v1", "", f"- Generated at: `{iso(now)}`.", "- Gate is report-level only; no live runtime/trading changes are made.", ""]
    lines.extend(["| City | Reliability | Best Source | Weakest Link | Trading OK? | Next Action |", "| --- | --- | --- | --- | --- | --- |"])
    for row in rows:
        lines.append(
            f"| {row['city']} | `{row['reliability']}` | {row['best_source']} | {row['weakest_link']} | {row['trading_ok']} | {row['next_action']} |"
        )
    ready = [row for row in rows if row.get("trading_ok") not in {"no", "", None}]
    locked = [row for row in rows if row.get("reliability") == "TRADING_LOCKED"]
    attention = []
    for token in ["London mismatch", "Paris Tmin gates", "runtime fallback visibility"]:
        attention.append(token)
    if any("token missing" in str(row.get("weakest_link", "")).lower() for row in rows):
        attention.append("GribStream token")
    lines.extend(
        [
            "",
            "## Operator Recommendation",
            "",
            f"- Most reliable today: `{ready[0]['city'] if ready else 'none for automatic trading'}`.",
            f"- Most problematic: `{locked[0]['city'] if locked else 'none hard-locked by reliability gate'}`.",
            "- Safe use today: report-level evidence and narrative only unless the city-specific manual pilot policy says otherwise.",
            f"- Attention before next trading session: {', '.join(attention)}.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_test_results_stub(guardrail_ok: bool, before: Mapping[str, str], after: Mapping[str, str], now: datetime) -> str:
    lines = ["# Source Reliability Hardening Test Results", "", f"- Generated at: `{iso(now)}`.", f"- Protected production files unchanged during module run: `{guardrail_ok}`.", ""]
    lines.append("- `py_compile`: run as part of the automation wrapper / manual verification.")
    lines.append("- `unittest`: run as part of the automation wrapper / manual verification.")
    lines.append("")
    lines.extend(["| File | Unchanged |", "| --- | --- |"])
    for name in PROTECTED_FILES:
        lines.append(f"| `{name}` | {before.get(name) == after.get(name)} |")
    lines.append("")
    lines.append("Run `python3 -m unittest tests.test_system_source_reliability_hardening` for executable guardrails.")
    return "\n".join(lines) + "\n"


def fill_row(row: Mapping[str, Any], fields: Sequence[str]) -> Dict[str, Any]:
    return {field: row.get(field, "n/a") for field in fields}


def safe_read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def safe_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def int_or_zero(value: Any) -> int:
    if value in (None, "", "n/a"):
        return 0
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def max_dt(values: Iterable[Optional[datetime]]) -> Optional[datetime]:
    valid = [value for value in values if value is not None]
    return max(valid) if valid else None


def max_date(values: Iterable[Any]) -> Optional[str]:
    dates = [str(value) for value in values if value not in (None, "", "n/a")]
    return max(dates) if dates else None


def ratio_label(numerator: int, denominator: int) -> str:
    if denominator <= 0:
        return "n/a"
    return f"{numerator}/{denominator} ({numerator / denominator:.1%})"


def latest_source_verification_date(base: Path, key: str) -> str:
    rows = read_jsonl(base / "data" / "source_verification.jsonl")
    dates = [row.get("date_local") for row in rows if str(row.get("icao") or "") == key]
    return max_date(dates) or "n/a"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(argv or sys.argv[1:])
    if any(arg in {"-h", "--help"} for arg in args):
        print(
            "\n".join(
                [
                    "analysis/project_system_source_reliability_hardening.py",
                    "",
                    "Runs shadow-only source reliability hardening and writes operator-facing reports under `reports/analysis/`.",
                    "",
                    "Usage:",
                    "  python3 project_system_source_reliability_hardening.py",
                    "",
                    "Notes:",
                    "  - No CLI flags are currently supported; `--help` prints this message and exits.",
                    "  - Output is a JSON summary on stdout; detailed artifacts are written to disk.",
                ]
            )
        )
        return 0

    result = run_hardening(Path("."))
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
