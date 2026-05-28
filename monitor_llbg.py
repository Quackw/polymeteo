#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║   POLYMARKET MONITOR — LLBG (Tel Aviv Ben Gurion)       ║
║   PRO PIPELINE v3.0 + Утренний брифинг + Веб-сервер    ║
╚══════════════════════════════════════════════════════════╝

Telegram команды:
  /status   — текущая T и дневной максимум
  /analysis — полный разбор PRO PIPELINE v3.0
  /history  — климатологический анализ (исторические данные)
  /help     — список команд

Автоматически:
  🌅 07:00 UTC — утренний брифинг
  📈 При новом дневном максимуме
  🚨 При приближении к границам .5°C
  🌍 Веб-дашборд: http://localhost:8080
"""

import urllib.request
import urllib.parse
import re
import time
import json
import threading
import os
import http.server
import socketserver
from datetime import datetime, timezone, timedelta

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from project_runtime import fetch_text, project_alerts_enabled, send_telegram, telegram_request
from forecast.project_weather import compute_spread, round_half_up

# ─────────────────────────────────────────────────────────
# НАСТРОЙКИ
# ─────────────────────────────────────────────────────────

STATION             = "LLBG"
TARGET_DATE         = "2026-04-02"

ALERT_THRESHOLDS    = [20.5, 21.5, 22.5, 23.5, 24.5, 25.5, 26.5, 27.5, 28.5, 29.5]
ALERT_MARGIN        = 0.3
POLL_INTERVAL       = 60
MORNING_BRIEF_UTC   = 7   # час UTC (07:00 = 10:00 по Москве)
WEB_PORT            = 8080

METAR_URL        = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{STATION}.TXT"
TAF_URL          = f"https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/{STATION}.TXT"
AVIATION_WX_URL  = f"https://aviationweather.gov/api/data/metar?ids={STATION}&format=json&taf=true"
OPEN_METEO_URL   = "https://api.open-meteo.com/v1/forecast?latitude=32.0055&longitude=34.8854&hourly=temperature_2m&forecast_days=1&timezone=Asia/Jerusalem"

# ─────────────────────────────────────────────────────────
# ГЛОБАЛЬНОЕ СОСТОЯНИЕ
# ─────────────────────────────────────────────────────────

state = {
    "day_max":              None,
    "last_metar_raw":       "",
    "last_metar_data":      None,
    "last_taf_raw":         "",
    "alerted_thresholds":   set(),
    "bot_offset":           0,
    "morning_brief_sent":   False,
    "temp_history":         [],   # [(timestamp, temp), ...]
    "history_data":         None, # климатология
    "open_meteo_forecast":  None, # почасовой прогноз модели
    "model_max":            None, # прогнозный MAX от модели
    "predicted_max":        None, # наш итоговый прогноз MAX
    "aviation_wx":          None, # данные AviationWeather JSON API
}

# ─────────────────────────────────────────────────────────
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────────────────

def fetch_url(url):
    return fetch_text(url, timeout=15, user_agent="PolymeteoXBot/2.0", source="LLBGHTTP", strip=True)

def tg_request(method, params):
    timeout = 15 if method == "getUpdates" else 10
    return telegram_request(method, params, timeout=timeout, source="LLBGTG")

def send_tg(chat_id, message):
    if not project_alerts_enabled():
        return
    send_telegram(message, chat_id=chat_id, source="LLBGTG")

# ─────────────────────────────────────────────────────────
# ЗАГРУЗКА ВНЕШНИХ ИСТОЧНИКОВ
# ─────────────────────────────────────────────────────────

def fetch_open_meteo():
    """Загружаем почасовой прогноз Open-Meteo для LLBG."""
    raw = fetch_url(OPEN_METEO_URL)
    if not raw: return None, None
    try:
        data = json.loads(raw)
        times = data["hourly"]["time"]
        temps = data["hourly"]["temperature_2m"]
        forecast = list(zip(times, temps))
        model_max = max(temps)
        state["open_meteo_forecast"] = forecast
        state["model_max"] = model_max
        return forecast, model_max
    except:
        return None, None

def fetch_aviation_wx():
    """Загружаем данные AviationWeather JSON API — надёжнее чем NOAA txt."""
    raw = fetch_url(AVIATION_WX_URL)
    if not raw: return None
    try:
        data = json.loads(raw)
        if data and isinstance(data, list):
            state["aviation_wx"] = data[0]
            return data[0]
    except:
        pass
    return None

# ─────────────────────────────────────────────────────────
# ИНТЕЛЛЕКТУАЛЬНЫЙ ПРОГНОЗ ДНЕВНОГО МАКСИМУМА
# ─────────────────────────────────────────────────────────

def predict_daily_max(current_t, wind_dir, wind_kt, spread, phenomena, taf_tx):
    """
    Прогнозируем финальный дневной MAX с учётом ВСЕХ факторов:
    1. Текущая T и время суток
    2. Тип ветра (шарав/морской бриз/обычный)
    3. Спред ΔT (сухость воздуха)
    4. Модельный прогноз Open-Meteo
    5. Смещение модели (текущая obs vs модельный прогноз на сейчас)
    6. Осадки
    7. TAF TX

    Возвращает: (predicted_max, confidence, explanation_dict)
    """
    now_utc = datetime.now(timezone.utc).hour + datetime.now(timezone.utc).minute / 60
    # Пик в LLBG обычно в 09-11 UTC (12-14 по местному)
    PEAK_UTC      = 10.0
    hours_to_peak = max(0, PEAK_UTC - now_utc)
    past_peak     = now_utc > PEAK_UTC

    factors = {}

    # ── 1. БАЗОВЫЙ ПРОГНОЗ ОТ МОДЕЛИ ──────────────────────
    model_max   = state.get("model_max")
    forecast    = state.get("open_meteo_forecast")
    model_now   = None
    if forecast:
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%dT") + f"{int(now_utc):02d}:00"
        for t, v in forecast:
            if t[:13] == now_str[:13]:
                model_now = v
                break

    # ── 2. СМЕЩЕНИЕ МОДЕЛИ ────────────────────────────────
    model_bias = 0.0
    if model_now is not None and current_t is not None:
        model_bias = current_t - model_now
        factors["model_bias"] = model_bias
        if model_bias > 0:
            factors["model_bias_note"] = f"⬆️ Реальная T на {model_bias:.1f}°C ВЫШЕ модели — модель занижает"
        elif model_bias < -0.5:
            factors["model_bias_note"] = f"⬇️ Реальная T на {abs(model_bias):.1f}°C ниже модели — модель завышает"
        else:
            factors["model_bias_note"] = "✅ Модель и реальность совпадают"

    # Скорректированный максимум от модели
    base_max = (model_max + model_bias) if model_max else current_t

    # ── 3. ОПРЕДЕЛЯЕМ ТИП ВЕТРА ───────────────────────────
    is_sharav   = False
    is_sea_briz = False
    wind_bonus  = 0.0

    if wind_dir is not None:
        wd = int(wind_dir) if wind_dir != "VRB" else 180
        if 120 <= wd <= 220:   # Южный/ЮЗ — шарав
            is_sharav = True
            # Сила шарава пропорциональна скорости ветра
            sharav_intensity = (wind_kt or 0) / 10.0
            wind_bonus = min(3.0, sharav_intensity * 1.5)  # до +3°C
            factors["wind_type"]  = "🔥 ШАРАВ (горячий южный ветер с пустыни Негев)"
            factors["wind_bonus"] = f"+{wind_bonus:.1f}°C от шарава"
        elif 250 <= wd <= 310:  # Западный — морской бриз
            is_sea_briz = True
            wind_bonus  = -1.0
            factors["wind_type"]  = "🌊 Морской бриз — охлаждение с Средиземного моря"
            factors["wind_bonus"] = f"{wind_bonus:.1f}°C (охлаждение)"
        else:
            factors["wind_type"]  = f"Ветер {wind_dir}° — нейтральный"
            factors["wind_bonus"] = "0°C"

    # ── 4. ПОТЕНЦИАЛ ПРОГРЕВА ─────────────────────────────
    heating_potential = 0.0
    if not past_peak and hours_to_peak > 0:
        # Диурнальный цикл: max прогрев 0.5-0.8°C/час в нормальных условиях
        # При шараве — до 1.2°C/час
        rate = 1.0 if is_sharav else 0.6
        if spread and spread >= 10:  # сухой воздух
            rate *= 1.2
        heating_potential = hours_to_peak * rate
        factors["hours_to_peak"]  = f"{hours_to_peak:.1f} часов до пика"
        factors["heating_rate"]   = f"{rate:.1f}°C/час при текущих условиях"
        factors["heating_potential"] = f"+{heating_potential:.1f}°C потенциал прогрева"
    else:
        factors["hours_to_peak"]  = "Пик УЖЕ ПРОШЁЛ — температура падает"
        factors["heating_potential"] = "0°C"

    # ── 5. ОСАДКИ ─────────────────────────────────────────
    rain_penalty = 0.0
    if phenomena:
        rain_penalty = -2.0
        factors["rain"] = f"⛈ Осадки активны — штраф {rain_penalty}°C"
    else:
        factors["rain"] = "✅ Осадков нет"

    # ── 6. ИТОГОВЫЙ ПРОГНОЗ ───────────────────────────────
    # Берём максимум из:
    # a) Уже наблюдаемый текущий T (уже случилось)
    # b) Модельный MAX (скорректированный) + потенциал прогрева + ветер + осадки
    candidate = base_max + wind_bonus + rain_penalty
    if not past_peak:
        candidate = max(candidate, current_t + heating_potential * 0.5 + wind_bonus + rain_penalty)

    predicted = max(current_t, candidate)  # не может быть ниже уже наблюдаемого

    # ── 7. TAF КОРРЕКТИРОВКА ──────────────────────────────
    taf_note = ""
    if taf_tx:
        diff = predicted - taf_tx
        if diff > 1.5:
            taf_note = f"⚠️ Наш прогноз {predicted:.1f}°C ВЫШЕ TAF TX={taf_tx}°C на {diff:.1f}°C — шарав не учтён в TAF"
        elif diff < -1.5:
            taf_note = f"⚠️ Наш прогноз {predicted:.1f}°C ниже TAF TX={taf_tx}°C на {abs(diff):.1f}°C"
        else:
            taf_note = f"✅ Наш прогноз согласуется с TAF TX={taf_tx}°C"
        factors["taf_comparison"] = taf_note

    # ── 8. УВЕРЕННОСТЬ ────────────────────────────────────
    if past_peak:
        confidence = "🟢 ВЫСОКАЯ — пик уже прошёл, MAX зафиксирован"
    elif is_sharav and not phenomena and spread and spread >= 8:
        confidence = "🟡 СРЕДНЯЯ — шарав активен, прогноз при неустойчивой ситуации"
    elif is_sea_briz:
        confidence = "🟡 СРЕДНЯЯ — морской бриз охлаждает, рост ограничен"
    else:
        confidence = "🟡 СРЕДНЯЯ — стандартные условия"

    state["predicted_max"] = round(predicted, 1)
    factors["past_peak"]   = past_peak

    return round(predicted, 1), confidence, factors

# ─────────────────────────────────────────────────────────
# ПАРСИНГ METAR
# ─────────────────────────────────────────────────────────

def parse_metar(raw):
    d = {
        "raw": raw, "time_utc": None,
        "temp_c": None, "temp_c_precise": None,
        "dewpoint_c": None, "dewpoint_c_precise": None,
        "wind_dir": None, "wind_kt": None, "wind_gust": None,
        "qnh_hpa": None, "sky": [], "phenomena": [], "cavok": False,
    }
    if "CAVOK" in raw: d["cavok"] = True
    m = re.search(r'\b(\d{2})(\d{2})(\d{2})Z\b', raw)
    if m: d["time_utc"] = f"{m.group(1)}d {m.group(2)}:{m.group(3)}Z"
    m = re.search(r'\b(M?)(\d{2})/(M?)(\d{2})\b', raw)
    if m:
        d["temp_c"]     = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
        d["dewpoint_c"] = (-1 if m.group(3)=='M' else 1) * int(m.group(4))
    m = re.search(r'T([01])(\d{3})([01])(\d{3})', raw)
    if m:
        d["temp_c_precise"]     = (-1 if m.group(1)=='1' else 1) * int(m.group(2)) / 10
        d["dewpoint_c_precise"] = (-1 if m.group(3)=='1' else 1) * int(m.group(4)) / 10
    m = re.search(r'\b(\d{3}|VRB)(\d{2,3})(G(\d{2,3}))?KT\b', raw)
    if m:
        d["wind_dir"]  = m.group(1)
        d["wind_kt"]   = int(m.group(2))
        d["wind_gust"] = int(m.group(4)) if m.group(4) else None
    m = re.search(r'Q(\d{4})', raw)
    if m: d["qnh_hpa"] = int(m.group(1))
    d["sky"] = [f"{s[0]}{s[1]}{s[2]}" for s in re.findall(r'(FEW|SCT|BKN|OVC)(\d{3})(CB|TCU)?', raw)]
    d["phenomena"] = ["".join(p) for p in re.findall(r'(?<!\w)(-|\+)?(RA|SN|TS|BR|FG|SHRA|TSRA|DZ|SH)(?!\w)', raw)]
    return d

def parse_taf_tx(taf_raw):
    result = {}
    m = re.search(r'TX(\d{2})/(\d{4})Z', taf_raw)
    if m: result["tx"], result["tx_time"] = int(m.group(1)), m.group(2)
    m = re.search(r'TN(\d{2})/(\d{4})Z', taf_raw)
    if m: result["tn"], result["tn_time"] = int(m.group(1)), m.group(2)
    return result

def get_best_temp(d):
    if d["temp_c_precise"] is not None: return d["temp_c_precise"], True
    if d["temp_c"] is not None: return float(d["temp_c"]), False
    return None, False

def get_outcome(temp_c):
    if temp_c is None: return "?"
    r = round_half_up(temp_c)
    if r <= 20: return "≤20°C"
    if r >= 30: return "≥30°C"
    return f"{r}°C"

# ─────────────────────────────────────────────────────────
# PRO PIPELINE v3.0 — ПОЛНЫЙ АНАЛИЗ
# ─────────────────────────────────────────────────────────

def build_analysis(d, taf_raw, day_max):
    temp, precise = get_best_temp(d)
    outcome = get_outcome(day_max if day_max else temp)
    taf = parse_taf_tx(taf_raw) if taf_raw else {}
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")

    # Оценки
    if spread is None: spread_comm = "—"
    elif spread >= 15: spread_comm = "🔥 Сухой воздух — максимальный потенциал прогрева"
    elif spread >= 8:  spread_comm = "⚡ Умеренный спред — прогрев возможен"
    else:              spread_comm = "💧 Влажный воздух — прогрев заблокирован (Latent Heat Trap)"

    sky_str = " ".join(d["sky"]) if d["sky"] else ("CAVOK" if d["cavok"] else "—")
    if d["cavok"]: insol = "✅ CAVOK — полная инсоляция, прогрев максимальный"
    elif any(x in sky_str for x in ["BKN","OVC"]): insol = "⚠️ Плотная облачность — прогрев под угрозой"
    else: insol = "🌤 Переменная — возможен 'прострел' солнца к границе .5"

    wind_str = f"{d['wind_dir']}° {d['wind_kt']}kt" if d["wind_kt"] else "штиль"
    if d["wind_gust"]: wind_str += f" G{d['wind_gust']}kt"

    ph_str = " ".join(d["phenomena"]) if d["phenomena"] else "нет осадков ✅"

    risk_05 = "✅ Вдали от границ"
    if temp:
        for thr in ALERT_THRESHOLDS:
            if abs(temp - thr) < 0.6:
                below, above = int(thr-0.5), int(thr+0.5)
                risk_05 = f"🚨 T={temp:.1f}°C близко к {thr:.1f}°C → {below}°C или {above}°C"
                break

    lines = [
        f"🌍 <b>LLBG — Tel Aviv | PRO PIPELINE v3.0</b>",
        f"📅 {now_str} | {d['time_utc'] or '—'}",
        f"\n<code>{d['raw']}</code>",
        "\n━━━━━━━━━━━━━━━━━━━━━━━",
        "🌡 <b>ТЕКУЩЕЕ СОСТОЯНИЕ</b>",
        f"  T: <b>{temp:.1f}°C</b> ({temp*9/5+32:.1f}°F)" + (" [RMK✅]" if precise else " [округл.]"),
    ]
    if d["dewpoint_c"] is not None:
        lines.append(f"  Td: {d['dewpoint_c']}°C | Спред ΔT: <b>{spread}°C</b>")
    if d["qnh_hpa"]: lines.append(f"  QNH: {d['qnh_hpa']} hPa")
    lines += [
        "\n━━━━━━━━━━━━━━━━━━━━━━━",
        "⚙️ <b>АНАЛИЗ</b>",
        f"\n🔸 А. Термодинамика (Спред {spread}°C):",
        f"   {spread_comm}",
        f"\n🔸 Б. Ветер: {wind_str}",
        f"\n🔸 В. Осадки: {ph_str}",
    ]
    if d["phenomena"]: lines.append("   ⚠️ Мокрая поверхность → блокировка прогрева!")
    lines += [
        f"\n🔸 Г. Облачность: {sky_str}",
        f"   {insol}",
        f"\n🔸 Д. Риск границы .5:",
        f"   {risk_05}",
        "\n━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    if taf.get("tx"): lines.append(f"📋 TAF TX (прогноз): <b>{taf['tx']}°C</b> в {taf['tx_time']}Z")
    if taf.get("tn"): lines.append(f"📋 TAF TN (прогноз): {taf['tn']}°C в {taf['tn_time']}Z")
    if day_max: lines.append(f"\n📈 Наблюдаемый MAX: <b>{day_max:.1f}°C</b>")

    # ── ИНТЕЛЛЕКТУАЛЬНЫЙ ПРОГНОЗ MAX ──────────────────────
    taf_tx = taf.get("tx")
    predicted, confidence, factors = predict_daily_max(
        temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf_tx
    )
    model_max  = state.get("model_max")
    model_bias = factors.get("model_bias", 0)

    lines += [
        "\n━━━━━━━━━━━━━━━━━━━━━━━",
        "🧠 <b>ПРОГНОЗ ДНЕВНОГО MAX (все факторы)</b>",
    ]
    if model_max:
        lines.append(f"  📊 Модель Open-Meteo: {model_max:.1f}°C")
    if model_bias != 0:
        lines.append(f"  {factors.get('model_bias_note', '')}")
    lines.append(f"  {factors.get('wind_type', '')}")
    lines.append(f"  💨 Поправка ветра: {factors.get('wind_bonus', '0°C')}")
    lines.append(f"  ⏱ {factors.get('hours_to_peak', '—')}")
    lines.append(f"  🔆 {factors.get('heating_potential', '—')}")
    lines.append(f"  {factors.get('rain', '')}")
    if factors.get("taf_comparison"):
        lines.append(f"  {factors['taf_comparison']}")
    lines += [
        f"\n  🎯 <b>ПРОГНОЗ MAX: {predicted:.1f}°C → {get_outcome(predicted)}</b>",
        f"  🔒 Уверенность: {confidence}",
        "\n━━━━━━━━━━━━━━━━━━━━━━━",
        f"\n🎯 <b>ТЕКУЩИЙ ИСХОД: ► {get_outcome(day_max if day_max else temp)} ◄</b>",
        f"🎯 <b>ПРОГНОЗ ФИНАЛА: ► {get_outcome(predicted)} ◄</b>",
    ]
    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# КЛИМАТОЛОГИЧЕСКИЙ АНАЛИЗ
# ─────────────────────────────────────────────────────────

def fetch_history():
    """Скачиваем исторические данные по METAR LLBG за 2 апреля прошлых лет."""
    print("  📊 Загружаю исторические данные...")
    results = {}
    years = range(2020, 2026)
    for year in years:
        # Iowa State ASOS archive — надёжный источник METAR-истории
        url = (f"https://mesonet.agron.iastate.edu/request/asos/1min_dl.php"
               f"?station=LLBG&year1={year}&month1=4&day1=2&hour1=0&minute1=0"
               f"&year2={year}&month2=4&day2=2&hour2=23&minute2=59"
               f"&tz=UTC&format=onlycomma&latlon=no&elev=no&missing=M&trace=T&direct=no&report_type=3")
        data = fetch_url(url)
        if data:
            maxes = []
            for line in data.split("\n")[1:]:
                parts = line.split(",")
                if len(parts) >= 3:
                    try:
                        t = float(parts[2])
                        # ASOS даёт в °F если US-станция; LLBG — международная, даёт °C
                        if -10 <= t <= 50:
                            maxes.append(t)
                    except: pass
            if maxes:
                results[year] = round(max(maxes), 1)
                print(f"    {year}: MAX = {results[year]}°C")
            else:
                # Фолбэк: используем Open-Meteo исторический API
                url2 = (f"https://archive-api.open-meteo.com/v1/archive?"
                        f"latitude=32.0&longitude=34.9&start_date={year}-04-02&end_date={year}-04-02"
                        f"&daily=temperature_2m_max&timezone=UTC")
                data2 = fetch_url(url2)
                if data2:
                    try:
                        j = json.loads(data2)
                        tmax = j["daily"]["temperature_2m_max"][0]
                        if tmax:
                            results[year] = round(tmax, 1)
                            print(f"    {year}: MAX = {results[year]}°C (Open-Meteo)")
                    except: pass
    return results

def build_history_msg(hist):
    if not hist:
        return "⚠️ Исторические данные недоступны (OGIMET не ответил)"
    lines = ["📊 <b>LLBG — История 2 апреля</b>\n"]
    temps = list(hist.values())
    for year, t in sorted(hist.items()):
        bar = "█" * int(t - 10)
        lines.append(f"  {year}: <b>{t:.1f}°C</b> {bar}")
    avg = sum(temps) / len(temps)
    mn, mx = min(temps), max(temps)
    lines += [
        f"\n📈 Среднее: <b>{avg:.1f}°C</b>",
        f"🔽 Минимум: {mn:.1f}°C | 🔼 Максимум: {mx:.1f}°C",
        f"\n💡 Вероятность ≥24°C: <b>{sum(1 for t in temps if t >= 24)/len(temps)*100:.0f}%</b>",
        f"💡 Вероятность ≥25°C: <b>{sum(1 for t in temps if t >= 25)/len(temps)*100:.0f}%</b>",
    ]
    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# ВЕБ-ДАШБОРД
# ─────────────────────────────────────────────────────────

def get_dashboard_html():
    d = state["last_metar_data"]
    history = state["temp_history"]
    day_max = state["day_max"]
    outcome = get_outcome(day_max)
    taf = parse_taf_tx(state["last_taf_raw"]) if state["last_taf_raw"] else {}
    tx = taf.get("tx", "—")

    if d:
        temp, precise = get_best_temp(d)
        temp_str = f"{temp:.1f}"
        td_str = str(d["dewpoint_c"]) if d["dewpoint_c"] is not None else "—"
        spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
        spread = spread if spread is not None else "—"
        wind_str = f"{d['wind_dir']}° {d['wind_kt']}kt" if d["wind_kt"] else "штиль"
        sky_str = " ".join(d["sky"]) if d["sky"] else ("CAVOK" if d["cavok"] else "—")
        ph_str = " ".join(d["phenomena"]) if d["phenomena"] else "нет"
        metar_str = d["raw"]
        time_str = d["time_utc"] or "—"
        precision_label = "✅ RMK (точная)" if precise else "⚠️ округлённая"
    else:
        temp_str = "—"; td_str = "—"; spread = "—"; wind_str = "—"
        sky_str = "—"; ph_str = "—"; metar_str = "Загрузка..."; time_str = "—"
        precision_label = "—"

    # График — последние 24 точки
    hist_labels = json.dumps([h[0] for h in history[-24:]])
    hist_values = json.dumps([h[1] for h in history[-24:]])

    # Границы .5
    nearest = min(ALERT_THRESHOLDS, key=lambda x: abs(float(temp_str.replace("—","0")) - x)) if temp_str != "—" else 24.5
    dist_to_05 = abs(float(temp_str.replace("—","0")) - nearest) if temp_str != "—" else "—"

    now_local = datetime.now().strftime("%d.%m.%Y %H:%M:%S")

    return f"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="refresh" content="60">
<title>PolymeteoX — LLBG Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;600;700;900&display=swap');
  *{{margin:0;padding:0;box-sizing:border-box}}
  body{{font-family:'Inter',sans-serif;background:#0a0f1e;color:#e8eaf6;min-height:100vh}}
  .header{{background:linear-gradient(135deg,#1a1f3e,#0d1117);padding:20px 30px;border-bottom:1px solid #1e2a4a;display:flex;justify-content:space-between;align-items:center}}
  .header h1{{font-size:1.4rem;font-weight:700;background:linear-gradient(90deg,#60a5fa,#a78bfa);-webkit-background-clip:text;-webkit-text-fill-color:transparent}}
  .header .meta{{font-size:0.75rem;color:#64748b}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:20px;padding:24px;max-width:1400px;margin:0 auto}}
  .card{{background:linear-gradient(135deg,#111827,#1a2035);border:1px solid #1e2d4a;border-radius:16px;padding:24px;position:relative;overflow:hidden}}
  .card::before{{content:'';position:absolute;top:0;left:0;right:0;height:2px;background:linear-gradient(90deg,#3b82f6,#8b5cf6,#06b6d4)}}
  .card h2{{font-size:0.7rem;font-weight:600;color:#64748b;text-transform:uppercase;letter-spacing:2px;margin-bottom:16px}}
  .big-temp{{font-size:5rem;font-weight:900;background:linear-gradient(135deg,#60a5fa,#a78bfa);-webkit-background-clip:text;-webkit-text-fill-color:transparent;line-height:1}}
  .big-temp .unit{{font-size:1.8rem;font-weight:400}}
  .outcome-badge{{display:inline-block;padding:10px 28px;border-radius:50px;font-size:1.8rem;font-weight:900;margin-top:12px}}
  .outcome-badge.active{{background:linear-gradient(135deg,#059669,#10b981);color:white;box-shadow:0 0 30px rgba(16,185,129,0.4)}}
  .stat-row{{display:flex;justify-content:space-between;align-items:center;padding:8px 0;border-bottom:1px solid #1e2d4a}}
  .stat-row:last-child{{border-bottom:none}}
  .stat-label{{color:#64748b;font-size:0.85rem}}
  .stat-value{{font-weight:600;font-size:0.95rem}}
  .alert-box{{background:linear-gradient(135deg,#1f0a0a,#2d1515);border:1px solid #dc2626;border-radius:10px;padding:14px;margin-top:10px;font-size:0.85rem}}
  .safe-box{{background:linear-gradient(135deg,#0a1f0a,#0f2d0f);border:1px solid #16a34a;border-radius:10px;padding:14px;margin-top:10px;font-size:0.85rem;color:#4ade80}}
  .metar-code{{font-family:monospace;font-size:0.75rem;color:#94a3b8;background:#0a0f1e;padding:12px;border-radius:8px;word-break:break-all;margin-top:8px}}
  .chart-container{{position:relative;height:200px}}
  .footer{{text-align:center;padding:16px;color:#374151;font-size:0.75rem;border-top:1px solid #1e2d4a}}
  .pulse{{animation:pulse 2s infinite}}
  @keyframes pulse{{0%,100%{{opacity:1}}50%{{opacity:0.5}}}}
  .live-dot{{display:inline-block;width:8px;height:8px;background:#10b981;border-radius:50%;margin-right:6px;animation:pulse 1.5s infinite}}
  .border-warn{{border-color:#f59e0b!important}}
  .border-ok{{border-color:#10b981!important}}
</style>
</head>
<body>
<div class="header">
  <div>
    <h1>🛫 PolymeteoX Dashboard — LLBG</h1>
    <div class="meta">Tel Aviv Ben Gurion | Polymarket: Highest Temp April 2, 2026 | Источник: NOAA</div>
  </div>
  <div class="meta"><span class="live-dot"></span>Обновление: {now_local} | refresh каждые 60с</div>
</div>

<div class="grid">

  <!-- ТЕКУЩАЯ ТЕМПЕРАТУРА -->
  <div class="card">
    <h2>🌡 Текущая температура</h2>
    <div class="big-temp">{temp_str}<span class="unit">°C</span></div>
    <div style="color:#64748b;font-size:0.8rem;margin-top:4px">{temp_str and float(temp_str)*9/5+32:.1f}°F | {time_str} | {precision_label}</div>
    <div style="margin-top:16px">
      <div class="stat-row"><span class="stat-label">Точка росы (Td)</span><span class="stat-value">{td_str}°C</span></div>
      <div class="stat-row"><span class="stat-label">Спред ΔT</span><span class="stat-value">{spread}°C</span></div>
      <div class="stat-row"><span class="stat-label">QNH</span><span class="stat-value">{d["qnh_hpa"] if d else "—"} hPa</span></div>
      <div class="stat-row"><span class="stat-label">Ветер</span><span class="stat-value">{wind_str}</span></div>
      <div class="stat-row"><span class="stat-label">Облачность</span><span class="stat-value">{sky_str}</span></div>
      <div class="stat-row"><span class="stat-label">Явления</span><span class="stat-value">{ph_str}</span></div>
    </div>
  </div>

  <!-- POLYMARKET ИСХОД -->
  <div class="card">
    <h2>🎯 Polymarket — Активный исход</h2>
    <div style="text-align:center;padding:20px 0">
      <div class="outcome-badge active">{outcome}</div>
    </div>
    <div class="stat-row"><span class="stat-label">📈 Дневной MAX</span><span class="stat-value" style="color:#60a5fa;font-size:1.2rem">{f"{day_max:.1f}°C" if day_max else "—"}</span></div>
    <div class="stat-row"><span class="stat-label">📋 TAF прогноз TX</span><span class="stat-value">{tx}°C</span></div>
    <div class="stat-row"><span class="stat-label">📏 До границы .5</span><span class="stat-value">{f"{dist_to_05:.2f}°C ({nearest:.1f})" if isinstance(dist_to_05, float) else "—"}</span></div>
    {"<div class='alert-box'>⚠️ ВНИМАНИЕ: T близко к границе .5°C!<br>Возможна смена исхода!</div>" if isinstance(dist_to_05, float) and dist_to_05 < 0.4 else "<div class='safe-box'>✅ Безопасная зона — вдали от границ .5</div>"}
  </div>

  <!-- ГРАФИК ТЕМПЕРАТУРЫ -->
  <div class="card" style="grid-column: span 2">
    <h2>📈 График температуры (последние наблюдения)</h2>
    <div class="chart-container">
      <canvas id="tempChart"></canvas>
    </div>
  </div>

  <!-- PRO PIPELINE -->
  <div class="card">
    <h2>⚙️ PRO PIPELINE v3.0</h2>
    <div class="stat-row">
      <span class="stat-label">А. Термодинамика</span>
      <span class="stat-value">{"🔥 Сухой" if isinstance(spread, (int,float)) and spread >= 15 else ("⚡ Умеренный" if isinstance(spread, (int,float)) and spread >= 8 else "💧 Влажный")}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">В. Осадки</span>
      <span class="stat-value">{"⚠️ "+ph_str if ph_str != "нет" else "✅ Сухо"}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">Г. Инсоляция</span>
      <span class="stat-value">{"✅ CAVOK" if (d and d["cavok"]) else ("⚠️ Облачно" if any(x in sky_str for x in ["BKN","OVC"]) else "🌤 Переменно")}</span>
    </div>
    <div class="stat-row">
      <span class="stat-label">Д. Риск .5</span>
      <span class="stat-value">{"🚨 ВЫСОКИЙ" if isinstance(dist_to_05, float) and dist_to_05 < 0.4 else "✅ Низкий"}</span>
    </div>
  </div>

  <!-- METAR -->
  <div class="card">
    <h2>📡 Сырые данные METAR</h2>
    <div class="metar-code">{metar_str}</div>
    <div style="margin-top:12px;font-size:0.75rem;color:#64748b">
      Источник: NOAA / NWS | Станция: {STATION}<br>
      🔗 weather.gov/wrh/timeseries?site={STATION}
    </div>
  </div>

</div>

<div class="footer">
  PolymeteoX Bot — Polymarket Weather Trader Tool | Команды в Telegram: /status /analysis /history
</div>

<script>
const labels = {hist_labels};
const values = {hist_values};

const ctx = document.getElementById('tempChart').getContext('2d');
new Chart(ctx, {{
  type: 'line',
  data: {{
    labels: labels,
    datasets: [{{
      label: 'T °C (LLBG)',
      data: values,
      borderColor: 'rgb(96, 165, 250)',
      backgroundColor: 'rgba(96, 165, 250, 0.1)',
      borderWidth: 2,
      pointRadius: 3,
      pointBackgroundColor: 'rgb(96, 165, 250)',
      tension: 0.4,
      fill: true,
    }}]
  }},
  options: {{
    responsive: true,
    maintainAspectRatio: false,
    plugins: {{
      legend: {{ labels: {{ color: '#94a3b8' }} }},
    }},
    scales: {{
      x: {{ ticks: {{ color: '#64748b', maxTicksLimit: 8 }}, grid: {{ color: '#1e2d4a' }} }},
      y: {{ ticks: {{ color: '#64748b' }}, grid: {{ color: '#1e2d4a' }} }}
    }}
  }}
}});
</script>
</body>
</html>"""

class DashboardHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(get_dashboard_html().encode("utf-8"))
    def log_message(self, format, *args):
        pass  # тихий режим

def start_web_server():
    with socketserver.TCPServer(("", WEB_PORT), DashboardHandler) as httpd:
        print(f"  🌍 Веб-дашборд: http://localhost:{WEB_PORT}")
        httpd.serve_forever()

# ─────────────────────────────────────────────────────────
# АЛЕРТЫ
# ─────────────────────────────────────────────────────────

def check_alerts(temp):
    for thr in ALERT_THRESHOLDS:
        if abs(temp - thr) <= ALERT_MARGIN:
            key = f"{thr:.1f}"
            if key not in state["alerted_thresholds"]:
                state["alerted_thresholds"].add(key)
                below, above = int(thr-0.5), int(thr+0.5)
                send_tg(TELEGRAM_CHAT_ID,
                    f"🚨 <b>ГРАНИЦА POLYMARKET!</b>\n"
                    f"T = <b>{temp:.1f}°C</b>\n"
                    f"Граница: <b>{thr:.1f}°C</b>\n"
                    f"Ниже → <b>{below}°C</b> | Выше → <b>{above}°C</b>\n\n"
                    f"⚡ <b>ДЕЙСТВУЙ НЕМЕДЛЕННО!</b>"
                )

# ─────────────────────────────────────────────────────────
# ОБРАБОТКА КОМАНД БОТА
# ─────────────────────────────────────────────────────────

def handle_command(chat_id, text):
    cmd = text.strip().lower().split()[0]

    if cmd in ["/help", "/start"]:
        send_tg(chat_id,
            "🤖 <b>PolymeteoXBot — команды</b>\n\n"
            "/status — текущая T и дневной MAX\n"
            "/analysis — полный разбор PRO PIPELINE v3.0\n"
            "/history — климатология (исторические данные)\n"
            f"/help — это сообщение\n\n"
            f"🌍 Дашборд: http://localhost:{WEB_PORT}\n\n"
            "Автоматические алерты:\n"
            "🌅 07:00 UTC — утренний брифинг\n"
            "📈 При новом дневном максимуме\n"
            "🚨 При приближении к границам .5°C"
        )

    elif cmd == "/status":
        d = state["last_metar_data"]
        if not d:
            send_tg(chat_id, "⏳ Данные ещё загружаются..."); return
        temp, precise = get_best_temp(d)
        dm = state["day_max"]
        send_tg(chat_id,
            f"🛫 <b>LLBG | {d['time_utc']}</b>\n\n"
            f"🌡 T: <b>{temp:.1f}°C</b> ({temp*9/5+32:.1f}°F)" + (" ✅RMK" if precise else " ⚠️окр.") + "\n"
            + (f"📈 MAX: <b>{dm:.1f}°C</b>\n" if dm else "")
            + f"\n🎯 Исход: <b>{get_outcome(dm if dm else temp)}</b>"
        )

    elif cmd == "/analysis":
        d = state["last_metar_data"]
        if not d:
            send_tg(chat_id, "⏳ Данные ещё загружаются..."); return
        send_tg(chat_id, build_analysis(d, state["last_taf_raw"], state["day_max"]))

    elif cmd == "/history":
        if state["history_data"]:
            send_tg(chat_id, build_history_msg(state["history_data"]))
        else:
            send_tg(chat_id, "⏳ Исторические данные загружаются...")
            def load_and_send():
                hist = fetch_history()
                state["history_data"] = hist
                send_tg(chat_id, build_history_msg(hist))
            threading.Thread(target=load_and_send, daemon=True).start()

    else:
        send_tg(chat_id, "❓ Неизвестная команда. Напиши /help")

# ─────────────────────────────────────────────────────────
# ПОТОКИ
# ─────────────────────────────────────────────────────────

def bot_listener():
    offset = state["bot_offset"]
    print("  🤖 Бот слушает команды...")
    while True:
        try:
            # Короткий polling (5 сек) чтобы избежать timeout-задержек
            resp = tg_request("getUpdates", {"timeout": 5, "offset": offset, "limit": 5})
            if resp.get("ok") and resp["result"]:
                for upd in resp["result"]:
                    offset = upd["update_id"] + 1
                    state["bot_offset"] = offset
                    if "message" in upd and "text" in upd["message"]:
                        cid = str(upd["message"]["chat"]["id"])
                        txt = upd["message"]["text"]
                        print(f"  [BOT] {cid}: {txt}")
                        handle_command(cid, txt)
        except Exception:
            pass  # Тихо игнорируем сетевые ошибки
        time.sleep(2)

def morning_briefing():
    """Отправляем полный анализ в 07:00 UTC."""
    while True:
        now = datetime.now(timezone.utc)
        if now.hour == MORNING_BRIEF_UTC and now.minute < 2 and not state["morning_brief_sent"]:
            d = state["last_metar_data"]
            if d:
                print("  🌅 Отправляю утренний брифинг...")
                msg = "🌅 <b>УТРЕННИЙ БРИФИНГ — LLBG</b>\n"
                msg += build_analysis(d, state["last_taf_raw"], state["day_max"])
                send_tg(TELEGRAM_CHAT_ID, msg)
                state["morning_brief_sent"] = True
        elif now.hour != MORNING_BRIEF_UTC:
            state["morning_brief_sent"] = False
        time.sleep(60)

def history_loader():
    """Фоновая загрузка климатологии."""
    time.sleep(30)  # даём время основному циклу стартовать
    hist = fetch_history()
    state["history_data"] = hist
    print(f"  📊 Климатология загружена: {hist}")

# ─────────────────────────────────────────────────────────
# ГЛАВНЫЙ ЦИКЛ
# ─────────────────────────────────────────────────────────

def print_status(d, temp, precise, day_max):
    now_l = datetime.now().strftime("%H:%M:%S")
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    spread = spread if spread is not None else "—"
    outcome = get_outcome(day_max if day_max else temp)
    nearest = min(ALERT_THRESHOLDS, key=lambda x: abs(temp - x))
    dist = abs(temp - nearest)
    print("\n" + "═"*56)
    print(f"  🛫 LLBG  |  {now_l}  |  {d['time_utc'] or '??'}")
    print("═"*56)
    print(f"  🌡  T: {temp:.1f}°C ({temp*9/5+32:.1f}°F)" + (" [RMK]" if precise else ""))
    if d["dewpoint_c"] is not None: print(f"  💧 Td: {d['dewpoint_c']}°C | Спред: {spread}°C")
    if d["qnh_hpa"]:  print(f"  🔵 QNH: {d['qnh_hpa']} hPa")
    if d["wind_kt"]:  print(f"  💨 Ветер: {d['wind_dir']}° {d['wind_kt']}kt" + (f" G{d['wind_gust']}kt" if d["wind_gust"] else ""))
    if d["sky"]:      print(f"  ☁️  {' '.join(d['sky'])}")
    if d["phenomena"]:print(f"  ⛈  {' '.join(d['phenomena'])}")
    print("─"*56)
    if day_max:       print(f"  📈 ДНЕВНОЙ MAX: {day_max:.1f}°C | До границы .5: {dist:.2f}°C ({nearest:.1f})")
    print(f"  🎯 ИСХОД: ► {outcome} ◄")
    print("═"*56)

def main():
    print(f"""
╔══════════════════════════════════════════════════════╗
║  POLYMARKET MONITOR PRO — {STATION}                    ║
║  Контракт: Tel Aviv Highest Temp {TARGET_DATE}   ║
║  Источник: NOAA | Дашборд: http://localhost:{WEB_PORT}  ║
╚══════════════════════════════════════════════════════╝
""")

    # Запускаем все сервисы
    threading.Thread(target=bot_listener,   daemon=True).start()
    threading.Thread(target=morning_briefing, daemon=True).start()
    threading.Thread(target=history_loader,  daemon=True).start()
    threading.Thread(target=start_web_server, daemon=True).start()

    # Загружаем внешние источники данных
    print("  📊 Загружаю Open-Meteo прогноз...")
    fc, mmax = fetch_open_meteo()
    if mmax: print(f"  📊 Модель MAX: {mmax:.1f}°C")

    print("  📡 Загружаю AviationWeather данные...")
    awx = fetch_aviation_wx()
    if awx: print(f"  📡 AviationWeather: T={awx.get('temp')}°C")

    # Обновляем модель каждые 30 минут в фоне
    def refresh_model():
        while True:
            time.sleep(1800)
            fetch_open_meteo()
            fetch_aviation_wx()
    threading.Thread(target=refresh_model, daemon=True).start()

    time.sleep(2)

    send_tg(TELEGRAM_CHAT_ID,
        "🚀 <b>PolymeteoXBot v2.0 запущен!</b>\n\n"
        f"🛫 Станция: LLBG | 📅 Контракт: {TARGET_DATE}\n"
        f"🌅 Утренний брифинг: 07:00 UTC (10:00 мск)\n"
        f"🌍 Дашборд: http://localhost:{WEB_PORT}\n\n"
        "Команды: /status /analysis /history /help"
    )

    while True:
        metar_raw = fetch_url(METAR_URL)
        taf_raw   = fetch_url(TAF_URL)

        if taf_raw:
            for line in taf_raw.split("\n"):
                if "TAF" in line and STATION in line:
                    state["last_taf_raw"] = line.strip(); break

        if metar_raw is None:
            print(f"  ❌ [{datetime.now().strftime('%H:%M:%S')}] Ошибка соединения...")
            time.sleep(POLL_INTERVAL); continue

        metar_line = ""
        for line in metar_raw.split("\n"):
            line = line.strip()
            if line.startswith(STATION):
                metar_line = line; break

        if not metar_line:
            time.sleep(POLL_INTERVAL); continue

        if metar_line == state["last_metar_raw"]:
            print(f"  [{datetime.now().strftime('%H:%M:%S')}] Нет изменений...")
            time.sleep(POLL_INTERVAL); continue

        state["last_metar_raw"] = metar_line
        d = parse_metar(metar_line)
        state["last_metar_data"] = d
        temp, precise = get_best_temp(d)

        if temp is None:
            time.sleep(POLL_INTERVAL); continue

        # История для графика
        ts = datetime.now().strftime("%H:%M")
        state["temp_history"].append((ts, temp))
        if len(state["temp_history"]) > 48:
            state["temp_history"].pop(0)

        # Новый дневной максимум
        if state["day_max"] is None or temp > state["day_max"]:
            if state["day_max"] is not None:
                send_tg(TELEGRAM_CHAT_ID,
                    f"📈 <b>LLBG | НОВЫЙ ДНЕВНОЙ MAX</b>\n"
                    f"T = <b>{temp:.1f}°C</b> (был {state['day_max']:.1f}°C)\n"
                    f"🎯 Исход: <b>{get_outcome(temp)}</b>"
                )
            state["day_max"] = temp

        print_status(d, temp, precise, state["day_max"])
        check_alerts(temp)
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        dm = state["day_max"]
        print(f"\n\n  ⏹  Остановлен. MAX: {dm:.1f if dm else '—'}°C → Исход: {get_outcome(dm)}\n")
