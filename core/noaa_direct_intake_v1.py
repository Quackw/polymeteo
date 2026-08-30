"""Pure NOAA/AviationWeather projection helpers for Server68 direct intake.

The module deliberately contains no model, market, paper or transport code.
It turns one public AviationWeather METAR row into the same bounded source
observation shape used by the executor fast check and exposes stable clocks
needed by the immutable receipt writer.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import re
from typing import Any, Mapping

from core.all_city_source_fast_check_v1 import canonical_noaa_raw


def utc_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _cloud_category(raw: str, sky: list[str], cavok: bool) -> str:
    if cavok or " NCD " in f" {raw} " or " NSC " in f" {raw} ":
        return "CLR"
    prefixes = [str(item or "")[:3] for item in sky]
    for value in ("OVC", "BKN", "SCT", "FEW"):
        if value in prefixes:
            return value
    return "CLR" if not prefixes else prefixes[0]


def _weather_description(category: str, phenomena: list[str]) -> str:
    text = " ".join(phenomena)
    if "RA" in text:
        label = "Небольшой дождь" if "-" in text else "Дождь"
        return f"{label}, облачно" if category in {"BKN", "OVC"} else label
    if category in {"BKN", "OVC"}:
        return "Облачно, без осадков"
    if category == "SCT":
        return "Переменная облачность, без осадков"
    if category in {"FEW", "CLR"}:
        return "Ясно, хорошая видимость"
    return "Без существенных явлений"


def metar_bulletin_time(raw: str, reference_utc: datetime) -> datetime | None:
    """Resolve the signed DDHHMMZ group nearest to the receipt clock."""

    match = re.search(r"(?:^|\s)(\d{2})(\d{2})(\d{2})Z(?:\s|$)", raw)
    if not match:
        return None
    day, hour, minute = (int(value) for value in match.groups())
    candidates: list[datetime] = []
    for delta in range(-31, 32):
        candidate_date = (reference_utc + timedelta(days=delta)).date()
        if candidate_date.day == day:
            candidates.append(datetime(
                candidate_date.year, candidate_date.month, candidate_date.day,
                hour, minute, tzinfo=timezone.utc,
            ))
    if not candidates:
        return None
    return min(candidates, key=lambda value: abs(value - reference_utc))


def project_awc_metar(
    station: str, row: Mapping[str, Any], *, received_at_utc: datetime,
) -> dict[str, Any] | None:
    """Project one AWC row without inventing an observation or timestamp."""

    station = str(station or "").upper()
    if str(row.get("icaoId") or "").upper() != station:
        return None
    raw = canonical_noaa_raw(row.get("rawOb") or row.get("raw"))
    projected_time = utc_time(row.get("reportTime"))
    observed = metar_bulletin_time(raw, received_at_utc)
    observed = observed or projected_time
    if not raw or observed is None or observed > received_at_utc:
        return None

    payload: dict[str, Any] = {
        "raw": raw,
        "icao": station,
        "time_utc": observed.strftime("%H:%MZ"),
        "obs_dt": observed.isoformat(),
        "temp_c": None,
        "temp_c_precise": None,
        "dewpoint_c": None,
        "dewpoint_c_precise": None,
        "wind_dir": None,
        "wind_kt": None,
        "wind_gust": None,
        "qnh_hpa": None,
        "sky": [],
        "phenomena": [],
        "cavok": "CAVOK" in raw,
        "visibility_m": None,
        "source": "AviationWeather batch / NOAA",
        "obs_age_min": max(0, int((received_at_utc - observed).total_seconds() / 60)),
    }

    token = re.search(r"\b(M?)(\d{2})/(M?)(\d{2})\b", raw)
    if token:
        payload["temp_dewpoint_token"] = token.group(0)
        payload["temp_c"] = (-1 if token.group(1) == "M" else 1) * int(token.group(2))
        payload["dewpoint_c"] = (-1 if token.group(3) == "M" else 1) * int(token.group(4))
    precise = re.search(r"T([01])(\d{3})([01])(\d{3})", raw)
    if precise:
        payload["temp_c_precise"] = (-1 if precise.group(1) == "1" else 1) * int(precise.group(2)) / 10
        payload["dewpoint_c_precise"] = (-1 if precise.group(3) == "1" else 1) * int(precise.group(4)) / 10

    awc_temp = _number(row.get("temp"))
    awc_dewp = _number(row.get("dewp"))
    if awc_temp is not None:
        payload["temp_c_precise"] = awc_temp
        payload["temp_c"] = round(awc_temp)
    if awc_dewp is not None:
        payload["dewpoint_c_precise"] = awc_dewp
        payload["dewpoint_c"] = round(awc_dewp)
    if payload["temp_c_precise"] is None and payload["temp_c"] is None:
        return None

    wind = re.search(r"\b(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)\b", raw)
    if wind:
        payload["wind_dir"] = wind.group(1)
        speed = int(wind.group(2))
        gust = int(wind.group(4)) if wind.group(4) else None
        if wind.group(5) == "MPS":
            speed = round(speed * 1.944)
            gust = round(gust * 1.944) if gust else None
        payload["wind_kt"] = speed
        payload["wind_gust"] = gust
    visibility = re.search(r"(?<=\s)(\d{4})(?=\s)", raw)
    if visibility and not payload["cavok"]:
        value = int(visibility.group(1))
        payload["visibility_m"] = value if value != 9999 else None
    qnh = re.search(r"Q(\d{4})", raw)
    if qnh:
        payload["qnh_hpa"] = int(qnh.group(1))
    payload["sky"] = [
        f"{kind}{height}"
        for kind, height in re.findall(r"(FEW|SCT|BKN|OVC)(\d{3})", raw)
    ]
    payload["phenomena"] = [
        "".join(value)
        for value in re.findall(
            r"(?<!\w)(-|\+)?(TSRA|SHRA|RA|SN|TS|BR|FG|DZ|SH)(?!\w)", raw
        )
    ]
    payload["dew_point"] = (
        payload["dewpoint_c_precise"]
        if payload["dewpoint_c_precise"] is not None
        else payload["dewpoint_c"]
    )
    payload["wind_speed_knots"] = payload["wind_kt"]
    category = _cloud_category(raw, payload["sky"], bool(payload["cavok"]))
    payload["cloud_cover_category"] = category
    payload["weather_description_ru"] = _weather_description(
        category, payload["phenomena"]
    )
    payload["_source_raw"] = raw
    return payload


def observed_temperature_c(payload: Mapping[str, Any]) -> float | None:
    precise = _number(payload.get("temp_c_precise"))
    return precise if precise is not None else _number(payload.get("temp_c"))
