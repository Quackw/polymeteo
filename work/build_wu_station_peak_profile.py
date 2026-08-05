#!/usr/bin/env python3
"""Build a station-specific peak-time profile from WU history snapshots.

The builder is deliberately strict about station identity.  A file named for
ZGSZ is not accepted when the WU payload actually contains a nearby station
such as 45035/Lau Fau Shan.  Profiles produced after a historical decision are
forward evidence only; the causal replay auditor enforces that separately.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Iterable
from zoneinfo import ZoneInfo


DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def read_payload(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def percentile(values: list[int], quantile: float) -> int:
    ordered = sorted(values)
    position = (len(ordered) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    interpolated = ordered[lower] + (ordered[upper] - ordered[lower]) * (
        position - lower
    )
    return int(round(interpolated))


def source_bundle_sha256(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.name):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def build_profile(
    paths: list[Path],
    *,
    station: str,
    city: str,
    timezone_name: str,
    generated_at_utc: str,
    minimum_observations: int = 18,
    window_start_local: str = "08:00",
    window_end_local: str = "20:00",
) -> dict[str, Any]:
    station = station.upper()
    zone = ZoneInfo(timezone_name)
    start_minutes = int(window_start_local[:2]) * 60 + int(window_start_local[3:])
    end_minutes = int(window_end_local[:2]) * 60 + int(window_end_local[3:])
    accepted: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    correct_station_dates: list[str] = []

    for path in sorted(paths, key=lambda item: item.name):
        match = DATE_RE.search(path.name)
        if match is None:
            excluded.append({"file": path.name, "reason": "missing_local_date"})
            continue
        local_date = match.group(1)
        payload = read_payload(path)
        observations = payload.get("observations")
        if not isinstance(observations, list):
            excluded.append({"local_date": local_date, "reason": "invalid_payload"})
            continue

        identities = Counter(
            (
                str(row.get("obs_id") or row.get("key") or "").upper(),
                str(row.get("obs_name") or ""),
            )
            for row in observations
            if isinstance(row, dict)
        )
        station_rows = [
            row for row in observations
            if isinstance(row, dict)
            and str(row.get("obs_id") or row.get("key") or "").upper() == station
        ]
        if not station_rows:
            excluded.append({
                "local_date": local_date,
                "reason": "station_identity_mismatch",
                "observed_identities": [
                    {"station": key[0], "name": key[1], "count": count}
                    for key, count in identities.most_common()
                ],
            })
            continue

        correct_station_dates.append(local_date)
        local_rows: list[tuple[datetime, float]] = []
        for row in station_rows:
            try:
                valid = datetime.fromtimestamp(
                    int(row["valid_time_gmt"]), timezone.utc,
                ).astimezone(zone)
                temperature = float(row["temp"])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if valid.date().isoformat() == local_date:
                local_rows.append((valid, temperature))

        if len(local_rows) < minimum_observations:
            excluded.append({
                "local_date": local_date,
                "reason": "insufficient_station_observations",
                "observation_count": len(local_rows),
            })
            continue

        maximum = max(temperature for _valid, temperature in local_rows)
        first_peak = min(
            valid for valid, temperature in local_rows if temperature == maximum
        )
        peak_minutes = first_peak.hour * 60 + first_peak.minute
        if not start_minutes <= peak_minutes <= end_minutes:
            excluded.append({
                "local_date": local_date,
                "reason": "peak_outside_daytime_window",
                "peak_local": clock(peak_minutes),
                "daily_max_c": maximum,
            })
            continue
        accepted.append({
            "local_date": local_date,
            "observation_count": len(local_rows),
            "daily_max_c": maximum,
            "first_peak_local": clock(peak_minutes),
            "peak_minutes": peak_minutes,
        })

    if not accepted:
        raise ValueError(f"no accepted station days for {station}")

    minutes = [row["peak_minutes"] for row in accepted]
    observed_min = min(minutes)
    observed_max = max(minutes)
    source_dates = sorted(correct_station_dates)
    return {
        "station": station,
        "profile": {
            "city": city,
            "sample_count": len(accepted),
            "median_peak_local": clock(percentile(minutes, 0.5)),
            "observed_min_peak_local": clock(observed_min),
            "observed_median_peak_local": clock(percentile(minutes, 0.5)),
            "observed_max_peak_local": clock(observed_max),
            "observed_spread_minutes": observed_max - observed_min,
            "timing_variability": "high" if observed_max - observed_min > 180 else "moderate",
            "p10_local": clock(percentile(minutes, 0.1)),
            "p90_local": clock(percentile(minutes, 0.9)),
            "official_clean": True,
            "source_start_local_date": source_dates[0],
            "source_end_local_date": source_dates[-1],
            "profile_generated_at_utc": generated_at_utc,
            "profile_source": f"WU_daily_history:{station}",
            "profile_source_sha256": source_bundle_sha256(paths),
            "profile_rule": (
                "first_station_observation_of_daily_max_with_"
                f"{minimum_observations}_observations_and_"
                f"{window_start_local}_{window_end_local}_peak_window"
            ),
            "excluded_station_days": len(excluded),
        },
        "accepted_station_days": [
            {key: value for key, value in row.items() if key != "peak_minutes"}
            for row in accepted
        ],
        "excluded_station_days": excluded,
        "safety": {
            "shadow_only": True,
            "decision_influence": False,
            "orders_allowed": False,
            "telegram_allowed": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, action="append", required=True)
    parser.add_argument("--station", required=True)
    parser.add_argument("--city", required=True)
    parser.add_argument("--timezone", required=True)
    parser.add_argument("--generated-at-utc", default=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = build_profile(
        args.input,
        station=args.station,
        city=args.city,
        timezone_name=args.timezone,
        generated_at_utc=args.generated_at_utc,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "station": payload["station"],
        "sample_count": payload["profile"]["sample_count"],
        "excluded_station_days": payload["profile"]["excluded_station_days"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
