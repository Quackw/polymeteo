#!/usr/bin/env python3
"""
Materialize expected LTAC raw/interim contract files from the existing source-of-truth
datasets already present in the workspace.
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from astral import LocationInfo
from astral.sun import sun
from zoneinfo import ZoneInfo

from scripts.ltac_runtime_paths import INTERIM_DIR, RAW_DIR, ensure_runtime_dirs


LOCAL_TZ = ZoneInfo("Europe/Istanbul")

OBS_SOURCE = ROOT / "data" / "ltac" / "processed" / "ltac_observations_clean.csv"
DAILY_SOURCE = ROOT / "data" / "ltac" / "analysis" / "ltac_daily_operational_features.csv"
RAW_NOAA_SOURCE = ROOT / "data" / "ltac" / "raw" / "ltac_noaa_global_hourly_2023-04-16_2026-04-15.json"
RAW_IEM_SOURCE = ROOT / "data" / "ltac" / "raw" / "ltac_iem_asos_2023-04-16_2026-04-15.csv"

NOAA_DIR = RAW_DIR / "noaa_isd"
IEM_DIR = RAW_DIR / "iem_metar"
SUN_DIR = RAW_DIR / "sunrise_sunset"
META_DIR = RAW_DIR / "metadata"


def ensure_dirs() -> None:
    ensure_runtime_dirs()
    for path in [NOAA_DIR, IEM_DIR, SUN_DIR, META_DIR]:
        path.mkdir(parents=True, exist_ok=True)


def materialize_yearly_noaa() -> None:
    payload = json.loads(RAW_NOAA_SOURCE.read_text(encoding="utf-8"))
    df = pd.json_normalize(payload)
    df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce", utc=True)
    for year in (2023, 2024, 2025):
        out = df[df["DATE"].dt.year == year].copy()
        out.to_csv(NOAA_DIR / f"ltac_{year}.csv", index=False)


def materialize_yearly_iem() -> None:
    df = pd.read_csv(RAW_IEM_SOURCE)
    df["valid"] = pd.to_datetime(df["valid"], errors="coerce")
    for year in (2023, 2024, 2025):
        out = df[df["valid"].dt.year == year].copy()
        out.to_csv(IEM_DIR / f"ltac_iem_{year}.csv", index=False)


def materialize_metadata_and_solar() -> None:
    obs = pd.read_csv(OBS_SOURCE)
    first = obs.iloc[0]
    metadata = {
        "station_id": "LTAC",
        "iata": "ESB",
        "name": str(first.get("station_name", "Ankara Esenboga International Airport")),
        "timezone": "Europe/Istanbul",
        "latitude": float(first["latitude"]),
        "longitude": float(first["longitude"]),
        "elevation_m": float(first["elevation_m"]),
        "source_note": "Materialized from canonical LTAC source-of-truth files.",
    }
    (META_DIR / "ltac_station_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    location = LocationInfo(
        name="LTAC",
        region="Turkey",
        timezone=LOCAL_TZ.key,
        latitude=metadata["latitude"],
        longitude=metadata["longitude"],
    )
    start_date = date(2023, 1, 1)
    end_date = date(2026, 12, 31)
    rows = []
    current = start_date
    while current <= end_date:
        solar = sun(location.observer, date=current, tzinfo=LOCAL_TZ)
        sunrise = pd.Timestamp(solar["sunrise"])
        sunset = pd.Timestamp(solar["sunset"])
        rows.append(
            {
                "date_local": current.isoformat(),
                "sunrise_local": sunrise.isoformat(),
                "sunset_local": sunset.isoformat(),
                "daylength_hours": round((sunset - sunrise).total_seconds() / 3600.0, 4),
            }
        )
        current += timedelta(days=1)
    pd.DataFrame(rows).to_csv(SUN_DIR / "ltac_sun_2023_2026.csv", index=False)


def materialize_interim() -> None:
    obs = pd.read_csv(OBS_SOURCE)
    daily = pd.read_csv(DAILY_SOURCE)

    base_cols = [
        "station",
        "source",
        "aux_source",
        "timestamp_utc",
        "air_temperature_c",
        "dew_point_c",
        "pressure_reference_hpa",
        "wind_direction_deg",
        "wind_speed_kt",
        "visibility_km",
        "raw_metar",
    ]
    merged = obs[[col for col in base_cols if col in obs.columns]].copy()
    merged.to_csv(INTERIM_DIR / "ltac_observations_merged.csv", index=False)

    qc = obs.copy()
    qc["qc_duplicate_flag"] = False
    qc["qc_missing_temp_flag"] = qc["air_temperature_c"].isna()
    qc["qc_missing_pressure_flag"] = qc["pressure_reference_hpa"].isna()
    qc.to_csv(INTERIM_DIR / "ltac_observations_qc.csv", index=False)

    localtime_cols = [
        "timestamp_utc",
        "timestamp_local",
        "date_local",
        "local_time",
        "month",
        "day_of_year",
        "hour_local",
    ]
    localtime = obs[[col for col in localtime_cols if col in obs.columns]].copy()
    localtime.to_csv(INTERIM_DIR / "ltac_observations_localtime.csv", index=False)

    enriched = obs.copy()
    enriched["daily_target_reference_rows"] = len(daily)
    enriched.to_csv(INTERIM_DIR / "ltac_observations_enriched.csv", index=False)


def materialize_expected_contract_inputs() -> None:
    ensure_dirs()
    materialize_yearly_noaa()
    materialize_yearly_iem()
    materialize_metadata_and_solar()
    materialize_interim()


def main() -> None:
    materialize_expected_contract_inputs()
    print("Materialized LTAC expected raw/interim contract inputs.")


if __name__ == "__main__":
    main()
