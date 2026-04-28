#!/usr/bin/env python3
"""
Build LTAC operational actuals for validation, including 2026+ live archive dates.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
from zoneinfo import ZoneInfo

from scripts.ltac_runtime_paths import (
    ACTUALS_CLOSEOUT_PATH,
    FORECAST_LOG_PATH,
    LIVE_ARCHIVE_LOG_PATH,
    OPERATIONAL_ACTUALS_PATH,
    ensure_runtime_dirs,
)


LOCAL_TZ = ZoneInfo("Europe/Istanbul")
DAILY_TARGETS_PATH = ROOT / "data" / "processed" / "ltac_daily_targets.csv"
OPERATIONAL_PERIOD_START = pd.Timestamp("2026-01-01").date()


def load_historical_actuals() -> pd.DataFrame:
    if not DAILY_TARGETS_PATH.exists():
        return pd.DataFrame()
    daily = pd.read_csv(DAILY_TARGETS_PATH)
    daily["date_local"] = pd.to_datetime(daily["date_local"], errors="coerce").dt.date
    out = daily.rename(
        columns={
            "daily_tmax": "actual_tmax_c",
            "daily_tmin": "actual_tmin_c",
            "tmax_time_local": "actual_tmax_time_local",
            "tmin_time_local": "actual_tmin_time_local",
        }
    ).copy()
    out["actual_status"] = "final_historical"
    out["actual_source"] = "historical_daily_targets"
    out["obs_count"] = pd.to_numeric(out.get("obs_count"), errors="coerce")
    out["latest_obs_local"] = pd.NaT
    return out[
        [
            "date_local",
            "actual_tmax_c",
            "actual_tmin_c",
            "actual_tmax_time_local",
            "actual_tmin_time_local",
            "actual_status",
            "actual_source",
            "obs_count",
            "latest_obs_local",
        ]
    ]


def load_live_archive() -> pd.DataFrame:
    if not LIVE_ARCHIVE_LOG_PATH.exists():
        return pd.DataFrame()
    obs = pd.read_csv(LIVE_ARCHIVE_LOG_PATH)
    if obs.empty:
        return obs
    obs["timestamp_local"] = pd.to_datetime(obs["timestamp_local"], errors="coerce")
    if obs["timestamp_local"].dt.tz is None:
        obs["timestamp_local"] = obs["timestamp_local"].dt.tz_localize(LOCAL_TZ, nonexistent="NaT", ambiguous="NaT")
    else:
        obs["timestamp_local"] = obs["timestamp_local"].dt.tz_convert(LOCAL_TZ)
    obs["date_local"] = pd.to_datetime(obs["date_local"], errors="coerce").dt.date
    obs["air_temperature_c"] = pd.to_numeric(obs["air_temperature_c"], errors="coerce")
    return obs.dropna(subset=["timestamp_local", "date_local", "air_temperature_c"]).copy()


def finalize_live_actuals(obs: pd.DataFrame) -> pd.DataFrame:
    if obs.empty:
        return pd.DataFrame(
            columns=[
                "date_local",
                "actual_tmax_c",
                "actual_tmin_c",
                "actual_tmax_time_local",
                "actual_tmin_time_local",
                "actual_status",
                "actual_source",
                "obs_count",
                "latest_obs_local",
            ]
        )
    now_local = datetime.now(tz=LOCAL_TZ)
    rows: List[Dict[str, object]] = []
    for date_local, group in obs.groupby("date_local", sort=True):
        group = group.sort_values("timestamp_local")
        latest_obs = pd.Timestamp(group["timestamp_local"].max())
        last_hour = latest_obs.hour + latest_obs.minute / 60.0
        has_late_obs = last_hour >= 15.0
        status = "final_live_archive" if date_local < now_local.date() and has_late_obs else "pending_live_archive"
        tmax_idx = group["air_temperature_c"].idxmax()
        tmin_idx = group["air_temperature_c"].idxmin()
        rows.append(
            {
                "date_local": date_local,
                "actual_tmax_c": float(group.loc[tmax_idx, "air_temperature_c"]),
                "actual_tmin_c": float(group.loc[tmin_idx, "air_temperature_c"]),
                "actual_tmax_time_local": pd.Timestamp(group.loc[tmax_idx, "timestamp_local"]).strftime("%H:%M"),
                "actual_tmin_time_local": pd.Timestamp(group.loc[tmin_idx, "timestamp_local"]).strftime("%H:%M"),
                "actual_status": status,
                "actual_source": "live_archive_window",
                "obs_count": int(len(group)),
                "latest_obs_local": latest_obs.isoformat(),
            }
        )
    return pd.DataFrame(rows)


def build_operational_actuals() -> pd.DataFrame:
    historical = load_historical_actuals()
    live = finalize_live_actuals(load_live_archive())
    combined = pd.concat([historical, live], ignore_index=True, sort=False)
    if combined.empty:
        return combined
    combined["date_local"] = pd.to_datetime(combined["date_local"], errors="coerce").dt.date
    status_rank = {
        "pending_no_actual": 0,
        "pending_live_archive": 1,
        "final_live_archive": 2,
        "final_historical": 3,
    }
    combined["status_rank"] = combined["actual_status"].map(status_rank).fillna(0)
    combined = combined.sort_values(["date_local", "status_rank"]).drop_duplicates(subset=["date_local"], keep="last")
    if FORECAST_LOG_PATH.exists():
        forecasts = pd.read_csv(FORECAST_LOG_PATH)
        forecasts["forecast_date_local"] = pd.to_datetime(forecasts["forecast_date_local"], errors="coerce").dt.date
        pending_dates = sorted(set(forecasts["forecast_date_local"].dropna()) - set(combined["date_local"]))
        if pending_dates:
            pending_rows = pd.DataFrame(
                [
                    {
                        "date_local": date_local,
                        "actual_tmax_c": pd.NA,
                        "actual_tmin_c": pd.NA,
                        "actual_tmax_time_local": pd.NA,
                        "actual_tmin_time_local": pd.NA,
                        "actual_status": "pending_no_actual",
                        "actual_source": "pending",
                        "obs_count": pd.NA,
                        "latest_obs_local": pd.NA,
                    }
                    for date_local in pending_dates
                ]
            )
            combined = pd.concat([combined, pending_rows], ignore_index=True, sort=False)
    combined = combined.drop(columns=["status_rank"], errors="ignore").sort_values("date_local").reset_index(drop=True)
    return combined


def run_closeout() -> Dict[str, object]:
    ensure_runtime_dirs()
    actuals = build_operational_actuals()
    actuals.to_csv(OPERATIONAL_ACTUALS_PATH, index=False)
    finalized = actuals[actuals["actual_status"].astype(str).str.startswith("final")].copy()
    pending = actuals[actuals["actual_status"].astype(str).str.startswith("pending")].copy()

    lines = [
        "# LTAC Actuals Closeout",
        "",
        f"- As of local time: `{datetime.now(tz=LOCAL_TZ).strftime('%Y-%m-%d %H:%M %z')}`",
        f"- Finalized actual dates: `{len(finalized)}`",
        f"- Pending actual dates: `{len(pending)}`",
    ]
    if not finalized.empty:
        last = finalized.iloc[-1]
        lines.extend(
            [
                "",
                "## Latest Finalized Day",
                f"- Date: `{last['date_local']}`",
                f"- Actual Tmax: `{last['actual_tmax_c']}`°C at `{last['actual_tmax_time_local']}`",
                f"- Actual Tmin: `{last['actual_tmin_c']}`°C at `{last['actual_tmin_time_local']}`",
                f"- Source: `{last['actual_source']}`",
            ]
        )
    if not pending.empty:
        lines.extend(["", "## Pending Dates"])
        for row in pending.tail(10).itertuples():
            lines.append(f"- `{row.date_local}`: `{row.actual_status}`")
    ACTUALS_CLOSEOUT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "as_of_local": datetime.now(tz=LOCAL_TZ).isoformat(),
        "actual_rows": int(len(actuals)),
        "finalized_rows": int(len(finalized)),
        "pending_rows": int(len(pending)),
        "path": str(OPERATIONAL_ACTUALS_PATH),
    }


def main() -> None:
    payload = run_closeout()
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
