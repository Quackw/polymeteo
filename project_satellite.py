from datetime import datetime, timedelta, timezone


def get_satellite_radiation_hour(satellite_data, utc_offset, local_hour=None, day=0, now_utc=None):
    if not satellite_data:
        return {}
    try:
        hourly = satellite_data.get("hourly") or {}
        times = hourly.get("time") or []
        now_utc = now_utc or datetime.now(timezone.utc)
        local_now = now_utc + timedelta(hours=utc_offset)
        target_date = (local_now + timedelta(days=day)).strftime("%Y-%m-%d")
        target_hour = int(local_now.hour if local_hour is None else local_hour)

        idx = None
        best_distance = 999
        for i, t in enumerate(times):
            if not str(t).startswith(target_date):
                continue
            try:
                hour = int(str(t)[11:13])
            except Exception:
                continue
            distance = abs(hour - target_hour)
            if distance < best_distance:
                best_distance = distance
                idx = i

        if idx is None:
            return {}

        def _safe(key):
            values = hourly.get(key) or []
            return values[idx] if idx < len(values) else None

        return {
            "time": times[idx],
            "shortwave": _safe("shortwave_radiation"),
            "clear_sky": _safe("shortwave_radiation_clear_sky"),
            "direct": _safe("direct_radiation"),
            "diffuse": _safe("diffuse_radiation"),
            "terrestrial": _safe("terrestrial_radiation"),
        }
    except Exception:
        return {}


def summarize_satellite_heating(snapshot, fallback_radiation=None, min_clear_sky=120):
    shortwave = snapshot.get("shortwave") if snapshot else None
    clear_sky = snapshot.get("clear_sky") if snapshot else None
    direct = snapshot.get("direct") if snapshot else None
    diffuse = snapshot.get("diffuse") if snapshot else None
    source = "satellite" if shortwave is not None else "forecast"

    if shortwave is None:
        shortwave = fallback_radiation

    if shortwave is None:
        return {
            "status": "unknown",
            "source": source,
            "shortwave": None,
            "clear_sky": clear_sky,
            "efficiency": None,
            "line": None,
            "expert_line": None,
        }

    efficiency = None
    if clear_sky is not None and clear_sky >= min_clear_sky:
        efficiency = max(0.0, min(1.3, float(shortwave) / float(clear_sky)))

    if efficiency is not None:
        pct = int(round(efficiency * 100))
        if efficiency >= 0.80:
            status = "strong"
            line = f"☀️ Солнце работает сильно: {pct}% от ясного неба — прогрев подтверждён."
        elif efficiency >= 0.55:
            status = "moderate"
            line = f"🌤 Солнце работает умеренно: {pct}% от ясного неба — прогрев есть, но не идеальный."
        elif efficiency >= 0.30:
            status = "weak"
            line = f"☁️ Солнце просело: {pct}% от ясного неба — облака заметно режут прогрев."
        else:
            status = "blocked"
            line = f"🌥 Солнце почти заблокировано: {pct}% от ясного неба — быстрый добор температуры маловероятен."
    else:
        if shortwave >= 650:
            status = "strong"
            line = f"☀️ Солнечный поток высокий: {float(shortwave):.0f} W/m² — прогрев подтверждён."
        elif shortwave >= 400:
            status = "moderate"
            line = f"🌤 Солнечный поток умеренный: {float(shortwave):.0f} W/m² — прогрев рабочий."
        elif shortwave >= 180:
            status = "weak"
            line = f"☁️ Солнечный поток слабый: {float(shortwave):.0f} W/m² — добор температуры ограничен."
        else:
            status = "blocked"
            line = f"🌥 Солнечный поток очень слабый: {float(shortwave):.0f} W/m² — сильный прогрев маловероятен."

    expert_line = line
    if direct is not None and diffuse is not None and (direct + diffuse) > 0:
        diffuse_share = float(diffuse) / float(direct + diffuse)
        if diffuse_share >= 0.65 and status in ("weak", "blocked", "moderate"):
            expert_line = f"{line} Много рассеянного света — признак облаков/дымки над районом аэропорта."

    return {
        "status": status,
        "source": source,
        "shortwave": shortwave,
        "clear_sky": clear_sky,
        "efficiency": efficiency,
        "line": line,
        "expert_line": expert_line,
    }

