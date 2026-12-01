"""Consolidated airport live observation scoring, TAF/METAR summaries,
and Open-Meteo hourly/daily forecast extraction helpers.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


# ---------------------------------------------------------------------------
# Airport live trust & status
# ---------------------------------------------------------------------------


def compute_observation_trust_score(
    *,
    metar_age_min: Optional[int],
    consensus_info: Optional[Dict] = None,
    wu_temp: Optional[float] = None,
    metar_temp: Optional[float] = None,
    metar_has_temp: bool = True,
    metar_has_dewpoint: bool = True,
    metar_has_wind: bool = True,
) -> float:
    consensus = consensus_info or {}
    score = 1.0

    if not metar_has_temp:
        score -= 0.45
    if not metar_has_dewpoint:
        score -= 0.15
    if not metar_has_wind:
        score -= 0.10

    if metar_age_min is None:
        score -= 0.30
    elif metar_age_min <= 10:
        pass
    elif metar_age_min <= 20:
        score -= 0.12
    elif metar_age_min <= 35:
        score -= 0.28
    else:
        score -= 0.45

    status = consensus.get("status")
    if status == "confirmed":
        pass
    elif status == "soft_confirmed":
        score -= 0.05
    elif status == "mixed":
        score -= 0.20
    elif status in {"local_hotspot", "local_cool_bias"}:
        score -= 0.30
    elif status == "insufficient_data":
        score -= 0.12

    try:
        if wu_temp is not None and metar_temp is not None:
            delta = abs(float(wu_temp) - float(metar_temp))
            if delta >= 2.0:
                score -= 0.25
            elif delta >= 1.0:
                score -= 0.12
    except (TypeError, ValueError):
        score -= 0.05

    return max(0.0, min(1.0, round(score, 3)))


def summarize_airport_live_status(
    metar_age_min: Optional[int],
    temp_history: Optional[List],
    consensus_info: Optional[Dict] = None,
    wu_temp: Optional[float] = None,
    metar_temp: Optional[float] = None,
) -> Dict:
    trend_rate = compute_recent_temp_trend(temp_history or [], window_points=12)

    quality_score = compute_observation_trust_score(
        metar_age_min=metar_age_min,
        consensus_info=consensus_info,
        wu_temp=wu_temp,
        metar_temp=metar_temp,
        metar_has_temp=metar_temp is not None,
    )

    if metar_age_min is None:
        freshness = "unknown"
        freshness_line = "📡 Свежесть станции: время последнего airport update не определено."
    elif metar_age_min <= 10:
        freshness = "live"
        freshness_line = f"📡 Свежесть станции: данные аэропорта свежие, {int(metar_age_min)} мин назад."
    elif metar_age_min <= 20:
        freshness = "recent"
        freshness_line = f"📡 Свежесть станции: данные ещё рабочие, {int(metar_age_min)} мин назад."
    else:
        freshness = "stale"
        freshness_line = f"📡 Свежесть станции: airport METAR уже старый, {int(metar_age_min)} мин без обновления."

    if trend_rate is None:
        trend_line = "📈 Темп аэропорта: пока мало live-истории, чтобы уверенно оценить разгон."
    elif trend_rate >= 1.2:
        trend_line = f"📈 Темп аэропорта: быстрый рост ({trend_rate:+.1f}°C/ч) — станция реально добирает."
    elif trend_rate >= 0.4:
        trend_line = f"📈 Темп аэропорта: умеренный рост ({trend_rate:+.1f}°C/ч) — прогрев ещё идёт."
    elif trend_rate > -0.2:
        trend_line = f"📈 Темп аэропорта: почти без движения ({trend_rate:+.1f}°C/ч) — сильный добор пока не виден."
    elif trend_rate > -0.8:
        trend_line = f"📉 Темп аэропорта: рост уже затухает ({trend_rate:+.1f}°C/ч)."
    else:
        trend_line = f"📉 Темп аэропорта: станция уже охлаждается ({trend_rate:+.1f}°C/ч)."

    consensus = consensus_info or {}
    status = consensus.get("status")
    if status == "confirmed":
        consensus_line = "🛰 Airport-check: соседние станции поддерживают аэропортовый сценарий."
    elif status == "soft_confirmed":
        consensus_line = "🛰 Airport-check: вокруг в целом похоже на тот же сценарий."
    elif status == "local_hotspot":
        consensus_line = "🛰 Airport-check: аэропорт сейчас теплее окружения, возможен локальный перегрев станции."
    elif status == "local_cool_bias":
        consensus_line = "🛰 Airport-check: аэропорт холоднее соседей, станция может недобирать относительно окружения."
    elif status == "mixed":
        consensus_line = "🛰 Airport-check: соседние станции спорят между собой, сценарий вокруг аэропорта хрупкий."
    else:
        consensus_line = "🛰 Airport-check: рядом мало данных, поэтому опираемся в основном на сам аэропорт."

    resolution_line = None
    if wu_temp is not None and metar_temp is not None:
        delta = float(wu_temp) - float(metar_temp)
        if abs(delta) >= 1.0:
            resolution_line = (
                f"🎯 Резолюция: WU расходится с METAR на {delta:+.1f}°C — стоит внимательнее следить за следующим airport update."
            )
        elif abs(delta) >= 0.4:
            resolution_line = (
                f"🎯 Резолюция: WU близок к METAR ({delta:+.1f}°C), сильного конфликта нет."
            )

    quality_score = max(0.0, min(1.0, quality_score))
    if quality_score >= 0.8:
        verdict = "✅ Airport signal выглядит надёжно."
    elif quality_score >= 0.55:
        verdict = "🟡 Airport signal в целом рабочий, но без запаса по качеству."
    else:
        verdict = "⚠️ Airport signal хрупкий: лучше ждать следующего подтверждения."

    return {
        "freshness": freshness,
        "trend_rate": trend_rate,
        "quality_score": round(quality_score, 2),
        "lines": [line for line in [freshness_line, trend_line, consensus_line, resolution_line, verdict] if line],
    }


# ---------------------------------------------------------------------------
# Airport METAR/SPECI truth & TAF timeline
# ---------------------------------------------------------------------------


TAF_PHENOMENA = [
    ("TSRA", "гроза с дождём"), ("TSSN", "гроза со снегом"), ("TSGS", "гроза с градом"),
    ("TS", "гроза"), ("+RA", "сильный дождь"), ("-RA", "слабый дождь"),
    ("SHRA", "ливневый дождь"), ("SHSN", "ливневый снег"),
    ("FZRA", "ледяной дождь"), ("RASN", "снег с дождём"),
    ("RA", "дождь"), ("SN", "снег"), ("DZ", "морось"), ("GR", "град"),
    ("FG", "туман"), ("BR", "дымка"),
]


def _hour_distance_to_peak(start_hour, end_hour, peak_hour_utc):
    if peak_hour_utc is None:
        return None
    start_hour = int(start_hour)
    end_hour = int(end_hour)
    peak_hour_utc = int(round(float(peak_hour_utc))) % 24
    if start_hour <= end_hour:
        if start_hour <= peak_hour_utc <= end_hour:
            return 0
        return min(abs(start_hour - peak_hour_utc), abs(end_hour - peak_hour_utc))
    if peak_hour_utc >= start_hour or peak_hour_utc <= end_hour:
        return 0
    return min(abs(start_hour - peak_hour_utc), abs(end_hour + 24 - peak_hour_utc))


def summarize_airport_observation(raw_metar, metar_age_min, source=None):
    raw = raw_metar or ""
    report_type = "SPECI" if re.search(r"\bSPECI\b", raw) else "METAR"

    if metar_age_min is None:
        freshness = "время airport update не определено"
        status = "unknown"
    elif metar_age_min <= 10:
        freshness = f"свежее airport update, {int(metar_age_min)} мин назад"
        status = "fresh"
    elif metar_age_min <= 25:
        freshness = f"airport update ещё рабочее, {int(metar_age_min)} мин назад"
        status = "recent"
    else:
        freshness = f"airport update уже не самое свежее, {int(metar_age_min)} мин без новой сводки"
        status = "stale"

    if report_type == "SPECI":
        line = f"✈️ Airport source: SPECI — внеплановое обновление аэропорта, условия изменились резко; {freshness}."
        risk = "change"
    else:
        source_label = "AviationWeather" if source == "AviationWX" else (source or "airport METAR")
        line = f"✈️ Airport source: {source_label} / METAR — {freshness}."
        risk = "normal" if status in ("fresh", "recent") else "stale"

    return {
        "type": report_type,
        "freshness": status,
        "risk": risk,
        "line": line,
    }


def _taf_groups(raw):
    if not raw:
        return []

    text = re.sub(r"\n\s+", " ", raw).strip()
    parts = re.split(r"((?:BECMG|TEMPO)\s+\d{4}/\d{4}|FM\d{6})", text)
    header_m = re.search(r"TAF\s+\w+\s+\d{6}Z\s+(\d{2})(\d{2})/(\d{2})(\d{2})", text)
    groups = []

    if header_m:
        hfd, hfh = int(header_m.group(1)), int(header_m.group(2))
        htd, hth = int(header_m.group(3)), int(header_m.group(4))
        groups.append(("BASE", hfd, hfh, htd, hth, parts[0] if parts else text))
    else:
        today = datetime.now(timezone.utc).day
        groups.append(("BASE", today, 0, today, 23, parts[0] if parts else text))

    i = 1
    while i + 1 < len(parts):
        marker, content = parts[i], parts[i + 1]
        fm_m = re.match(r"FM(\d{2})(\d{2})\d{2}", marker)
        bt_m = re.match(r"(BECMG|TEMPO)\s+(\d{2})(\d{2})/(\d{2})(\d{2})", marker)
        if fm_m:
            fd, fh = int(fm_m.group(1)), int(fm_m.group(2))
            end_day = groups[0][3] if groups else fd
            end_hour = groups[0][4] if groups else 23
            groups.append(("FM", fd, fh, end_day, end_hour, content))
        elif bt_m:
            groups.append((
                bt_m.group(1),
                int(bt_m.group(2)),
                int(bt_m.group(3)),
                int(bt_m.group(4)),
                int(bt_m.group(5)),
                content,
            ))
        i += 2

    return groups


def summarize_taf_airport_plan(raw_taf, target_day=None, label="сегодня"):
    if not raw_taf:
        return []

    if target_day is None:
        target_day = datetime.now(timezone.utc).day

    phenomena = []
    wind_alerts = []
    tx_line = None
    tn_line = None

    tx_m = re.search(r"TX(-?\d+)/(\d{2})(\d{2})Z", raw_taf)
    if tx_m and int(tx_m.group(2)) == int(target_day):
        tx_line = f"TAF TX={int(tx_m.group(1))}°C в {tx_m.group(3)}Z"

    tn_m = re.search(r"TN(-?\d+)/(\d{2})(\d{2})Z", raw_taf)
    if tn_m and int(tn_m.group(2)) == int(target_day):
        tn_line = f"TAF TN={int(tn_m.group(1))}°C в {tn_m.group(3)}Z"

    for group_type, from_day, from_hour, to_day, to_hour, content in _taf_groups(raw_taf):
        if not (from_day <= int(target_day) <= to_day):
            continue

        for code, desc in TAF_PHENOMENA:
            if re.search(r"(?<![A-Z+\-])" + re.escape(code) + r"(?![A-Z])", content):
                item = f"{group_type} {from_hour:02d}Z: {desc}"
                if item not in phenomena:
                    phenomena.append(item)

        wind_m = re.search(r"(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)", content)
        if wind_m:
            speed = int(wind_m.group(2))
            gust = int(wind_m.group(4)) if wind_m.group(4) else None
            unit = wind_m.group(5)
            if unit == "MPS":
                speed = round(speed * 1.944)
                gust = round(gust * 1.944) if gust else None
            if gust and gust >= 22:
                wind_alerts.append(f"{group_type} {from_hour:02d}Z: порывы {gust}kt")
            elif speed >= 18:
                wind_alerts.append(f"{group_type} {from_hour:02d}Z: сильный ветер {speed}kt")

    lines = []
    if tx_line:
        lines.append(f"📋 Airport TAF {label}: {tx_line}.")
    elif tn_line:
        lines.append(f"📋 Airport TAF {label}: {tn_line}.")

    if phenomena:
        lines.append(f"📋 Airport TAF {label}: " + "; ".join(phenomena[:2]) + ".")
    if wind_alerts:
        lines.append(f"💨 Airport TAF {label}: " + "; ".join(wind_alerts[:2]) + ".")

    if not lines:
        lines.append(f"📋 Airport TAF {label}: явных опасных изменений для аэропорта не видно.")

    return lines[:3]


def build_taf_timeline(raw_taf, target_day=None, peak_hour_utc=None, label="сегодня", max_lines=4):
    if not raw_taf:
        return []

    if target_day is None:
        target_day = datetime.now(timezone.utc).day

    events = []
    for group_type, from_day, from_hour, to_day, to_hour, content in _taf_groups(raw_taf):
        if not (from_day <= int(target_day) <= to_day):
            continue

        phenomena = []
        for code, desc in TAF_PHENOMENA:
            if re.search(r"(?<![A-Z+\-])" + re.escape(code) + r"(?![A-Z])", content):
                if desc not in phenomena:
                    phenomena.append(desc)

        wind_bits = []
        wind_m = re.search(r"(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?(KT|MPS)", content)
        if wind_m:
            direction = wind_m.group(1)
            speed = int(wind_m.group(2))
            gust = int(wind_m.group(4)) if wind_m.group(4) else None
            unit = wind_m.group(5)
            if unit == "MPS":
                speed = round(speed * 1.944)
                gust = round(gust * 1.944) if gust else None
            if gust and gust >= 22:
                wind_bits.append(f"ветер {direction} {speed}G{gust}kt")
            elif speed >= 16:
                wind_bits.append(f"ветер {direction} {speed}kt")

        cloud_bits = []
        for cloud_code, desc in (
            ("OVC", "сплошная облачность"),
            ("BKN", "плотная облачность"),
            ("SCT", "переменная облачность"),
        ):
            if re.search(r"\b" + cloud_code + r"\d{3}\b", content):
                cloud_bits.append(desc)
                break

        parts = phenomena + cloud_bits + wind_bits
        if not parts:
            continue

        peak_distance = _hour_distance_to_peak(from_hour, to_hour, peak_hour_utc)
        if peak_distance == 0:
            peak_label = "около пика"
            priority = 0
        elif peak_distance is not None and peak_distance <= 2:
            peak_label = "рядом с пиком"
            priority = 1
        elif peak_hour_utc is not None and int(to_hour) < int(round(float(peak_hour_utc))) % 24:
            peak_label = "до пика"
            priority = 2
        elif peak_hour_utc is not None:
            peak_label = "после пика"
            priority = 3
        else:
            peak_label = "по TAF"
            priority = 2

        marker = group_type if group_type != "BASE" else "BASE"
        events.append({
            "priority": priority,
            "from_hour": from_hour,
            "to_hour": to_hour,
            "line": (
                f"📋 TAF {label}: {from_hour:02d}-{to_hour:02d}Z {marker}, "
                f"{peak_label}: " + "; ".join(parts[:3]) + "."
            ),
        })

    events.sort(key=lambda item: (item["priority"], item["from_hour"]))
    lines = []
    seen = set()
    for event in events:
        line = event["line"]
        if line in seen:
            continue
        seen.add(line)
        lines.append(line)
        if len(lines) >= max_lines:
            break

    if not lines:
        lines.append(f"📋 TAF {label}: таймлайн спокойный, явных помех около пика не видно.")

    return lines


# ---------------------------------------------------------------------------
# Open-Meteo hourly/daily forecast extractors
# ---------------------------------------------------------------------------


def get_forecast_at_local_hour(forecast_full, utc_offset, local_hour, day=0):
    if not forecast_full:
        return {}
    try:
        hourly = forecast_full["hourly"]
        now = datetime.now(timezone.utc)
        local_now = now + timedelta(hours=utc_offset)
        target_date = (local_now + timedelta(days=day)).strftime("%Y-%m-%d")
        target_h = int(local_hour)
        idx = None
        for i, t in enumerate(hourly["time"]):
            if t.startswith(target_date) and int(t[11:13]) == target_h:
                idx = i
                break
        if idx is None:
            return {}

        def _safe(key):
            arr = hourly.get(key, [])
            return arr[idx] if idx < len(arr) else None

        return {
            "humidity": hourly["relative_humidity_2m"][idx],
            "dew_point": hourly["dew_point_2m"][idx],
            "precip": hourly["precipitation"][idx],
            "cloud_cover": hourly["cloud_cover"][idx],
            "cloud_low": _safe("cloud_cover_low"),
            "cloud_mid": _safe("cloud_cover_mid"),
            "cloud_high": _safe("cloud_cover_high"),
            "radiation": hourly["shortwave_radiation"][idx],
            "uv": hourly["uv_index"][idx],
            "wind_spd": hourly["wind_speed_10m"][idx],
            "wind_dir": hourly["wind_direction_10m"][idx],
            "t850": _safe("temperature_850hPa"),
            "pressure": _safe("surface_pressure"),
            "cape": _safe("cape"),
            "lifted_index": _safe("lifted_index"),
            "soil_moisture": _safe("soil_moisture_0_to_7cm"),
        }
    except Exception:
        return {}


def get_forecast_hour(forecast_full, utc_offset, day=0):
    if not forecast_full:
        return {}
    try:
        local_now = datetime.now(timezone.utc) + timedelta(hours=utc_offset)
        local_h = local_now.hour if day == 0 else 12
        return get_forecast_at_local_hour(forecast_full, utc_offset, local_h, day=day)
    except Exception:
        return {}


def get_daily_forecast(forecast_full, day=0):
    if not forecast_full or "daily" not in forecast_full:
        return {}
    try:
        daily = forecast_full["daily"]
        sunrise_str = daily["sunrise"][day]
        sunset_str = daily["sunset"][day]
        rise = datetime.fromisoformat(sunrise_str)
        sset = datetime.fromisoformat(sunset_str)
        peak = rise + (sset - rise) / 2
        return {
            "sunrise": rise.strftime("%H:%M"),
            "sunset": sset.strftime("%H:%M"),
            "solar_peak": peak.strftime("%H:%M"),
            "uv_max": daily["uv_index_max"][day],
            "precip_sum": daily["precipitation_sum"][day],
            "precip_prob": daily["precipitation_probability_max"][day],
            "tmax_model": daily["temperature_2m_max"][day],
            "tmin_model": daily["temperature_2m_min"][day],
        }
    except Exception:
        return {}
