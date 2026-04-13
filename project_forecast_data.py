from datetime import datetime, timedelta, timezone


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
        hourly = forecast_full["hourly"]
        now = datetime.now(timezone.utc)
        local_now = now + timedelta(hours=utc_offset)
        local_h = local_now.hour if day == 0 else 12
        target_date = (local_now + timedelta(days=day)).strftime("%Y-%m-%d")
        idx = None
        for i, t in enumerate(hourly["time"]):
            if t.startswith(target_date) and int(t[11:13]) == local_h:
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
