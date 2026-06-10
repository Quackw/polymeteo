from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from legacy.paris_tmin_market.io_format import _safe_float


PARIS_TZ = ZoneInfo("Europe/Paris")


@dataclass(frozen=True)
class AsosObservation:
    station: str
    timestamp_utc: datetime
    timestamp_local: datetime
    temperature_c: Optional[float]
    dew_point_c: Optional[float]
    humidity_pct: Optional[float]
    wind_dir_deg: Optional[float]
    wind_speed_kt: Optional[float]
    wind_speed_mps: Optional[float]
    pressure_hpa: Optional[float]
    visibility_km: Optional[float]
    cloud_code: str
    cloud_cover_pct: Optional[float]


def load_iem_asos_csv(path: Path) -> List[AsosObservation]:
    observations: List[AsosObservation] = []
    if not path.exists() or path.stat().st_size == 0:
        return observations
    try:
        handle = path.open("r", encoding="utf-8", newline="")
    except OSError:
        return observations
    with handle:
        sample = handle.read(128)
        handle.seek(0)
        if sample.lower().startswith("too many requests"):
            return observations
        for row in csv.DictReader(handle):
            station = str(row.get("station") or "").strip().upper()
            valid = str(row.get("valid") or "").strip()
            if not station or not valid:
                continue
            try:
                timestamp_utc = datetime.strptime(valid, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            tmpf = _safe_float(row.get("tmpf"))
            dwpf = _safe_float(row.get("dwpf"))
            sknt = _safe_float(row.get("sknt"))
            cloud_code = _first_cloud_code(row)
            observations.append(
                AsosObservation(
                    station=station,
                    timestamp_utc=timestamp_utc,
                    timestamp_local=timestamp_utc.astimezone(PARIS_TZ),
                    temperature_c=_f_to_c(tmpf),
                    dew_point_c=_f_to_c(dwpf),
                    humidity_pct=_safe_float(row.get("relh")),
                    wind_dir_deg=_safe_float(row.get("drct")),
                    wind_speed_kt=sknt,
                    wind_speed_mps=None if sknt is None else round(sknt * 0.514444, 3),
                    pressure_hpa=_safe_float(row.get("mslp")),
                    visibility_km=_miles_to_km(_safe_float(row.get("vsby"))),
                    cloud_code=cloud_code,
                    cloud_cover_pct=cloud_cover_from_code(cloud_code),
                )
            )
    observations.sort(key=lambda item: item.timestamp_utc)
    return observations


def cloud_cover_from_code(code: str) -> Optional[float]:
    code = str(code or "").strip().upper()
    if code in {"", "M"}:
        return None
    if code in {"CLR", "SKC", "NSC", "NCD"}:
        return 0.0
    if code == "FEW":
        return 20.0
    if code == "SCT":
        return 45.0
    if code == "BKN":
        return 75.0
    if code == "OVC":
        return 100.0
    if code in {"VV", "X"}:
        return 100.0
    return None


def _first_cloud_code(row: Dict[str, Any]) -> str:
    for key in ("skyc1", "skyc2", "skyc3"):
        value = str(row.get(key) or "").strip().upper()
        if value and value != "M":
            return value
    return ""


def _f_to_c(value_f: Optional[float]) -> Optional[float]:
    if value_f is None:
        return None
    return round((value_f - 32.0) * 5.0 / 9.0, 2)


def _miles_to_km(value_miles: Optional[float]) -> Optional[float]:
    if value_miles is None:
        return None
    return round(value_miles * 1.609344, 2)

