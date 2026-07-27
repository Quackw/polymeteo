#!/usr/bin/env python3
"""Paper-only radar and lightning context for configured weather stations.

The collector deliberately produces observations, not trading permissions.
It combines:

* RainViewer composite radar tiles for precipitation echoes worldwide;
* NOAA GOES GLM level-2 flash coordinates for the Americas;
* EUMETSAT MTG Lightning Imager accumulated flash-area imagery for
  Europe and Africa.

Asia has no open geostationary lightning mapper in this stack.  For those
stations the output explicitly says that lightning coordinates are
unavailable instead of relabelling convective cloud imagery as lightning.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from PIL import Image
except ModuleNotFoundError:  # pragma: no cover - verified on runtime
    Image = None

try:
    from netCDF4 import Dataset
except ModuleNotFoundError:  # pragma: no cover - verified on runtime
    Dataset = None

try:
    from scripts.weather_event_shadow import load_stations
except ModuleNotFoundError:  # pragma: no cover - flat server deployment
    from weather_event_shadow import load_stations


SCHEMA = "weather_storm_context_shadow_v1"
RAIN_METADATA_URL = "https://api.rainviewer.com/public/weather-maps.json"
EUMETSAT_CAPABILITIES = (
    "https://view.eumetsat.int/geoserver/wms"
    "?service=WMS&request=GetCapabilities"
)
EUMETSAT_WMS = "https://view.eumetsat.int/geoserver/ows"
EUMETSAT_LAYER = "mtg_fd:li_afa"
EUMETSAT_BBOX = (-70.0, -70.0, 70.0, 70.0)
EUMETSAT_PRECIPITATION_LAYER = "mtg_fd:h40b"
SATELLITE_PRECIPITATION_FALLBACK_STATIONS = {
    "FACT",  # Cape Town
    "OPKC",  # Karachi
    "SAEZ",  # Buenos Aires
    "UUWW",  # Moscow
}
GOES_BUCKETS = {
    "goes_east": "noaa-goes19",
    "goes_west": "noaa-goes18",
}
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}
USER_AGENT = "Polymeteo-Storm-Context-Shadow/1.0"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        output = float(value)
    except (TypeError, ValueError):
        return None
    return output if math.isfinite(output) else None


def fetch_bytes(
    url: str,
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
    )
    with opener(request, timeout=timeout) as response:
        payload = response.read()
    if not payload:
        raise RuntimeError(f"empty response from {url}")
    return payload


def fetch_json(
    url: str,
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, Any]:
    return json.loads(fetch_bytes(url, timeout=timeout, opener=opener))


def image_from_bytes(payload: bytes):
    if Image is None:
        raise RuntimeError("Pillow is required for radar/lightning imagery")
    image = Image.open(io.BytesIO(payload))
    image.load()
    return image.convert("RGBA")


def _center_echo_metrics(
    image,
    *,
    radius_px: int,
) -> dict[str, Any]:
    width, height = image.size
    cx = width // 2
    cy = height // 2
    radius = max(1, radius_px)
    total = 0
    echoes = 0
    max_alpha = 0
    strongest_rgb = (0, 0, 0)
    strongest_score = -1
    for y in range(max(0, cy - radius), min(height, cy + radius + 1)):
        for x in range(max(0, cx - radius), min(width, cx + radius + 1)):
            if (x - cx) ** 2 + (y - cy) ** 2 > radius ** 2:
                continue
            total += 1
            red, green, blue, alpha = image.getpixel((x, y))
            max_alpha = max(max_alpha, alpha)
            if alpha <= 0:
                continue
            echoes += 1
            # This is a colour strength proxy, not reflectivity in dBZ.
            score = alpha * 1000 + red + green + blue
            if score > strongest_score:
                strongest_score = score
                strongest_rgb = (red, green, blue)
    return {
        "sample_pixels": total,
        "echo_pixels": echoes,
        "echo_fraction": round(echoes / total, 5) if total else 0.0,
        "max_alpha": max_alpha,
        "strongest_rgb": list(strongest_rgb) if echoes else None,
        "echo_present": bool(echoes),
    }


def _center_opaque_fraction(image, *, radius_px: int) -> float:
    width, height = image.size
    cx = width // 2
    cy = height // 2
    radius = max(1, radius_px)
    total = 0
    opaque = 0
    for y in range(max(0, cy - radius), min(height, cy + radius + 1)):
        for x in range(max(0, cx - radius), min(width, cx + radius + 1)):
            if (x - cx) ** 2 + (y - cy) ** 2 > radius ** 2:
                continue
            total += 1
            if image.getpixel((x, y))[3] > 0:
                opaque += 1
    return round(opaque / total, 5) if total else 1.0


def radar_radius_px(latitude: float, *, zoom: int, radius_km: float) -> int:
    metres_per_pixel = (
        156543.03392 * max(0.15, math.cos(math.radians(latitude))) / (2 ** zoom)
    )
    return max(2, min(100, round(radius_km * 1000.0 / metres_per_pixel)))


def fetch_radar_rows(
    stations: dict[str, dict[str, Any]],
    *,
    now: datetime,
    timeout: float,
    radius_km: float,
    zoom: int,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    metadata = fetch_json(RAIN_METADATA_URL, timeout=timeout, opener=opener)
    frames = list((metadata.get("radar") or {}).get("past") or [])
    if not frames:
        raise RuntimeError("RainViewer returned no past radar frames")
    frame = frames[-1]
    frame_time = datetime.fromtimestamp(int(frame["time"]), tz=timezone.utc)
    if frame_time > now + timedelta(minutes=2):
        raise RuntimeError("future radar frame rejected")
    host = str(metadata["host"]).rstrip("/")
    path = str(frame["path"])
    rows: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    for icao, station in stations.items():
        lat = float(station["lat"])
        lon = float(station["lon"])
        url = (
            f"{host}{path}/256/{zoom}/{lat:.5f}/{lon:.5f}/2/0_1.png"
        )
        coverage_url = (
            f"{host}/v2/coverage/0/256/{zoom}/"
            f"{lat:.5f}/{lon:.5f}/0/0_0.png"
        )
        try:
            radius_px = radar_radius_px(
                lat,
                zoom=zoom,
                radius_km=radius_km,
            )
            image = image_from_bytes(
                fetch_bytes(url, timeout=timeout, opener=opener)
            )
            metrics = _center_echo_metrics(
                image,
                radius_px=radius_px,
            )
            coverage_image = image_from_bytes(
                fetch_bytes(
                    coverage_url,
                    timeout=timeout,
                    opener=opener,
                )
            )
            # RainViewer documents transparent mask pixels as covered and
            # black/opaque pixels as unavailable.
            unavailable_fraction = _center_opaque_fraction(
                coverage_image,
                radius_px=radius_px,
            )
            coverage_available = unavailable_fraction < 0.5
            rows[icao] = {
                "radar_source": "RainViewer composite radar",
                "radar_source_url": url,
                "radar_coverage_url": coverage_url,
                "radar_observed_at_utc": iso(frame_time),
                "radar_age_minutes": round(
                    (now - frame_time).total_seconds() / 60.0,
                    3,
                ),
                "radar_radius_km": radius_km,
                "radar_coverage_available": coverage_available,
                "radar_unavailable_fraction": unavailable_fraction,
                "radar_echo_fraction": metrics["echo_fraction"],
                "radar_echo_present": (
                    metrics["echo_present"] if coverage_available else None
                ),
                "radar_strongest_rgb": metrics["strongest_rgb"],
                "radar_measurement": (
                    "coloured_echo_pixel_fraction_not_dbz"
                ),
            }
        except Exception as error:  # source-specific degradation is recorded
            errors[icao] = f"{type(error).__name__}: {error}"
    return rows, {
        "status": "ok" if rows else "failed",
        "observed_at_utc": iso(frame_time),
        "source_age_minutes": round(
            (now - frame_time).total_seconds() / 60.0,
            3,
        ),
        "rows": len(rows),
        "coverage_available": sum(
            bool(row.get("radar_coverage_available"))
            for row in rows.values()
        ),
        "errors": errors,
        "source": "RainViewer Weather Maps API",
        "measurement": "composite_radar_echo_image",
    }


def eumetsat_default_time(
    capabilities: bytes,
    *,
    layer_name: str,
) -> datetime:
    root = ET.fromstring(capabilities)
    namespace = {"w": "http://www.opengis.net/wms"}
    for layer in root.findall(".//w:Layer", namespace):
        if layer.findtext("w:Name", default="", namespaces=namespace) != layer_name:
            continue
        for dimension in layer.findall("w:Dimension", namespace):
            if dimension.attrib.get("name") == "time":
                parsed = parse_time(str(dimension.attrib.get("default") or ""))
                if parsed:
                    return parsed
    raise RuntimeError(f"no default time for EUMETSAT layer {layer_name}")


def fetch_eumetsat_lightning(
    stations: dict[str, dict[str, Any]],
    *,
    now: datetime,
    timeout: float,
    width: int,
    height: int,
    radius_km: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    capabilities = fetch_bytes(
        EUMETSAT_CAPABILITIES,
        timeout=timeout,
        opener=opener,
    )
    observed = eumetsat_default_time(
        capabilities,
        layer_name=EUMETSAT_LAYER,
    )
    if observed > now + timedelta(minutes=2):
        raise RuntimeError("future EUMETSAT lightning image rejected")
    bbox_text = ",".join(str(value) for value in EUMETSAT_BBOX)
    query = urllib.parse.urlencode(
        {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": EUMETSAT_LAYER,
            "styles": "",
            "crs": "CRS:84",
            "bbox": bbox_text,
            "width": width,
            "height": height,
            "format": "image/png",
            "transparent": "true",
            "time": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    url = f"{EUMETSAT_WMS}?{query}"
    image = image_from_bytes(
        fetch_bytes(url, timeout=timeout, opener=opener)
    )
    min_lon, min_lat, max_lon, max_lat = EUMETSAT_BBOX
    rows: dict[str, dict[str, Any]] = {}
    for icao, station in stations.items():
        lat = float(station["lat"])
        lon = float(station["lon"])
        if not (min_lon <= lon <= max_lon and min_lat <= lat <= max_lat):
            continue
        x = round((lon - min_lon) / (max_lon - min_lon) * (width - 1))
        y = round((max_lat - lat) / (max_lat - min_lat) * (height - 1))
        km_per_x = max(
            1.0,
            111.32 * math.cos(math.radians(lat))
            * (max_lon - min_lon) / width,
        )
        km_per_y = 111.32 * (max_lat - min_lat) / height
        radius_px = max(1, round(radius_km / min(km_per_x, km_per_y)))
        total = 0
        flashes = 0
        for yy in range(max(0, y - radius_px), min(height, y + radius_px + 1)):
            for xx in range(max(0, x - radius_px), min(width, x + radius_px + 1)):
                if (xx - x) ** 2 + (yy - y) ** 2 > radius_px ** 2:
                    continue
                total += 1
                if image.getpixel((xx, yy))[3] > 0:
                    flashes += 1
        rows[icao] = {
            "lightning_source": "EUMETSAT MTG Lightning Imager",
            "lightning_source_url": url,
            "lightning_observed_at_utc": iso(observed),
            "lightning_age_minutes": round(
                (now - observed).total_seconds() / 60.0,
                3,
            ),
            "lightning_radius_km": radius_km,
            "lightning_pixels_nearby": flashes,
            "lightning_activity_nearby": bool(flashes),
            "lightning_measurement": "accumulated_flash_area_pixels",
            "lightning_coordinates_available": True,
        }
    return rows, {
        "status": "ok",
        "observed_at_utc": iso(observed),
        "source_age_minutes": round(
            (now - observed).total_seconds() / 60.0,
            3,
        ),
        "rows": len(rows),
        "source": "EUMETSAT MTG Lightning Imager",
        "measurement": "accumulated_flash_area",
    }


def _image_nearby_fraction(
    image,
    *,
    latitude: float,
    longitude: float,
    bbox: tuple[float, float, float, float],
    radius_km: float,
) -> float:
    """Return styled precipitation-pixel coverage near one station."""
    width, height = image.size
    min_lon, min_lat, max_lon, max_lat = bbox
    if not (min_lon <= longitude <= max_lon and min_lat <= latitude <= max_lat):
        return 0.0
    x = round(
        (longitude - min_lon) / (max_lon - min_lon) * (width - 1)
    )
    y = round(
        (max_lat - latitude) / (max_lat - min_lat) * (height - 1)
    )
    km_per_x = max(
        1.0,
        111.32 * max(0.15, math.cos(math.radians(latitude)))
        * (max_lon - min_lon) / width,
    )
    km_per_y = 111.32 * (max_lat - min_lat) / height
    radius_px = max(1, round(radius_km / min(km_per_x, km_per_y)))
    total = 0
    precipitation = 0
    for yy in range(max(0, y - radius_px), min(height, y + radius_px + 1)):
        for xx in range(max(0, x - radius_px), min(width, x + radius_px + 1)):
            if (xx - x) ** 2 + (yy - y) ** 2 > radius_px ** 2:
                continue
            total += 1
            if image.getpixel((xx, yy))[3] > 0:
                precipitation += 1
    return round(precipitation / total, 5) if total else 0.0


def satellite_precipitation_change_signal(
    *,
    rate_mm_h: float,
    current_fraction: float,
    previous_fraction: float,
) -> str:
    """Describe precipitation evolution without claiming a radar track."""
    difference = current_fraction - previous_fraction
    if rate_mm_h > 0.0:
        if difference >= 0.08:
            return "precipitation_at_station_intensifying"
        if difference <= -0.08:
            return "precipitation_at_station_weakening"
        return "precipitation_at_station_stable"
    if current_fraction >= 0.02 and difference >= 0.04:
        return "nearby_precipitation_growing_or_approaching"
    if previous_fraction >= 0.02 and difference <= -0.04:
        return "nearby_precipitation_weakening_or_departing"
    if current_fraction >= 0.02:
        return "nearby_precipitation_stable"
    return "dry_near_station"


def _eumetsat_map_url(
    *,
    layer: str,
    observed: datetime,
    width: int,
    height: int,
) -> str:
    query = urllib.parse.urlencode(
        {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetMap",
            "layers": layer,
            "styles": "",
            "crs": "CRS:84",
            "bbox": ",".join(str(value) for value in EUMETSAT_BBOX),
            "width": width,
            "height": height,
            "format": "image/png",
            "transparent": "true",
            "time": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    return f"{EUMETSAT_WMS}?{query}"


def _eumetsat_precipitation_feature(
    *,
    latitude: float,
    longitude: float,
    observed: datetime,
    timeout: float,
    opener: Callable[..., Any],
) -> tuple[float | None, float | None, str]:
    query = urllib.parse.urlencode(
        {
            "service": "WMS",
            "version": "1.3.0",
            "request": "GetFeatureInfo",
            "layers": EUMETSAT_PRECIPITATION_LAYER,
            "query_layers": EUMETSAT_PRECIPITATION_LAYER,
            "styles": "",
            "crs": "CRS:84",
            "bbox": (
                f"{longitude - 1.0},{latitude - 1.0},"
                f"{longitude + 1.0},{latitude + 1.0}"
            ),
            "width": 101,
            "height": 101,
            "i": 50,
            "j": 50,
            "info_format": "text/plain",
            "time": observed.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
    )
    url = f"{EUMETSAT_WMS}?{query}"
    text = fetch_bytes(url, timeout=timeout, opener=opener).decode(
        "utf-8",
        errors="replace",
    )
    rate_match = re.search(
        r"Instantaneous_rain_rate\s*=\s*([-+]?\d+(?:\.\d+)?)",
        text,
    )
    quality_match = re.search(
        r"Quality_index\s*=\s*([-+]?\d+(?:\.\d+)?)",
        text,
    )
    rate = number(rate_match.group(1)) if rate_match else None
    quality = number(quality_match.group(1)) if quality_match else None
    return rate, quality, url


def fetch_eumetsat_satellite_precipitation(
    stations: dict[str, dict[str, Any]],
    *,
    now: datetime,
    timeout: float,
    width: int,
    height: int,
    radius_km: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Fill the four known open-radar gaps with satellite precipitation."""
    capabilities = fetch_bytes(
        EUMETSAT_CAPABILITIES,
        timeout=timeout,
        opener=opener,
    )
    observed = eumetsat_default_time(
        capabilities,
        layer_name=EUMETSAT_PRECIPITATION_LAYER,
    )
    if observed > now + timedelta(minutes=2):
        raise RuntimeError("future EUMETSAT precipitation image rejected")
    previous_observed = observed - timedelta(minutes=10)
    current_url = _eumetsat_map_url(
        layer=EUMETSAT_PRECIPITATION_LAYER,
        observed=observed,
        width=width,
        height=height,
    )
    previous_url = _eumetsat_map_url(
        layer=EUMETSAT_PRECIPITATION_LAYER,
        observed=previous_observed,
        width=width,
        height=height,
    )
    current_image = image_from_bytes(
        fetch_bytes(current_url, timeout=timeout, opener=opener)
    )
    previous_image = image_from_bytes(
        fetch_bytes(previous_url, timeout=timeout, opener=opener)
    )

    rows: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    for icao in sorted(SATELLITE_PRECIPITATION_FALLBACK_STATIONS):
        station = stations.get(icao)
        if not station:
            errors[icao] = "station_not_configured"
            continue
        latitude = float(station["lat"])
        longitude = float(station["lon"])
        try:
            rate, quality, feature_url = _eumetsat_precipitation_feature(
                latitude=latitude,
                longitude=longitude,
                observed=observed,
                timeout=timeout,
                opener=opener,
            )
            coverage = (
                rate is not None
                and quality is not None
                and rate >= 0.0
                and quality >= 0.0
            )
            current_fraction = _image_nearby_fraction(
                current_image,
                latitude=latitude,
                longitude=longitude,
                bbox=EUMETSAT_BBOX,
                radius_km=radius_km,
            )
            previous_fraction = _image_nearby_fraction(
                previous_image,
                latitude=latitude,
                longitude=longitude,
                bbox=EUMETSAT_BBOX,
                radius_km=radius_km,
            )
            rows[icao] = {
                "satellite_precipitation_source": (
                    "EUMETSAT MTG blended satellite precipitation"
                ),
                "satellite_precipitation_source_url": feature_url,
                "satellite_precipitation_observed_at_utc": iso(observed),
                "satellite_precipitation_previous_observed_at_utc": iso(
                    previous_observed
                ),
                "satellite_precipitation_age_minutes": round(
                    (now - observed).total_seconds() / 60.0,
                    3,
                ),
                "satellite_precipitation_radius_km": radius_km,
                "satellite_precipitation_coverage_available": coverage,
                "satellite_precipitation_rate_mm_h": (
                    rate if coverage else None
                ),
                "satellite_precipitation_quality_index": (
                    quality if coverage else None
                ),
                "satellite_precipitation_nearby_fraction": (
                    current_fraction
                ),
                "satellite_precipitation_previous_nearby_fraction": (
                    previous_fraction
                ),
                "satellite_precipitation_nearby_present": (
                    current_fraction >= 0.02
                ),
                "satellite_precipitation_change_signal": (
                    satellite_precipitation_change_signal(
                        rate_mm_h=rate if coverage and rate is not None else 0.0,
                        current_fraction=current_fraction,
                        previous_fraction=previous_fraction,
                    )
                    if coverage
                    else "coverage_unavailable"
                ),
                "satellite_precipitation_edge_view_warning": bool(
                    coverage and quality is not None and quality < 50.0
                ),
                "satellite_precipitation_measurement": (
                    "instantaneous_satellite_rain_rate_not_radar"
                ),
            }
        except Exception as error:
            errors[icao] = f"{type(error).__name__}: {error}"
    return rows, {
        "status": "ok" if rows else "failed",
        "observed_at_utc": iso(observed),
        "previous_observed_at_utc": iso(previous_observed),
        "source_age_minutes": round(
            (now - observed).total_seconds() / 60.0,
            3,
        ),
        "rows": len(rows),
        "coverage_available": sum(
            bool(row.get("satellite_precipitation_coverage_available"))
            for row in rows.values()
        ),
        "edge_view_warnings": sorted(
            icao
            for icao, row in rows.items()
            if row.get("satellite_precipitation_edge_view_warning")
        ),
        "errors": errors,
        "source": "EUMETSAT MTG H40B",
        "measurement": (
            "instantaneous_satellite_precipitation_and_10m_image_change"
        ),
    }


def _s3_listing(
    bucket: str,
    prefix: str,
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> list[str]:
    query = urllib.parse.urlencode(
        {"list-type": "2", "prefix": prefix, "max-keys": "1000"}
    )
    payload = fetch_bytes(
        f"https://{bucket}.s3.amazonaws.com/?{query}",
        timeout=timeout,
        opener=opener,
    )
    root = ET.fromstring(payload)
    namespace = {"s": "http://s3.amazonaws.com/doc/2006-03-01/"}
    return [
        item.findtext("s:Key", default="", namespaces=namespace)
        for item in root.findall("s:Contents", namespace)
        if item.findtext("s:Key", default="", namespaces=namespace)
    ]


def _glm_candidates(
    bucket: str,
    *,
    now: datetime,
    timeout: float,
    max_files: int,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> list[str]:
    keys: list[str] = []
    for hours_back in (1, 0):
        instant = now - timedelta(hours=hours_back)
        prefix = (
            f"GLM-L2-LCFA/{instant:%Y}/"
            f"{instant.timetuple().tm_yday:03d}/{instant:%H}/"
        )
        keys.extend(
            _s3_listing(
                bucket,
                prefix,
                timeout=timeout,
                opener=opener,
            )
        )
    return sorted(set(keys))[-max_files:]


def _array_values(array: Any) -> Iterable[float]:
    values = array[:]
    if hasattr(values, "filled"):
        values = values.filled(float("nan"))
    if hasattr(values, "tolist"):
        values = values.tolist()
    if not isinstance(values, list):
        values = [values]
    for value in values:
        parsed = number(value)
        if parsed is not None:
            yield parsed


def fetch_goes_flashes(
    stations: dict[str, dict[str, Any]],
    *,
    now: datetime,
    timeout: float,
    radius_km: float,
    max_files: int,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    if Dataset is None:
        raise RuntimeError("netCDF4 is required for NOAA GLM coordinates")
    by_platform: dict[str, list[tuple[float, float]]] = {}
    source_files: dict[str, list[str]] = {}
    newest_time: dict[str, datetime] = {}
    errors: dict[str, str] = {}
    for platform, bucket in GOES_BUCKETS.items():
        flashes: list[tuple[float, float]] = []
        source_files[platform] = []
        try:
            keys = _glm_candidates(
                bucket,
                now=now,
                timeout=timeout,
                max_files=max_files,
                opener=opener,
            )
            for key in keys:
                url = f"https://{bucket}.s3.amazonaws.com/{key}"
                payload = fetch_bytes(url, timeout=timeout, opener=opener)
                with Dataset("inmemory.nc", mode="r", memory=payload) as dataset:
                    latitudes = list(_array_values(dataset.variables["flash_lat"]))
                    longitudes = list(_array_values(dataset.variables["flash_lon"]))
                    flashes.extend(zip(latitudes, longitudes))
                    coverage = str(
                        getattr(dataset, "time_coverage_end", "")
                    )
                    parsed = parse_time(coverage)
                    if parsed:
                        newest_time[platform] = max(
                            newest_time.get(platform, parsed),
                            parsed,
                        )
                source_files[platform].append(key)
            by_platform[platform] = flashes
        except Exception as error:
            errors[platform] = f"{type(error).__name__}: {error}"

    rows: dict[str, dict[str, Any]] = {}
    for icao, station in stations.items():
        lat = float(station["lat"])
        lon = float(station["lon"])
        if not (-170.0 <= lon <= -20.0 and -55.0 <= lat <= 55.0):
            continue
        platform = "goes_east" if lon >= -105.0 else "goes_west"
        flashes = by_platform.get(platform)
        observed = newest_time.get(platform)
        if flashes is None or observed is None:
            continue
        nearby = [
            (flash_lat, flash_lon)
            for flash_lat, flash_lon in flashes
            if haversine_km(lat, lon, flash_lat, flash_lon) <= radius_km
        ]
        rows[icao] = {
            "lightning_source": (
                "NOAA GOES-19 GLM"
                if platform == "goes_east"
                else "NOAA GOES-18 GLM"
            ),
            "lightning_source_url": (
                f"https://{GOES_BUCKETS[platform]}.s3.amazonaws.com/"
            ),
            "lightning_observed_at_utc": iso(observed),
            "lightning_age_minutes": round(
                (now - observed).total_seconds() / 60.0,
                3,
            ),
            "lightning_radius_km": radius_km,
            "lightning_flashes_nearby": len(nearby),
            "lightning_activity_nearby": bool(nearby),
            "lightning_measurement": "geolocated_total_lightning_flashes",
            "lightning_coordinates_available": True,
            "lightning_platform": platform,
        }
    return rows, {
        "status": "ok" if by_platform else "failed",
        "rows": len(rows),
        "flashes_read": {
            platform: len(flashes)
            for platform, flashes in by_platform.items()
        },
        "files_read": {
            platform: len(keys)
            for platform, keys in source_files.items()
        },
        "errors": errors,
        "source": "NOAA GOES GLM level 2 LCFA",
        "measurement": "flash_coordinates",
    }


def haversine_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    radius = 6371.0088
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    value = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(value)))


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(
                json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
            )


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def carry_forward(
    previous: dict[str, Any],
    rows: dict[str, dict[str, Any]],
    *,
    now: datetime,
    max_age_minutes: float,
) -> list[str]:
    carried: list[str] = []
    for icao, old in (previous.get("rows") or {}).items():
        current = rows.get(icao)
        if current is None:
            continue
        copied: list[str] = []
        for prefix in ("radar", "lightning", "satellite_precipitation"):
            observed_key = f"{prefix}_observed_at_utc"
            if current.get(observed_key) or not old.get(observed_key):
                continue
            observed = parse_time(str(old.get(observed_key) or ""))
            if not observed:
                continue
            age = (now - observed).total_seconds() / 60.0
            if age < 0.0 or age > max_age_minutes:
                continue
            for key, value in old.items():
                if key.startswith(prefix + "_"):
                    current[key] = value
            current[f"{prefix}_carried_forward_after_source_error"] = True
            current[f"{prefix}_carried_forward_age_minutes"] = round(
                age,
                3,
            )
            copied.append(prefix)
        if copied:
            carried.append(f"{icao}:{','.join(copied)}")
    return carried


def run(args: argparse.Namespace) -> dict[str, Any]:
    now = utc_now()
    stations = load_stations(args.station_source)
    previous = load_json(args.output, {})
    rows: dict[str, dict[str, Any]] = {
        icao: {
            "icao": icao,
            "city": station.get("city") or station.get("name") or icao,
            "lat": station["lat"],
            "lon": station["lon"],
            "source_cutoff_utc": "",
            "lightning_coordinates_available": False,
            "lightning_coverage_reason": "no_open_mapper_for_region",
        }
        for icao, station in stations.items()
    }
    sources: dict[str, Any] = {}

    try:
        radar_rows, sources["radar"] = fetch_radar_rows(
            stations,
            now=now,
            timeout=args.timeout,
            radius_km=args.radar_radius_km,
            zoom=args.radar_zoom,
        )
        for icao, values in radar_rows.items():
            rows[icao].update(values)
    except Exception as error:
        sources["radar"] = {
            "status": "failed",
            "error": f"{type(error).__name__}: {error}",
        }

    try:
        precipitation_rows, sources["satellite_precipitation"] = (
            fetch_eumetsat_satellite_precipitation(
                stations,
                now=now,
                timeout=args.timeout,
                width=args.eumetsat_width,
                height=args.eumetsat_height,
                radius_km=args.satellite_precipitation_radius_km,
            )
        )
        for icao, values in precipitation_rows.items():
            rows[icao].update(values)
    except Exception as error:
        sources["satellite_precipitation"] = {
            "status": "failed",
            "error": f"{type(error).__name__}: {error}",
        }

    try:
        mtg_rows, sources["eumetsat_lightning"] = fetch_eumetsat_lightning(
            stations,
            now=now,
            timeout=args.timeout,
            width=args.eumetsat_width,
            height=args.eumetsat_height,
            radius_km=args.lightning_radius_km,
        )
        for icao, values in mtg_rows.items():
            rows[icao].update(values)
            rows[icao]["lightning_coverage_reason"] = (
                "mtg_lightning_imager"
            )
    except Exception as error:
        sources["eumetsat_lightning"] = {
            "status": "failed",
            "error": f"{type(error).__name__}: {error}",
        }

    try:
        goes_rows, sources["noaa_lightning"] = fetch_goes_flashes(
            stations,
            now=now,
            timeout=args.timeout,
            radius_km=args.lightning_radius_km,
            max_files=args.goes_files_per_platform,
        )
        for icao, values in goes_rows.items():
            rows[icao].update(values)
            rows[icao]["lightning_coverage_reason"] = "goes_glm"
    except Exception as error:
        sources["noaa_lightning"] = {
            "status": "failed",
            "error": f"{type(error).__name__}: {error}",
        }

    completed_at = utc_now()
    for row in rows.values():
        row["source_cutoff_utc"] = iso(completed_at)
    carried = carry_forward(
        previous,
        rows,
        now=now,
        max_age_minutes=args.max_carry_age_minutes,
    )
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": iso(completed_at),
        "rows": rows,
        "coverage": {
            "configured_stations": len(stations),
            "latest_rows": len(rows),
            "radar_rows": sum(
                row.get("radar_observed_at_utc") is not None
                for row in rows.values()
            ),
            "radar_echo_nearby": sum(
                bool(row.get("radar_echo_present"))
                for row in rows.values()
            ),
            "satellite_precipitation_rows": sum(
                bool(
                    row.get(
                        "satellite_precipitation_coverage_available"
                    )
                )
                for row in rows.values()
            ),
            "satellite_precipitation_nearby": sum(
                bool(row.get("satellite_precipitation_nearby_present"))
                for row in rows.values()
            ),
            "lightning_coordinate_rows": sum(
                bool(row.get("lightning_coordinates_available"))
                for row in rows.values()
            ),
            "lightning_activity_nearby": sum(
                bool(row.get("lightning_activity_nearby"))
                for row in rows.values()
            ),
            "lightning_without_coordinate_coverage": sorted(
                icao
                for icao, row in rows.items()
                if not row.get("lightning_coordinates_available")
            ),
            "carried_forward_after_source_error": carried,
        },
        "sources": sources,
        "decision": "collect_storm_context_only",
        "safety": SAFETY,
    }
    atomic_json(args.output, payload)
    append_jsonl(
        args.journal,
        [
            {
                "schema_version": SCHEMA,
                "recorded_at_utc": iso(now),
                **row,
                "safety": SAFETY,
            }
            for row in rows.values()
        ],
    )
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--station-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--radar-radius-km", type=float, default=30.0)
    parser.add_argument(
        "--satellite-precipitation-radius-km",
        type=float,
        default=75.0,
    )
    parser.add_argument("--lightning-radius-km", type=float, default=50.0)
    parser.add_argument("--radar-zoom", type=int, default=7)
    parser.add_argument("--eumetsat-width", type=int, default=1200)
    parser.add_argument("--eumetsat-height", type=int, default=1200)
    parser.add_argument("--goes-files-per-platform", type=int, default=30)
    parser.add_argument("--max-carry-age-minutes", type=float, default=30.0)
    parser.add_argument("--full-output", action="store_true")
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
