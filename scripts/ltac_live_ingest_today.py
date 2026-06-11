"""Today-view validation helpers for LTAC live ingest.

These helpers validate canonical observations for the target local day. They do
not publish files, quarantine data, fetch sources, or write runtime logs.
"""

from __future__ import annotations

from datetime import date
from typing import Dict, List

import pandas as pd


TODAY_REQUIRED_FIELDS = [
    "timestamp_utc",
    "timestamp_local",
    "date_local",
    "air_temperature_c",
    "dew_point_c",
    "pressure_reference_hpa",
    "wind_speed_kt",
    "visibility_km",
]


def build_today_view(canonical: pd.DataFrame, target_local_day: date) -> pd.DataFrame:
    ordered = canonical.copy()
    ordered["timestamp_local"] = pd.to_datetime(ordered["timestamp_local"], errors="coerce")
    today = ordered[ordered["timestamp_local"].dt.date == target_local_day].copy()
    return today.sort_values("timestamp_local").reset_index(drop=True)


def validate_today_observations(canonical: pd.DataFrame, target_local_day: date) -> Dict[str, object]:
    if canonical.empty:
        return {
            "status": "no_live_data_today",
            "target_local_day": target_local_day.isoformat(),
            "today_rows": 0,
            "latest_obs_local": None,
            "latest_obs_date_local": None,
            "reasons": ["expected_row_count_zero"],
            "quarantine_mode": True,
            "validation_checks": {
                "expected_row_count_gt_zero": False,
                "latest_obs_date_equals_today": False,
                "no_accidental_carryover_from_yesterday": True,
                "required_fields_present": False,
            },
        }

    ordered = canonical.copy()
    ordered["timestamp_local"] = pd.to_datetime(ordered["timestamp_local"], errors="coerce")
    if "date_local" in ordered.columns:
        ordered["date_local"] = pd.to_datetime(ordered["date_local"], errors="coerce").dt.date
    else:
        ordered["date_local"] = ordered["timestamp_local"].dt.date
    ordered = ordered.dropna(subset=["timestamp_local"]).sort_values("timestamp_local")
    if ordered.empty:
        return {
            "status": "no_live_data_today",
            "target_local_day": target_local_day.isoformat(),
            "today_rows": 0,
            "latest_obs_local": None,
            "latest_obs_date_local": None,
            "reasons": ["no_valid_timestamp_rows"],
            "quarantine_mode": True,
            "validation_checks": {
                "expected_row_count_gt_zero": False,
                "latest_obs_date_equals_today": False,
                "no_accidental_carryover_from_yesterday": True,
                "required_fields_present": False,
            },
        }

    latest_obs = pd.Timestamp(ordered["timestamp_local"].max())
    latest_obs_date = latest_obs.date()
    today = ordered[ordered["timestamp_local"].dt.date == target_local_day].copy()
    today_rows = int(len(today))
    missing_required_columns = [col for col in TODAY_REQUIRED_FIELDS if col not in ordered.columns]
    latest_today_row = today.iloc[-1] if today_rows > 0 else None
    missing_required_values: List[str] = []
    if latest_today_row is not None and not missing_required_columns:
        missing_required_values = [
            col for col in TODAY_REQUIRED_FIELDS if pd.isna(latest_today_row[col])
        ]
    carryover_rows = 0
    if today_rows > 0 and "date_local" in today.columns:
        carryover_rows = int((today["date_local"] != target_local_day).sum())

    validation_checks = {
        "expected_row_count_gt_zero": today_rows > 0,
        "latest_obs_date_equals_today": latest_obs_date == target_local_day,
        "no_accidental_carryover_from_yesterday": carryover_rows == 0,
        "required_fields_present": not missing_required_columns and not missing_required_values,
    }
    reasons: List[str] = []

    if latest_obs_date < target_local_day:
        status = "stale_today_data"
        reasons.append("latest_obs_date_before_today")
    elif today_rows <= 0:
        status = "no_live_data_today"
        reasons.append("expected_row_count_zero")
    elif latest_obs_date != target_local_day:
        status = "partial_today_data"
        reasons.append("latest_obs_date_not_equal_today")
    else:
        if missing_required_columns:
            reasons.append(f"missing_required_columns:{','.join(missing_required_columns)}")
        if missing_required_values:
            reasons.append(f"missing_required_fields_on_latest_today_row:{','.join(missing_required_values)}")
        if carryover_rows > 0:
            reasons.append(f"accidental_carryover_rows:{carryover_rows}")
        status = "partial_today_data" if reasons else "fresh_today_data"
    return {
        "status": status,
        "target_local_day": target_local_day.isoformat(),
        "today_rows": today_rows,
        "latest_obs_local": latest_obs.isoformat(),
        "latest_obs_date_local": latest_obs_date.isoformat(),
        "reasons": reasons,
        "quarantine_mode": status != "fresh_today_data",
        "validation_checks": validation_checks,
        "missing_required_columns": missing_required_columns,
        "missing_required_values": missing_required_values,
        "carryover_rows": carryover_rows,
    }
