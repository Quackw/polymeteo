#!/usr/bin/env python3
"""Independent regional-model research collector.

This process is intentionally one-way: it may read a copied city plan and
existing shadow-model snapshots, but it writes only to its own lab directory.
It never emits trading permissions, Telegram events, or order instructions.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import statistics
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from core.open_meteo_shared_cache import fetch_json as fetch_shared_json
except ModuleNotFoundError:  # pragma: no cover - server-safe flat deployment
    from open_meteo_shared_cache import fetch_json as fetch_shared_json


SAFETY = {
    "mode": "research_only",
    "lab_only": True,
    "decision_influence": False,
    "telegram_allowed": False,
    "orders_allowed": False,
    "shared_state_write_allowed": False,
}

PROVIDERS = {
    "ecmwf_ifs_global": {
        "endpoint": "https://api.open-meteo.com/v1/ecmwf",
        "label": "ECMWF IFS Global",
        "region": "all",
    },
    "gfs_global": {
        "endpoint": "https://api.open-meteo.com/v1/gfs",
        "label": "NOAA GFS Global",
        "region": "all",
        "models": "gfs_seamless",
    },
    "dwd_icon_seamless": {
        "endpoint": "https://api.open-meteo.com/v1/dwd-icon",
        "label": "DWD ICON Seamless",
        "region": "europe",
    },
    "jma_seamless": {
        "endpoint": "https://api.open-meteo.com/v1/jma",
        "label": "JMA Seamless",
        "region": "jma_msm_domain",
    },
    "noaa_hrrr": {
        "endpoint": "https://api.open-meteo.com/v1/gfs",
        "label": "NOAA HRRR",
        "region": "usa",
        "models": "ncep_hrrr_conus",
    },
    "noaa_nbm": {
        "endpoint": "https://api.open-meteo.com/v1/gfs",
        "label": "NOAA NBM",
        "region": "usa",
        "models": "ncep_nbm_conus",
    },
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        handle.write(text)
        temporary = Path(handle.name)
    os.replace(temporary, path)
    os.chmod(path, 0o644)


def atomic_json(path: Path, payload: Any) -> None:
    atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def classify(city: dict[str, Any]) -> str:
    lat = float(city["lat"])
    lon = float(city["lon"])
    station = str(city.get("icao") or city.get("station") or "")
    if station.startswith("K") and station not in {"K"}:
        return "usa"
    if 35 <= lat <= 72 and -12 <= lon <= 45:
        return "europe"
    if 0 <= lat <= 50 and 60 <= lon <= 150:
        return "asia"
    return "other"


def provider_accepts_city(spec: dict[str, Any], city: dict[str, Any]) -> bool:
    region = spec["region"]
    if region == "all":
        return True
    if region == "jma_msm_domain":
        # The high-resolution JMA MSM component exposed by the seamless
        # endpoint covers Japan, Korea and the adjacent western Pacific.
        # Do not label expected out-of-domain Asian gaps as provider failures.
        lat = float(city["lat"])
        lon = float(city["lon"])
        return 20.0 <= lat <= 50.0 and 120.0 <= lon <= 150.0
    return city["region"] == region


def market_temperature(value_c: float, region: str) -> dict[str, Any]:
    canonical_c = round(float(value_c), 2)
    if region == "usa":
        return {
            "market_unit": "F",
            "tmax_market_unit": round(canonical_c * 9.0 / 5.0 + 32.0, 6),
            "temperature_conversion": "C*9/5+32",
        }
    return {
        "market_unit": "C",
        "tmax_market_unit": canonical_c,
        "temperature_conversion": "identity",
    }


def load_cities(path: Path) -> list[dict[str, Any]]:
    payload = read_json(path)
    rows = payload.get("cities")
    if not isinstance(rows, list):
        raise ValueError(f"city plan has no cities: {path}")
    result = []
    for row in rows:
        if not isinstance(row, dict) or not all(key in row for key in ("icao", "city", "lat", "lon", "tz")):
            continue
        result.append({**row, "region": classify(row)})
    if len(result) < 40:
        raise ValueError(f"city plan unexpectedly small: {len(result)}")
    return result


def fetch_batch(
    spec: dict[str, Any],
    cities: list[dict[str, Any]],
    timeout: float,
    retries: int = 2,
    *,
    shared_cache_dir: Path | None = None,
    cache_ttl_seconds: float = 9000.0,
    stale_if_error_seconds: float = 21600.0,
    min_request_interval_seconds: float = 3.0,
    cache_events: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    parameters = {
        "latitude": ",".join(str(row["lat"]) for row in cities),
        "longitude": ",".join(str(row["lon"]) for row in cities),
        "hourly": "temperature_2m,cloud_cover,shortwave_radiation",
        "daily": "temperature_2m_max",
        "timezone": "auto",
        "forecast_days": 3,
    }
    if spec.get("models"):
        parameters["models"] = str(spec["models"])
    query = urllib.parse.urlencode(parameters)
    url = f"{spec['endpoint']}?{query}"
    if shared_cache_dir is not None:
        try:
            payload, metadata = fetch_shared_json(
                url,
                cache_dir=shared_cache_dir,
                timeout=timeout,
                headers={"User-Agent": "regional-model-lab/1.0"},
                ttl_seconds=cache_ttl_seconds,
                stale_if_error_seconds=stale_if_error_seconds,
                min_interval_seconds=min_request_interval_seconds,
            )
        except Exception as exc:
            metadata = getattr(exc, "open_meteo_metadata", None)
            if cache_events is not None and isinstance(metadata, dict):
                cache_events.append(metadata)
            raise
        if cache_events is not None:
            cache_events.append(metadata)
    else:
        request = urllib.request.Request(
            url, headers={"User-Agent": "regional-model-lab/1.0"}
        )
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    payload = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                retryable = exc.code == 429 or 500 <= exc.code < 600
                if not retryable or attempt >= retries:
                    raise
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    delay = float(retry_after)
                except (TypeError, ValueError):
                    delay = 2.0 * (attempt + 1)
                time.sleep(max(1.0, min(delay, 20.0)))
    values = payload if isinstance(payload, list) else [payload]
    if len(values) != len(cities):
        raise ValueError(f"provider returned {len(values)} locations for {len(cities)} requests")
    return values


def summarize_provider(provider: str, city: dict[str, Any], payload: dict[str, Any], generated: str) -> list[dict[str, Any]]:
    hourly_units = payload.get("hourly_units") if isinstance(payload.get("hourly_units"), dict) else {}
    daily_units = payload.get("daily_units") if isinstance(payload.get("daily_units"), dict) else {}
    expected_units = {
        "temperature_2m": "°C",
        "cloud_cover": "%",
        "shortwave_radiation": "W/m²",
    }
    mismatches = {
        key: hourly_units.get(key)
        for key, expected in expected_units.items()
        if hourly_units.get(key) != expected
    }
    if daily_units.get("temperature_2m_max") != "°C":
        mismatches["temperature_2m_max"] = daily_units.get("temperature_2m_max")
    if mismatches:
        raise ValueError(f"unexpected provider units: {mismatches}")

    daily = payload.get("daily") if isinstance(payload.get("daily"), dict) else {}
    hourly = payload.get("hourly") if isinstance(payload.get("hourly"), dict) else {}
    times = hourly.get("time") or []
    temperatures = hourly.get("temperature_2m") or []
    clouds = hourly.get("cloud_cover") or []
    radiation = hourly.get("shortwave_radiation") or []
    hourly_rows = []
    for index, stamp in enumerate(times):
        try:
            hourly_rows.append({
                "time": str(stamp),
                "date": str(stamp)[:10],
                "temperature_c": float(temperatures[index]),
                "cloud_cover_pct": float(clouds[index]),
                "shortwave_radiation_wm2": float(radiation[index]),
            })
        except (IndexError, TypeError, ValueError):
            continue

    results = []
    dates = daily.get("time") or sorted({row["date"] for row in hourly_rows})
    maxima = daily.get("temperature_2m_max") or []
    for date_index, local_date in enumerate(dates):
        day = [row for row in hourly_rows if row["date"] == str(local_date)]
        if not day:
            continue
        peak = max(day, key=lambda row: row["temperature_c"])
        daylight = [row for row in day if row["shortwave_radiation_wm2"] > 20]
        before_peak = [row for row in daylight if row["time"] <= peak["time"]]
        tmax = float(maxima[date_index]) if date_index < len(maxima) and maxima[date_index] is not None else peak["temperature_c"]
        tmax_c = round(tmax, 2)
        results.append({
            **SAFETY,
            "schema_version": "regional_model_lab_forecast_v1",
            "generated_at_utc": generated,
            "provider": provider,
            "provider_label": PROVIDERS[provider]["label"],
            "region": city["region"],
            "station": city["icao"],
            "city": city["city"],
            "timezone": city["tz"],
            "provider_timezone": payload.get("timezone"),
            "local_date": str(local_date),
            "canonical_temperature_unit": "C",
            "tmax_c": tmax_c,
            **market_temperature(tmax_c, city["region"]),
            "peak_local_time": peak["time"][11:16],
            "mean_cloud_before_peak_pct": round(statistics.fmean(row["cloud_cover_pct"] for row in before_peak), 1) if before_peak else None,
            "max_radiation_wm2": round(max(row["shortwave_radiation_wm2"] for row in day), 1),
            "daylight_heating_range_c": round(max(row["temperature_c"] for row in daylight) - min(row["temperature_c"] for row in daylight), 2) if daylight else None,
            "source": "Open-Meteo provider endpoint",
        })
    return results


def collect_regional(
    cities: list[dict[str, Any]],
    timeout: float,
    batch_size: int = 48,
    request_delay: float = 0.75,
    *,
    shared_cache_dir: Path | None = None,
    cache_ttl_seconds: float = 9000.0,
    stale_if_error_seconds: float = 21600.0,
    min_request_interval_seconds: float = 3.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    generated = iso(utc_now())
    rows: list[dict[str, Any]] = []
    statuses: list[dict[str, Any]] = []
    cache_events: list[dict[str, Any]] = []
    for provider, spec in PROVIDERS.items():
        selected = [row for row in cities if provider_accepts_city(spec, row)]
        provider_count = 0
        errors = []
        for offset in range(0, len(selected), batch_size):
            batch = selected[offset:offset + batch_size]
            try:
                event_index = len(cache_events)
                responses = fetch_batch(
                    spec,
                    batch,
                    timeout,
                    shared_cache_dir=shared_cache_dir,
                    cache_ttl_seconds=cache_ttl_seconds,
                    stale_if_error_seconds=stale_if_error_seconds,
                    min_request_interval_seconds=min_request_interval_seconds,
                    cache_events=cache_events,
                )
                request_event = (
                    cache_events[event_index]
                    if len(cache_events) > event_index
                    else {}
                )
                if request_event.get("stale"):
                    errors.append(
                        {
                            "stations": [row["icao"] for row in batch],
                            "error": (
                                "SharedCacheStale: "
                                f"{request_event.get('cache_status')} "
                                f"age={request_event.get('age_seconds')}s"
                            ),
                        }
                    )
                for city, payload in zip(batch, responses):
                    try:
                        produced = summarize_provider(provider, city, payload, generated)
                        rows.extend(produced)
                        provider_count += len(produced)
                    except Exception as exc:
                        errors.append({"stations": [city["icao"]], "error": f"{type(exc).__name__}: {exc}"})
            except Exception as exc:
                errors.append({"stations": [row["icao"] for row in batch], "error": f"{type(exc).__name__}: {exc}"})
            if request_delay > 0 and offset + batch_size < len(selected):
                time.sleep(request_delay)
        covered = sorted({row["station"] for row in rows if row["provider"] == provider})
        missing = sorted(row["icao"] for row in selected if row["icao"] not in covered)
        statuses.append({
            "provider": provider,
            "cities": len(selected),
            "stations_with_rows": len(covered),
            "forecast_rows": provider_count,
            "missing_stations": missing,
            "coverage_ok": not missing,
            "coverage_scope": spec["region"],
            "errors": errors,
        })
    return rows, statuses, cache_events


def existing_us_rows(project_root: Path, generated: str) -> list[dict[str, Any]]:
    rows = []
    generated_dt = datetime.fromisoformat(generated)
    for model in ("hrrr", "nbm"):
        payload = read_json(project_root / "outputs" / f"us_{model}_shadow_snapshot.json")
        try:
            upstream_dt = datetime.fromisoformat(str(payload.get("generated_at_utc")).replace("Z", "+00:00"))
            age_hours = (generated_dt - upstream_dt).total_seconds() / 3600
        except (TypeError, ValueError):
            age_hours = 999999
        if not -1 <= age_hours <= 12:
            continue
        for row in payload.get("rows", []) if isinstance(payload.get("rows"), list) else []:
            if not isinstance(row, dict):
                continue
            market_projection = (
                market_temperature(float(row["tmax_c"]), "usa")
                if row.get("tmax_c") is not None
                else {
                    "market_unit": "F",
                    "tmax_market_unit": None,
                    "temperature_conversion": "C*9/5+32",
                }
            )
            rows.append({
                **SAFETY,
                "schema_version": "regional_model_lab_forecast_v1",
                "generated_at_utc": generated,
                "upstream_generated_at_utc": row.get("generated_at_utc"),
                "provider": f"existing_{model}_shadow",
                "provider_label": f"Existing {model.upper()} shadow",
                "region": "usa",
                "station": row.get("station"),
                "city": row.get("city"),
                "timezone": None,
                "local_date": row.get("local_date"),
                "tmax_c": row.get("tmax_c"),
                **market_projection,
                "peak_local_time": row.get("tmax_local_time"),
                "mean_cloud_before_peak_pct": None,
                "max_radiation_wm2": None,
                "daylight_heating_range_c": None,
                "source": f"read-only existing {model.upper()} shadow snapshot",
            })
    return rows


def build_comparison(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("station") and row.get("local_date") and row.get("tmax_c") is not None:
            groups.setdefault((str(row["station"]), str(row["local_date"])), []).append(row)
    result = []
    for (station, local_date), values in sorted(groups.items()):
        tmax_values = [float(row["tmax_c"]) for row in values]
        result.append({
            "station": station,
            "city": values[0].get("city"),
            "region": values[0].get("region"),
            "local_date": local_date,
            "models": {str(row["provider"]): row.get("tmax_c") for row in values},
            "model_count": len(values),
            "mean_tmax_c": round(statistics.fmean(tmax_values), 2),
            "spread_c": round(max(tmax_values) - min(tmax_values), 2),
            "agreement": "high" if max(tmax_values) - min(tmax_values) <= 1 else "medium" if max(tmax_values) - min(tmax_values) <= 2 else "low",
        })
    return result


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Региональная лаборатория моделей",
        "",
        "**ИССЛЕДОВАНИЕ. НЕ ТОРГОВЫЙ СИГНАЛ. НЕ ВЛИЯЕТ НА TELEGRAM И СДЕЛКИ.**",
        "",
        f"Обновлено: `{payload['generated_at_utc']}`",
        f"Покрытие городов: **{payload['summary']['covered_city_count']} / {payload['summary']['city_count']}**",
        f"Городов без прогноза: **{payload['summary']['missing_city_count']}**",
        f"План совпадает с каноническим: **{'да' if payload['summary']['city_plan_matches_canonical'] else 'нет'}**",
        f"Строк прогнозов: **{payload['summary']['forecast_rows']}**",
        f"Сравнимых городо-дней: **{payload['summary']['comparison_rows']}**",
        "",
        "| Город | Дата | Регион | Модели, °C | Разброс | Согласие |",
        "|---|---|---|---|---:|---|",
    ]
    for row in payload["comparisons"]:
        models = ", ".join(f"{name}: {value}" for name, value in row["models"].items())
        lines.append(f"| {row['city']} | {row['local_date']} | {row['region']} | {models} | {row['spread_c']:.2f}° | {row['agreement']} |")
    return "\n".join(lines) + "\n"


def render_html(payload: dict[str, Any]) -> str:
    table_rows = "".join(
        "<tr>"
        f"<td><strong>{html.escape(str(row['city']))}</strong><small>{html.escape(str(row['station']))}</small></td>"
        f"<td>{html.escape(str(row['local_date']))}</td>"
        f"<td>{html.escape(str(row['region']))}</td>"
        f"<td>{html.escape(', '.join(f'{key}: {value}°' for key, value in row['models'].items()))}</td>"
        f"<td>{row['spread_c']:.2f}°</td><td><span class='tag {row['agreement']}'>{row['agreement']}</span></td>"
        "</tr>" for row in payload["comparisons"]
    )
    return f"""<!doctype html><html lang='ru'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Региональная лаборатория моделей</title><style>
body{{margin:0;background:#0d1114;color:#e8edf0;font:15px system-ui,sans-serif}}main{{max-width:1280px;margin:auto;padding:28px}}h1{{margin:0 0 8px}}.warning{{border-left:4px solid #f5b642;background:#171d21;padding:14px;margin:20px 0}}.metrics{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:20px 0}}.metric{{background:#151b1f;border:1px solid #2a3339;padding:16px}}.metric strong{{display:block;font-size:26px}}table{{width:100%;border-collapse:collapse;background:#12171a}}th,td{{text-align:left;padding:12px;border-bottom:1px solid #283138}}small{{display:block;color:#84939d}}.tag{{padding:3px 7px;border-radius:4px;background:#343d43}}.high{{color:#72d69a}}.medium{{color:#f5c15d}}.low{{color:#ff7777}}@media(max-width:700px){{.metrics{{grid-template-columns:1fr}}table{{font-size:12px}}th,td{{padding:8px}}}}
</style></head><body><main><h1>Региональная лаборатория моделей</h1><p>Обновлено {html.escape(payload['generated_at_utc'])}</p><div class='warning'><strong>ИССЛЕДОВАНИЕ</strong><br>Не торговый сигнал. Не влияет на рабочую модель, Telegram и сделки.</div>
<div class='metrics'><div class='metric'><span>Покрытие городов</span><strong>{payload['summary']['covered_city_count']} / {payload['summary']['city_count']}</strong></div><div class='metric'><span>Прогнозов</span><strong>{payload['summary']['forecast_rows']}</strong></div><div class='metric'><span>Сравнений</span><strong>{payload['summary']['comparison_rows']}</strong></div></div>
<table><thead><tr><th>Город</th><th>Дата</th><th>Регион</th><th>Модели</th><th>Разброс</th><th>Согласие</th></tr></thead><tbody>{table_rows}</tbody></table></main></body></html>"""


def append_history(path: Path, payload: dict[str, Any]) -> None:
    key = payload["run_id"]
    if path.exists() and key in path.read_text(encoding="utf-8", errors="replace"):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")


def last_good_history(path: Path) -> dict[str, Any]:
    latest: dict[str, Any] = {}
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(payload, dict):
                    continue
                summary = payload.get("summary") or {}
                forecast_rows = int(summary.get("forecast_rows") or 0)
                providers_ok = int(summary.get("providers_ok") or 0)
                covered = int(summary.get("covered_city_count") or 0)
                if forecast_rows > 0 and providers_ok >= 4 and covered >= 40:
                    latest = payload
    except OSError:
        return {}
    return latest


def run(
    city_plan: Path,
    project_root: Path,
    output_root: Path,
    timeout: float,
    *,
    shared_cache_dir: Path | None = None,
    cache_ttl_seconds: float = 9000.0,
    stale_if_error_seconds: float = 21600.0,
    min_request_interval_seconds: float = 3.0,
) -> dict[str, Any]:
    generated = iso(utc_now())
    cities = load_cities(city_plan)
    canonical_city_plan = project_root / "inputs" / "models" / "ifs_shadow_plan.json"
    city_plan_hash = sha256_file(city_plan)
    canonical_city_plan_hash = sha256_file(canonical_city_plan)
    city_plan_matches_canonical = bool(city_plan_hash and city_plan_hash == canonical_city_plan_hash)
    rows, statuses, cache_events = collect_regional(
        cities,
        timeout,
        shared_cache_dir=shared_cache_dir,
        cache_ttl_seconds=cache_ttl_seconds,
        stale_if_error_seconds=stale_if_error_seconds,
        min_request_interval_seconds=min_request_interval_seconds,
    )
    upstream_controls = existing_us_rows(project_root, generated)
    comparisons = build_comparison(rows)
    covered_stations = sorted({str(row["station"]) for row in rows if row.get("station")})
    missing_cities = [
        {"station": city["icao"], "city": city["city"], "region": city["region"]}
        for city in cities
        if city["icao"] not in covered_stations
    ]
    run_id = hashlib.sha256((generated + "|" + "|".join(sorted(str(row.get("station")) for row in rows))).encode()).hexdigest()[:16]
    payload = {
        **SAFETY,
        "schema_version": "regional_model_lab_run_v2",
        "run_id": run_id,
        "generated_at_utc": generated,
        "comparison_input_policy": "independent_fetches_only",
        "attribution": "Independent forecasts via Open-Meteo provider endpoints: ECMWF IFS and NOAA GFS global baselines plus DWD ICON, JMA, NOAA HRRR and NOAA NBM regional models. Existing project snapshots are retained only as isolated upstream controls.",
        "summary": {
            "city_count": len(cities),
            "covered_city_count": len(covered_stations),
            "missing_city_count": len(missing_cities),
            "city_plan_matches_canonical": city_plan_matches_canonical,
            "forecast_rows": len(rows),
            "upstream_control_rows": len(upstream_controls),
            "comparison_rows": len(comparisons),
            "providers_ok": sum(status["coverage_ok"] and not status["errors"] for status in statuses),
            "providers_with_issues": sum(not status["coverage_ok"] or bool(status["errors"]) for status in statuses),
        },
        "provider_status": statuses,
        "source_cache": {
            "enabled": shared_cache_dir is not None,
            "directory": str(shared_cache_dir) if shared_cache_dir else None,
            "requests": len(cache_events),
            "network_requests": sum(
                bool(event.get("network_requested")) for event in cache_events
            ),
            "fresh_cache_hits": sum(
                event.get("cache_status") == "fresh_hit"
                for event in cache_events
            ),
            "stale_cache_hits": sum(
                bool(event.get("stale")) for event in cache_events
            ),
            "events": cache_events,
        },
        "city_plan_integrity": {
            "lab_plan_sha256": city_plan_hash,
            "canonical_plan_sha256": canonical_city_plan_hash,
            "matches": city_plan_matches_canonical,
        },
        "missing_cities": missing_cities,
        "comparisons": comparisons,
        "forecasts": rows,
        "upstream_controls": upstream_controls,
    }
    output_root.mkdir(parents=True, exist_ok=True)
    previous_latest = read_json(output_root / "latest.json")
    previous_summary = previous_latest.get("summary") or {}
    previous_rows = int(previous_summary.get("forecast_rows") or 0)
    previous_healthy = (
        previous_rows > 0
        and int(previous_summary.get("providers_ok") or 0) >= 4
        and int(previous_summary.get("covered_city_count") or 0) >= 40
    )
    current_healthy = (
        bool(rows)
        and int(payload["summary"]["providers_ok"]) >= 4
        and int(payload["summary"]["covered_city_count"]) >= 40
    )
    if not previous_healthy:
        recovered = last_good_history(output_root / "history.jsonl")
        if recovered:
            previous_latest = recovered
            previous_rows = int((recovered.get("summary") or {}).get("forecast_rows") or 0)
            previous_healthy = True
            atomic_json(output_root / "latest.json", recovered)
    publish_latest = current_healthy or not previous_healthy
    payload["publication"] = {
        "latest_updated": publish_latest,
        "previous_good_preserved": not publish_latest,
        "reason": (
            "healthy_provider_coverage"
            if current_healthy
            else "transient_partial_provider_failure"
        ),
    }
    atomic_json(output_root / "last_attempt.json", payload)
    append_history(output_root / "attempt_history.jsonl", payload)
    if publish_latest:
        atomic_json(output_root / "latest.json", payload)
        atomic_text(output_root / "report.md", render_markdown(payload))
        atomic_text(output_root / "index.html", render_html(payload))
        append_history(output_root / "history.jsonl", payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--city-plan", type=Path, required=True)
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--shared-cache-dir", type=Path)
    parser.add_argument("--cache-ttl-seconds", type=float, default=9000.0)
    parser.add_argument("--stale-if-error-seconds", type=float, default=21600.0)
    parser.add_argument(
        "--min-request-interval-seconds",
        type=float,
        default=3.0,
    )
    args = parser.parse_args()
    payload = run(
        args.city_plan,
        args.project_root,
        args.output_root,
        args.timeout,
        shared_cache_dir=args.shared_cache_dir,
        cache_ttl_seconds=args.cache_ttl_seconds,
        stale_if_error_seconds=args.stale_if_error_seconds,
        min_request_interval_seconds=args.min_request_interval_seconds,
    )
    print(json.dumps({"run_id": payload["run_id"], **payload["summary"], **SAFETY}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
