#!/usr/bin/env python3
"""Observe cloud changes outside the Himawari footprint.

The collector uses public NOAA GOES imagery for the Americas and the open
EUMETSAT EUMETView WMS for Europe/Africa.  It is deliberately observation
only: the values are temporal image proxies, never an absolute cloud fraction
and never a trade permission.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from PIL import Image
except ModuleNotFoundError:  # pragma: no cover
    Image = None

try:
    from scripts.aviation_weather_enrichment import load_stations
    from scripts.himawari_cloud_shadow import (
        SAFETY,
        analyze_patch,
        append_jsonl,
        iso,
        load_json,
        previous_sample,
        solar_elevation_deg,
        write_json,
    )
except ModuleNotFoundError:  # pragma: no cover - flat server deployment
    from aviation_weather_enrichment import load_stations
    from himawari_cloud_shadow import (
        SAFETY,
        analyze_patch,
        append_jsonl,
        iso,
        load_json,
        previous_sample,
        solar_elevation_deg,
        write_json,
    )


SCHEMA = "world_cloud_shadow_v1"
NOAA_PAGE = "https://www.star.nesdis.noaa.gov/goes/fulldisk_band.php"
EUMETSAT_CAPABILITIES = (
    "https://view.eumetsat.int/geoserver/wms"
    "?service=WMS&request=GetCapabilities"
)
EUMETSAT_WMS = "https://view.eumetsat.int/geoserver/mtg_fd/wms"
EUMETSAT_RSS_WMS = "https://view.eumetsat.int/geoserver/msg_rss/wms"
USER_AGENT = "Polymeteo-World-Cloud-Shadow/1.0"
METEOSAT_FULL_BBOX = (-70.0, -70.0, 70.0, 70.0)
METEOSAT_RSS_BBOX = (-64.2857055664062, 13.0, 84.2857055664062, 78.0)


@dataclass(frozen=True)
class GoesPlatform:
    key: str
    page_satellite: str
    archive_satellite: str
    subpoint_lon: float


GOES_PLATFORMS = (
    GoesPlatform("goes_east", "G16", "GOES19", -75.2),
    GoesPlatform("goes_west", "G18", "GOES18", -137.2),
)


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
        timezone.utc
    )


def _fetch(
    url: str,
    *,
    timeout: float,
    opener: Callable[..., Any],
) -> tuple[bytes, dict[str, str]]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(request, timeout=timeout) as response:
        data = response.read()
        headers = {str(key).lower(): str(value) for key, value in response.headers.items()}
    if not data:
        raise RuntimeError(f"empty response from {url}")
    return data, headers


def _goes_latest_url(page: str, platform: GoesPlatform, band: str) -> tuple[str, datetime]:
    pattern = re.compile(
        rf"https://cdn\.star\.nesdis\.noaa\.gov/{platform.archive_satellite}"
        rf"/ABI/FD/{band}/(\d{{11}})_{platform.archive_satellite}"
        rf"-ABI-FD-{band}-1808x1808\.jpg"
    )
    matches = pattern.findall(page)
    if not matches:
        raise RuntimeError(
            f"no timestamped {platform.archive_satellite} band {band} image"
        )
    stamp = max(matches)
    observed = datetime.strptime(stamp, "%Y%j%H%M").replace(tzinfo=timezone.utc)
    url = (
        f"https://cdn.star.nesdis.noaa.gov/{platform.archive_satellite}"
        f"/ABI/FD/{band}/{stamp}_{platform.archive_satellite}"
        f"-ABI-FD-{band}-678x678.jpg"
    )
    return url, observed


def fetch_goes(
    platform: GoesPlatform,
    *,
    band: str,
    now: datetime,
    timeout: float,
    opener: Callable[..., Any],
) -> dict[str, Any]:
    page_url = f"{NOAA_PAGE}?band={band}&length=12&sat={platform.page_satellite}"
    page_data, _ = _fetch(page_url, timeout=timeout, opener=opener)
    image_url, observed = _goes_latest_url(
        page_data.decode("utf-8", errors="replace"),
        platform,
        band,
    )
    if observed > now:
        raise RuntimeError(f"future GOES image rejected: {iso(observed)}")
    data, _ = _fetch(image_url, timeout=timeout, opener=opener)
    return {
        "data": data,
        "url": image_url,
        "observed_at_utc": iso(observed),
        "source_age_minutes": round((now - observed).total_seconds() / 60.0, 3),
        "sha256": hashlib.sha256(data).hexdigest(),
        "time_basis": "timestamped_noaa_filename",
    }


def _eumetsat_layer_time(capabilities: bytes, layer_name: str) -> datetime:
    root = ET.fromstring(capabilities)
    namespace = {"w": "http://www.opengis.net/wms"}
    for layer in root.findall(".//w:Layer", namespace):
        if layer.findtext("w:Name", default="", namespaces=namespace) != layer_name:
            continue
        for dimension in layer.findall("w:Dimension", namespace):
            if dimension.attrib.get("name") == "time":
                value = dimension.attrib.get("default")
                if value:
                    return _parse_time(value)
    raise RuntimeError(f"no default time for EUMETSAT layer {layer_name}")


def fetch_meteosat(
    *,
    layer_name: str,
    wms_url: str = EUMETSAT_WMS,
    bbox: tuple[float, float, float, float] = METEOSAT_FULL_BBOX,
    width: int = 1200,
    height: int = 1200,
    now: datetime,
    timeout: float,
    opener: Callable[..., Any],
    capabilities: bytes | None = None,
) -> dict[str, Any]:
    if capabilities is None:
        capabilities, _ = _fetch(
            EUMETSAT_CAPABILITIES,
            timeout=timeout,
            opener=opener,
        )
    observed = _eumetsat_layer_time(capabilities, layer_name)
    if observed > now:
        raise RuntimeError(f"future Meteosat image rejected: {iso(observed)}")
    query = urllib.parse.urlencode(
        {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": layer_name,
            "styles": "",
            "crs": "CRS:84",
            "bbox": ",".join(str(value) for value in bbox),
            "width": str(width),
            "height": str(height),
            "format": "image/jpeg",
            "time": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    url = f"{wms_url}?{query}"
    data, headers = _fetch(url, timeout=timeout, opener=opener)
    if "image/" not in headers.get("content-type", ""):
        raise RuntimeError(f"EUMETSAT returned {headers.get('content-type')!r}")
    return {
        "data": data,
        "url": url,
        "observed_at_utc": iso(observed),
        "source_age_minutes": round((now - observed).total_seconds() / 60.0, 3),
        "sha256": hashlib.sha256(data).hexdigest(),
        "time_basis": "eumetview_wms_layer_time_dimension",
    }


def _wrap_longitude(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0


def goes_view_score(platform: GoesPlatform, lon: float) -> float:
    """Prefer the satellite whose subpoint is closest to the station."""
    return 1.0 - abs(_wrap_longitude(lon - platform.subpoint_lon)) / 90.0


def goes_pixel(
    platform: GoesPlatform,
    *,
    width: int,
    height: int,
    lat: float,
    lon: float,
) -> tuple[int, int, float] | None:
    """Project a station into a NOAA GOES full-disk image."""
    equatorial_radius = 6378.137
    polar_radius = 6356.7523
    satellite_radius = 42164.16
    latitude = math.radians(lat)
    delta_lon = math.radians(_wrap_longitude(lon - platform.subpoint_lon))
    geocentric_lat = math.atan(
        (polar_radius**2 / equatorial_radius**2) * math.tan(latitude)
    )
    earth_radius = polar_radius / math.sqrt(
        1.0
        - (
            1.0 - polar_radius**2 / equatorial_radius**2
        )
        * math.cos(geocentric_lat) ** 2
    )
    point_x = earth_radius * math.cos(geocentric_lat) * math.cos(delta_lon)
    point_y = earth_radius * math.cos(geocentric_lat) * math.sin(delta_lon)
    point_z = earth_radius * math.sin(geocentric_lat)
    normal_x = point_x / equatorial_radius**2
    normal_y = point_y / equatorial_radius**2
    normal_z = point_z / polar_radius**2
    sight_x = satellite_radius - point_x
    sight_y = -point_y
    sight_z = -point_z
    if sight_x * normal_x + sight_y * normal_y + sight_z * normal_z <= 0.0:
        return None
    scan_x = satellite_radius - point_x
    scan_y = -point_y
    scan_z = point_z
    distance = math.sqrt(scan_x**2 + scan_y**2 + scan_z**2)
    x_angle = math.asin(-scan_y / distance)
    y_angle = math.atan(scan_z / scan_x)
    maximum = 0.151844
    if abs(x_angle) > maximum or abs(y_angle) > maximum:
        return None
    x = round((x_angle + maximum) / (2.0 * maximum) * (width - 1))
    y = round((maximum - y_angle) / (2.0 * maximum) * (height - 1))
    margin = 1.0 - max(abs(x_angle), abs(y_angle)) / maximum
    return x, y, margin


def eumetsat_pixel(
    *,
    width: int,
    height: int,
    lat: float,
    lon: float,
    bbox: tuple[float, float, float, float] = METEOSAT_FULL_BBOX,
) -> tuple[int, int, float] | None:
    west, south, east, north = bbox
    if not (west <= lon <= east and south <= lat <= north):
        return None
    x = round((lon - west) / (east - west) * (width - 1))
    y = round((north - lat) / (north - south) * (height - 1))
    margin = min(
        (lon - west) / (east - west),
        (east - lon) / (east - west),
        (lat - south) / (north - south),
        (north - lat) / (north - south),
    ) * 2.0
    return x, y, margin


def meteosat_pixel(
    *,
    width: int,
    height: int,
    lat: float,
    lon: float,
) -> tuple[int, int, float] | None:
    """Backward-compatible full-disk projection helper."""
    return eumetsat_pixel(
        width=width,
        height=height,
        lat=lat,
        lon=lon,
        bbox=METEOSAT_FULL_BBOX,
    )


def classify_change(
    current: float,
    previous: float | None,
    *,
    channel: str,
    solar_elevation: float,
    source_age_minutes: float,
) -> tuple[str, float | None]:
    if previous is None:
        return "BASELINE_PENDING", None
    change = round(current - previous, 3)
    if source_age_minutes > 20.0:
        return "STALE_CONTEXT_ONLY", change
    if channel == "infrared":
        if change <= -25.0:
            return "IR_PROXY_DECREASING", change
        if change >= 20.0:
            return "IR_PROXY_INCREASING", change
        return "IR_STABLE_OR_MIXED", change
    if solar_elevation < 10.0:
        return "LOW_SUN_CONTEXT_ONLY", change
    if change <= -25.0:
        return "RAPID_CLEARING", change
    if change <= -15.0:
        return "CLEARING", change
    if change >= 20.0:
        return "CLOUD_BUILDING", change
    return "STABLE_OR_MIXED", change


def safe_analyze_patch(
    image: Any,
    *,
    center_x: int,
    center_y: int,
    radius: int,
) -> tuple[dict[str, Any] | None, str | None]:
    """Keep one unusable station patch from aborting the global cycle."""
    try:
        return (
            analyze_patch(
                image,
                center_x=center_x,
                center_y=center_y,
                radius=radius,
            ),
            None,
        )
    except ValueError as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _previous_same_channel(
    history: list[dict[str, Any]],
    *,
    observed_at: datetime,
    channel: str,
) -> dict[str, Any] | None:
    matching = [row for row in history if row.get("measurement_channel") == channel]
    return previous_sample(matching, observed_at=observed_at)


def carry_forward_missing_rows(
    rows: dict[str, dict[str, Any]],
    unsupported: list[str],
    previous_rows: dict[str, dict[str, Any]],
    *,
    now: datetime,
    max_age_minutes: float = 90.0,
) -> list[str]:
    """Keep recent context across a transient source outage, marked stale."""
    carried: list[str] = []
    for icao in list(unsupported):
        previous = previous_rows.get(icao)
        if not previous:
            continue
        try:
            observed = _parse_time(str(previous["observed_at_utc"]))
        except (KeyError, TypeError, ValueError):
            continue
        age_minutes = (now - observed).total_seconds() / 60.0
        if age_minutes < 0.0 or age_minutes > max_age_minutes:
            continue
        row = dict(previous)
        row.update(
            {
                "generated_at_utc": iso(now),
                "source_cutoff_utc": iso(now),
                "source_age_minutes": round(age_minutes, 3),
                "cloud_change_signal": (
                    "STALE_CONTEXT_ONLY"
                    if age_minutes > 20.0
                    else row.get("cloud_change_signal")
                ),
                "carried_forward_after_source_error": True,
                "permission": "observation_only",
                "safety": SAFETY,
            }
        )
        rows[icao] = row
        unsupported.remove(icao)
        carried.append(icao)
    return carried


def load_previous_rows(output: Path, journal: Path) -> dict[str, dict[str, Any]]:
    """Recover the newest station rows from both latest output and journal."""
    recovered = dict((load_json(output, {}).get("rows") or {}))
    try:
        with journal.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                icao = str(row.get("icao") or "")
                if not icao:
                    continue
                existing = recovered.get(icao)
                row_time = str(row.get("observed_at_utc") or "")
                existing_time = str((existing or {}).get("observed_at_utc") or "")
                if existing is None or row_time > existing_time:
                    recovered[icao] = row
    except OSError:
        pass
    return recovered


def run(
    args: argparse.Namespace,
    *,
    now: datetime | None = None,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    if Image is None:
        raise RuntimeError("Pillow is required for satellite point sampling")
    stations = load_stations(args.station_source)
    previous_rows = load_previous_rows(args.output, args.journal)
    state = load_json(
        args.state,
        {
            "schema_version": SCHEMA,
            "station_history": {},
            "seen_observations": [],
            "safety": SAFETY,
        },
    )
    histories = dict(state.get("station_history") or {})
    seen = set(state.get("seen_observations") or [])
    source_status: dict[str, Any] = {}
    source_images: dict[tuple[str, str], dict[str, Any]] = {}

    capabilities: bytes | None = None
    try:
        capabilities, _ = _fetch(
            EUMETSAT_CAPABILITIES,
            timeout=args.timeout,
            opener=opener,
        )
    except Exception as exc:
        source_status["eumetsat_capabilities"] = {
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
        }

    for source_key, wms_url, bbox, size, layers in (
        (
            "meteosat",
            EUMETSAT_WMS,
            METEOSAT_FULL_BBOX,
            (800, 800),
            (
                ("visible", "mtg_fd:vis06_hrfi"),
                ("infrared", "mtg_fd:ir105_hrfi"),
            ),
        ),
        (
            "meteosat_rss",
            EUMETSAT_RSS_WMS,
            METEOSAT_RSS_BBOX,
            (900, 400),
            (
                ("visible", "msg_rss:rgb_natural_nrt"),
                ("infrared", "msg_rss:ir039_nrt"),
            ),
        ),
    ):
        channel_status: dict[str, Any] = {}
        for channel, layer in layers:
            try:
                if capabilities is None:
                    raise RuntimeError("EUMETSAT capabilities unavailable")
                item = fetch_meteosat(
                    layer_name=layer,
                    wms_url=wms_url,
                    bbox=bbox,
                    width=size[0],
                    height=size[1],
                    now=now,
                    timeout=args.timeout,
                    opener=opener,
                    capabilities=capabilities,
                )
                item["image"] = Image.open(io.BytesIO(item["data"])).convert("RGB")
                item["layer"] = layer
                item["bbox"] = bbox
                source_images[(source_key, channel)] = item
                channel_status[channel] = {"status": "ok"}
            except Exception as exc:
                channel_status[channel] = {
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
        successful = sum(
            row.get("status") == "ok" for row in channel_status.values()
        )
        source_status[source_key] = {
            "status": (
                "ok" if successful == len(channel_status)
                else "partial" if successful
                else "error"
            ),
            "channels": channel_status,
        }

    for platform in GOES_PLATFORMS:
        channel_status = {}
        for channel, band in (("visible", "02"), ("infrared", "13")):
            try:
                item = fetch_goes(
                    platform,
                    band=band,
                    now=now,
                    timeout=args.timeout,
                    opener=opener,
                )
                item["image"] = Image.open(io.BytesIO(item["data"])).convert("RGB")
                item["band"] = band
                source_images[(platform.key, channel)] = item
                channel_status[channel] = {"status": "ok"}
            except Exception as exc:
                channel_status[channel] = {
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                }
        successful = sum(
            row.get("status") == "ok" for row in channel_status.values()
        )
        source_status[platform.key] = {
            "status": (
                "ok" if successful == len(channel_status)
                else "partial" if successful
                else "error"
            ),
            "channels": channel_status,
        }

    rows: dict[str, dict[str, Any]] = {}
    journal_rows: list[dict[str, Any]] = []
    unsupported: list[str] = []
    patch_analysis_errors: dict[str, str] = {}
    for icao, station in sorted(stations.items()):
        try:
            lat = float(station["lat"])
            lon = float(station["lon"])
        except (KeyError, TypeError, ValueError):
            unsupported.append(icao)
            continue
        candidates: list[tuple[float, str, tuple[int, int, float]]] = []
        for source_key, priority in (("meteosat", 0.1), ("meteosat_rss", 2.0)):
            meteosat_visible = source_images.get((source_key, "visible"))
            meteosat_infrared = source_images.get((source_key, "infrared"))
            reference = meteosat_visible or meteosat_infrared
            if reference:
                projected = eumetsat_pixel(
                    width=reference["image"].width,
                    height=reference["image"].height,
                    lat=lat,
                    lon=lon,
                    bbox=reference["bbox"],
                )
                if projected:
                    candidates.append((projected[2] + priority, source_key, projected))
        for platform in GOES_PLATFORMS:
            visible = source_images.get((platform.key, "visible"))
            infrared = source_images.get((platform.key, "infrared"))
            reference = visible or infrared
            if not reference:
                continue
            projected = goes_pixel(
                platform,
                width=reference["image"].width,
                height=reference["image"].height,
                lat=lat,
                lon=lon,
            )
            if projected:
                candidates.append(
                    (
                        goes_view_score(platform, lon),
                        platform.key,
                        projected,
                    )
                )
        if not candidates:
            unsupported.append(icao)
            continue
        _, source_key, projected = max(candidates, key=lambda item: item[0])
        reference = (
            source_images.get((source_key, "visible"))
            or source_images[(source_key, "infrared")]
        )
        reference_observed = _parse_time(reference["observed_at_utc"])
        solar = solar_elevation_deg(reference_observed, lat, lon)
        desired_channel = "visible" if solar >= 10.0 else "infrared"
        item = source_images.get((source_key, desired_channel))
        channel = desired_channel
        if item is None:
            channel = "infrared" if desired_channel == "visible" else "visible"
            item = source_images.get((source_key, channel))
        if item is None:
            unsupported.append(icao)
            continue
        image = item["image"]
        if source_key.startswith("meteosat"):
            current_projection = eumetsat_pixel(
                width=image.width,
                height=image.height,
                lat=lat,
                lon=lon,
                bbox=item["bbox"],
            )
            radius = args.meteosat_patch_radius_px
        else:
            platform = next(p for p in GOES_PLATFORMS if p.key == source_key)
            current_projection = goes_pixel(
                platform,
                width=image.width,
                height=image.height,
                lat=lat,
                lon=lon,
            )
            radius = args.goes_patch_radius_px
        if current_projection is None:
            unsupported.append(icao)
            continue
        x, y, margin = current_projection
        metrics, patch_error = safe_analyze_patch(
            image,
            center_x=x,
            center_y=y,
            radius=radius,
        )
        if metrics is None:
            unsupported.append(icao)
            patch_analysis_errors[icao] = patch_error or "unusable_station_patch"
            continue
        observed_at = _parse_time(item["observed_at_utc"])
        history = list(histories.get(icao) or [])
        prior = _previous_same_channel(
            history,
            observed_at=observed_at,
            channel=channel,
        )
        prior_proxy = (
            float(prior["bright_cloud_proxy_pct"])
            if prior and prior.get("bright_cloud_proxy_pct") is not None
            else None
        )
        signal, change = classify_change(
            metrics["bright_cloud_proxy_pct"],
            prior_proxy,
            channel=channel,
            solar_elevation=solar,
            source_age_minutes=float(item["source_age_minutes"]),
        )
        observation_key = f"{source_key}|{channel}|{item['observed_at_utc']}|{icao}"
        patch_dir = args.patch_dir / observed_at.strftime("%Y%m%dT%H%MZ")
        patch_path = patch_dir / f"{icao}_{source_key}_{channel}.png"
        if observation_key not in seen:
            patch_dir.mkdir(parents=True, exist_ok=True)
            metrics["crop"].save(patch_path, format="PNG", optimize=True)
        row = {
            "schema_version": SCHEMA,
            "generated_at_utc": iso(now),
            "observed_at_utc": item["observed_at_utc"],
            "source_cutoff_utc": iso(now),
            "source_age_minutes": item["source_age_minutes"],
            "source": (
                "EUMETSAT Meteosat rapid scan"
                if source_key == "meteosat_rss"
                else "EUMETSAT Meteosat-12 FCI"
                if source_key == "meteosat"
                else f"NOAA {source_key.replace('_', ' ').title()} ABI"
            ),
            "source_platform": source_key,
            "source_url": item["url"],
            "source_sha256": item["sha256"],
            "time_basis": item["time_basis"],
            "measurement_channel": channel,
            "channel_id": item.get("layer") or item.get("band"),
            "icao": icao,
            "city": station.get("name") or station.get("city") or icao,
            "lat": lat,
            "lon": lon,
            "station_pixel": [x, y],
            "view_margin_ratio": round(margin, 4),
            "patch_radius_px": radius,
            "patch_path": str(patch_path),
            "solar_elevation_deg": solar,
            "mean_brightness_pct": metrics["mean_brightness_pct"],
            "p75_brightness_pct": metrics["p75_brightness_pct"],
            "bright_cloud_proxy_pct": metrics["bright_cloud_proxy_pct"],
            "very_bright_cloud_proxy_pct": metrics[
                "very_bright_cloud_proxy_pct"
            ],
            "cloud_proxy_change_20m_pct": change,
            "cloud_change_signal": signal,
            "valid_pixels": metrics["valid_pixels"],
            "masked_overlay_pixels": metrics["masked_overlay_pixels"],
            "calibration_status": "temporal_proxy_not_absolute_cloud_fraction",
            "dense_cloud_interpretation": (
                "very_bright_temporal_proxy_requires_local_calibration"
            ),
            "permission": "observation_only",
            "safety": SAFETY,
        }
        rows[icao] = row
        if observation_key not in seen:
            seen.add(observation_key)
            journal_rows.append(row)
            history.append(
                {
                    key: row[key]
                    for key in (
                        "observed_at_utc",
                        "measurement_channel",
                        "bright_cloud_proxy_pct",
                        "very_bright_cloud_proxy_pct",
                        "cloud_change_signal",
                    )
                }
            )
            histories[icao] = history[-36:]
        metrics.pop("crop", None)

    carried_forward = carry_forward_missing_rows(
        rows,
        unsupported,
        previous_rows,
        now=now,
    )
    append_jsonl(args.journal, journal_rows)
    state.update(
        {
            "updated_at_utc": iso(now),
            "station_history": histories,
            "seen_observations": list(seen)[-20000:],
            "safety": SAFETY,
        }
    )
    write_json(args.state, state)
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": iso(now),
        "rows": rows,
        "coverage": {
            "configured_stations": len(stations),
            "latest_rows": len(rows),
            "fresh_within_20m": sum(
                float(row["source_age_minutes"]) <= 20.0 for row in rows.values()
            ),
            "new_observations": len(journal_rows),
            "carried_forward_after_source_error": len(carried_forward),
            "unsupported_stations": unsupported,
            "patch_analysis_errors": patch_analysis_errors,
            "by_platform": {
                platform: sum(
                    row.get("source_platform") == platform for row in rows.values()
                )
                for platform in (
                    "meteosat_rss",
                    "meteosat",
                    "goes_east",
                    "goes_west",
                )
            },
            "by_channel": {
                channel: sum(
                    row.get("measurement_channel") == channel for row in rows.values()
                )
                for channel in ("visible", "infrared")
            },
        },
        "sources": source_status,
        "decision": "collect_world_cloud_change_evidence",
        "safety": SAFETY,
    }
    write_json(args.output, payload)
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--patch-dir", type=Path, required=True)
    parser.add_argument("--goes-patch-radius-px", type=int, default=4)
    parser.add_argument("--meteosat-patch-radius-px", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--full-output",
        action="store_true",
        help="Print all station rows; default output is a compact service summary",
    )
    return parser.parse_args()


if __name__ == "__main__":
    arguments = parse_args()
    result = run(arguments)
    printed = result if arguments.full_output else {
        "schema_version": result["schema_version"],
        "generated_at_utc": result["generated_at_utc"],
        "coverage": result["coverage"],
        "sources": result["sources"],
        "decision": result["decision"],
        "safety": result["safety"],
    }
    print(json.dumps(printed, ensure_ascii=False, indent=2, sort_keys=True))
