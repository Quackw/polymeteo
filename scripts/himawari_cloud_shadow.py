#!/usr/bin/env python3
"""Observe fast Himawari cloud changes around Asian market stations.

This collector is deliberately shadow-only.  It downloads one small JMA
regional image per covered region, samples all configured stations from that
shared image, and writes compact point-history artifacts.  It never grants
trade permission and never touches Telegram, risk, orders, or live settings.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from PIL import Image
except ModuleNotFoundError:  # pragma: no cover - reported cleanly at runtime
    Image = None

try:
    from scripts.aviation_weather_enrichment import load_stations
except ModuleNotFoundError:  # pragma: no cover - flat server deployment
    from aviation_weather_enrichment import load_stations


SCHEMA = "himawari_cloud_shadow_v1"
JMA_IMAGE_ROOT = (
    "https://www.data.jma.go.jp/mscweb/data/himawari/img"
)
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
    "trading_logic_changed": False,
}

# Guangzhou belongs to the permanent July control set but is not present in
# the main station table.  Keep it local to this observer so it cannot affect
# market selection or any trading path.
SHADOW_CONTROL_STATIONS = {
    "ZGGG": {
        "name": "Guangzhou / Baiyun 🇨🇳",
        "lat": 23.3924,
        "lon": 113.2990,
    },
}


@dataclass(frozen=True)
class Region:
    code: str
    west: float
    east: float
    north: float
    south: float

    def contains(self, lat: float, lon: float) -> bool:
        return self.west <= lon <= self.east and self.south <= lat <= self.north

    def edge_margin(self, lat: float, lon: float) -> float:
        return min(
            lon - self.west,
            self.east - lon,
            self.north - lat,
            lat - self.south,
        )


REGIONS = (
    Region("jpn", 115.0, 155.0, 48.0, 22.0),
    Region("ca1", 70.0, 120.0, 55.0, 25.0),
    Region("se1", 80.0, 115.0, 30.0, 0.0),
    Region("se2", 105.0, 140.0, 30.0, 0.0),
    Region("se3", 90.0, 145.0, 10.0, -15.0),
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def select_region(lat: float, lon: float) -> Region | None:
    candidates = [region for region in REGIONS if region.contains(lat, lon)]
    if not candidates:
        return None
    return max(candidates, key=lambda region: region.edge_margin(lat, lon))


def candidate_slots(now: datetime, count: int = 4) -> list[str]:
    rounded = now.replace(
        minute=(now.minute // 10) * 10,
        second=0,
        microsecond=0,
    )
    return [
        (rounded - timedelta(minutes=10 * offset)).strftime("%H%M")
        for offset in range(count)
    ]


def observed_time_from_headers(slot: str, last_modified: datetime) -> datetime:
    """Map JMA's file slot to the displayed scan-end time.

    The file named ``0350`` is the image ending at 04:00 UTC.  Pick the date
    closest to the HTTP Last-Modified timestamp so midnight is handled safely.
    """
    hour = int(slot[:2])
    minute = int(slot[2:])
    base = last_modified.astimezone(timezone.utc)
    candidates = []
    for day_offset in (-1, 0, 1):
        candidate = (
            base.replace(
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            + timedelta(days=day_offset, minutes=10)
        )
        candidates.append(candidate)
    return min(
        candidates,
        key=lambda value: abs((base - value).total_seconds()),
    )


def fetch_latest_region(
    region: Region,
    *,
    now: datetime,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, Any]:
    attempts: list[str] = []
    for slot in candidate_slots(now):
        url = (
            f"{JMA_IMAGE_ROOT}/{region.code}/"
            f"{region.code}_b03_{slot}.jpg"
        )
        attempts.append(url)
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Polymeteo-Himawari-Shadow/1.0"},
        )
        try:
            with opener(request, timeout=timeout) as response:
                data = response.read()
                modified_text = response.headers.get("Last-Modified")
        except (OSError, urllib.error.HTTPError, urllib.error.URLError):
            continue
        if not data or not modified_text:
            continue
        try:
            modified = parsedate_to_datetime(modified_text)
        except (TypeError, ValueError):
            continue
        if modified.tzinfo is None:
            modified = modified.replace(tzinfo=timezone.utc)
        observed = observed_time_from_headers(slot, modified)
        age_minutes = (now - observed).total_seconds() / 60.0
        if -2.0 <= age_minutes <= 35.0:
            return {
                "region": region.code,
                "slot": slot,
                "url": url,
                "data": data,
                "last_modified_utc": iso(modified),
                "observed_at_utc": iso(observed),
                "source_age_minutes": round(max(0.0, age_minutes), 3),
                "sha256": hashlib.sha256(data).hexdigest(),
                "attempts": attempts,
            }
    raise RuntimeError(
        f"no current JMA image for {region.code}; attempted {len(attempts)} slots"
    )


def station_pixel(
    region: Region,
    *,
    width: int,
    height: int,
    lat: float,
    lon: float,
) -> tuple[int, int]:
    x = round((lon - region.west) / (region.east - region.west) * (width - 1))
    y = round((region.north - lat) / (region.north - region.south) * (height - 1))
    return (
        max(0, min(width - 1, x)),
        max(0, min(height - 1, y)),
    )


def analyze_patch(
    image: Any,
    *,
    center_x: int,
    center_y: int,
    radius: int,
) -> dict[str, Any]:
    left = max(0, center_x - radius)
    top = max(0, center_y - radius)
    right = min(image.width, center_x + radius + 1)
    bottom = min(image.height, center_y + radius + 1)
    crop = image.crop((left, top, right, bottom)).convert("RGB")
    luminance: list[float] = []
    masked_overlay = 0
    pixel_data = (
        crop.get_flattened_data()
        if hasattr(crop, "get_flattened_data")
        else crop.getdata()
    )
    for red, green, blue in pixel_data:
        is_green_overlay = green >= red + 35 and green >= blue + 20
        if is_green_overlay:
            masked_overlay += 1
            continue
        luminance.append(0.2126 * red + 0.7152 * green + 0.0722 * blue)
    if not luminance:
        raise ValueError("station patch contains no usable satellite pixels")
    bright = sum(value >= 105.0 for value in luminance)
    very_bright = sum(value >= 165.0 for value in luminance)
    ordered = sorted(luminance)
    percentile_75 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.75))]
    return {
        "patch_bounds_px": [left, top, right, bottom],
        "valid_pixels": len(luminance),
        "masked_overlay_pixels": masked_overlay,
        "mean_brightness_pct": round(
            sum(luminance) / len(luminance) / 255.0 * 100.0,
            3,
        ),
        "p75_brightness_pct": round(percentile_75 / 255.0 * 100.0, 3),
        "bright_cloud_proxy_pct": round(bright / len(luminance) * 100.0, 3),
        "very_bright_cloud_proxy_pct": round(
            very_bright / len(luminance) * 100.0,
            3,
        ),
        "crop": crop,
    }


def solar_elevation_deg(moment: datetime, lat: float, lon: float) -> float:
    """Small dependency-free solar elevation approximation."""
    utc = moment.astimezone(timezone.utc)
    day = utc.timetuple().tm_yday
    fractional_hour = utc.hour + utc.minute / 60.0 + utc.second / 3600.0
    gamma = 2.0 * math.pi / 365.0 * (
        day - 1 + (fractional_hour - 12.0) / 24.0
    )
    equation_minutes = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )
    solar_minutes = fractional_hour * 60.0 + equation_minutes + 4.0 * lon
    hour_angle = math.radians(solar_minutes / 4.0 - 180.0)
    latitude = math.radians(lat)
    cosine_zenith = (
        math.sin(latitude) * math.sin(declination)
        + math.cos(latitude) * math.cos(declination) * math.cos(hour_angle)
    )
    cosine_zenith = max(-1.0, min(1.0, cosine_zenith))
    return round(90.0 - math.degrees(math.acos(cosine_zenith)), 3)


def previous_sample(
    samples: list[dict[str, Any]],
    *,
    observed_at: datetime,
    target_minutes: float = 20.0,
) -> dict[str, Any] | None:
    candidates = []
    for row in samples:
        try:
            at = datetime.fromisoformat(
                str(row.get("observed_at_utc") or "").replace("Z", "+00:00")
            )
        except ValueError:
            continue
        elapsed = (observed_at - at).total_seconds() / 60.0
        if 10.0 <= elapsed <= 40.0:
            candidates.append((abs(elapsed - target_minutes), row))
    return min(candidates, default=(None, None), key=lambda item: item[0])[1]


def classify_change(
    current: float,
    previous: float | None,
    *,
    solar_elevation: float,
    source_age_minutes: float,
) -> tuple[str, float | None]:
    if previous is None:
        return "BASELINE_PENDING", None
    change = current - previous
    if solar_elevation < 10.0:
        return "LOW_SUN_CONTEXT_ONLY", round(change, 3)
    if source_age_minutes > 15.0:
        return "STALE_CONTEXT_ONLY", round(change, 3)
    if change <= -25.0:
        return "RAPID_CLEARING", round(change, 3)
    if change <= -15.0:
        return "CLEARING", round(change, 3)
    if change >= 20.0:
        return "CLOUD_BUILDING", round(change, 3)
    return "STABLE_OR_MIXED", round(change, 3)


def run(
    args: argparse.Namespace,
    *,
    now: datetime | None = None,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> dict[str, Any]:
    if now is None and getattr(args, "at_utc", None):
        now = datetime.fromisoformat(
            str(args.at_utc).replace("Z", "+00:00")
        ).astimezone(timezone.utc)
    now = now or utc_now()
    stations = load_stations(args.station_source)
    for icao, station in SHADOW_CONTROL_STATIONS.items():
        stations.setdefault(icao, station)
    state = load_json(
        args.state,
        {
            "schema_version": SCHEMA,
            "station_history": {},
            "seen_observations": [],
            "safety": SAFETY,
        },
    )
    seen = set(state.get("seen_observations") or [])
    histories = dict(state.get("station_history") or {})
    by_region: dict[str, list[tuple[str, dict[str, Any], Region]]] = {}
    unsupported: list[str] = []
    for icao, station in stations.items():
        try:
            lat = float(station["lat"])
            lon = float(station["lon"])
        except (KeyError, TypeError, ValueError):
            unsupported.append(icao)
            continue
        region = select_region(lat, lon)
        if region is None:
            unsupported.append(icao)
            continue
        by_region.setdefault(region.code, []).append((icao, station, region))

    rows: dict[str, dict[str, Any]] = {}
    journal_rows: list[dict[str, Any]] = []
    region_status: dict[str, Any] = {}
    for region_code, station_rows in sorted(by_region.items()):
        region = station_rows[0][2]
        try:
            image_row = fetch_latest_region(
                region,
                now=now,
                timeout=args.timeout,
                opener=opener,
            )
            if Image is None:
                raise RuntimeError(
                    "Pillow is required for Himawari JPEG point sampling"
                )
            image = Image.open(io.BytesIO(image_row["data"])).convert("RGB")
        except Exception as exc:
            region_status[region_code] = {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}",
            }
            continue
        observed_at = datetime.fromisoformat(image_row["observed_at_utc"])
        cache_path = args.image_cache_dir / f"{region_code}_latest.jpg"
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = cache_path.with_suffix(".jpg.tmp")
        temporary.write_bytes(image_row["data"])
        os.replace(temporary, cache_path)
        region_status[region_code] = {
            key: value
            for key, value in image_row.items()
            if key not in {"data", "attempts"}
        }
        region_status[region_code]["status"] = "ok"
        region_status[region_code]["image_size_px"] = [
            image.width,
            image.height,
        ]

        for icao, station, _ in station_rows:
            lat = float(station["lat"])
            lon = float(station["lon"])
            x, y = station_pixel(
                region,
                width=image.width,
                height=image.height,
                lat=lat,
                lon=lon,
            )
            metrics = analyze_patch(
                image,
                center_x=x,
                center_y=y,
                radius=args.patch_radius_px,
            )
            solar = solar_elevation_deg(observed_at, lat, lon)
            history = list(histories.get(icao) or [])
            prior = previous_sample(history, observed_at=observed_at)
            prior_proxy = (
                float(prior["bright_cloud_proxy_pct"])
                if prior and prior.get("bright_cloud_proxy_pct") is not None
                else None
            )
            signal, change = classify_change(
                metrics["bright_cloud_proxy_pct"],
                prior_proxy,
                solar_elevation=solar,
                source_age_minutes=image_row["source_age_minutes"],
            )
            observation_key = f"{region_code}|{image_row['observed_at_utc']}|{icao}"
            patch_dir = (
                args.patch_dir
                / observed_at.strftime("%Y%m%dT%H%MZ")
            )
            patch_path = patch_dir / f"{icao}.png"
            if observation_key not in seen:
                patch_dir.mkdir(parents=True, exist_ok=True)
                metrics["crop"].save(patch_path, format="PNG", optimize=True)
            row = {
                "schema_version": SCHEMA,
                "generated_at_utc": iso(now),
                "observed_at_utc": image_row["observed_at_utc"],
                "source_cutoff_utc": iso(now),
                "source_age_minutes": image_row["source_age_minutes"],
                "source": "JMA Himawari-9 Band 3 regional image",
                "source_url": image_row["url"],
                "source_sha256": image_row["sha256"],
                "measurement_channel": "visible",
                "region": region_code,
                "icao": icao,
                "city": station.get("name") or station.get("city") or icao,
                "lat": lat,
                "lon": lon,
                "station_pixel": [x, y],
                "patch_radius_px": args.patch_radius_px,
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
                            "bright_cloud_proxy_pct",
                            "mean_brightness_pct",
                            "solar_elevation_deg",
                            "cloud_change_signal",
                        )
                    }
                )
                histories[icao] = history[-18:]
            metrics.pop("crop", None)

    append_jsonl(args.journal, journal_rows)
    state.update(
        {
            "updated_at_utc": iso(now),
            "station_history": histories,
            "seen_observations": list(seen)[-10000:],
            "safety": SAFETY,
        }
    )
    write_json(args.state, state)
    fresh_rows = sum(
        float(row.get("source_age_minutes") or 999) <= 15.0
        for row in rows.values()
    )
    signal_counts: dict[str, int] = {}
    for row in rows.values():
        signal = str(row.get("cloud_change_signal") or "UNKNOWN")
        signal_counts[signal] = signal_counts.get(signal, 0) + 1
    payload = {
        "schema_version": SCHEMA,
        "generated_at_utc": iso(now),
        "rows": rows,
        "coverage": {
            "configured_stations": len(stations),
            "supported_stations": sum(len(group) for group in by_region.values()),
            "latest_rows": len(rows),
            "fresh_within_15m": fresh_rows,
            "new_observations": len(journal_rows),
            "unsupported_stations": sorted(unsupported),
            "signal_counts": signal_counts,
        },
        "regions": region_status,
        "decision": "collect_cloud_change_evidence",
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
    parser.add_argument("--image-cache-dir", type=Path, required=True)
    parser.add_argument("--patch-dir", type=Path, required=True)
    parser.add_argument("--patch-radius-px", type=int, default=10)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument(
        "--at-utc",
        help="Controlled replay cutoff (ISO-8601); omitted in normal operation",
    )
    return parser.parse_args()


if __name__ == "__main__":
    print(
        json.dumps(
            run(parse_args()),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )
