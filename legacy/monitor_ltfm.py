#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║   POLYMARKET MONITOR — LTFM (Istanbul Airport)          ║
║   Источник расчёта: NOAA / weather.gov                  ║
║   https://weather.gov/wrh/timeseries?site=LTFM          ║
╚══════════════════════════════════════════════════════════╝

Котировки Polymarket (на момент запуска):
  17°C — 43% (ФАВОРИТ)
  16°C — 37%
  18°C — 22%
  ≥19°C — 9%
  15°C — 3%

Telegram команды:
  /ltfm       — текущая T, MAX и прогноз
  /ltfmanalysis — полный разбор PRO PIPELINE
  /ltfmodds   — котировки vs реальная T
"""

import urllib.request
import re
import time
import json
import threading
from datetime import datetime, timezone

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from core.project_runtime import fetch_text, project_alerts_enabled, send_telegram, telegram_request
from forecast.project_weather import compute_spread, round_half_up

STATION            = "LTFM"
TARGET_DATE        = "2026-04-02"

ALERT_THRESHOLDS   = [14.5, 15.5, 16.5, 17.5, 18.5]
ALERT_MARGIN       = 0.3
POLL_INTERVAL      = 60
MORNING_BRIEF_UTC  = 7

RESOLUTION_URL = "https://www.weather.gov/wrh/timeseries?site=LTFM"
METAR_URL      = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{STATION}.TXT"
TAF_URL        = f"https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/{STATION}.TXT"
AWX_URL        = f"https://aviationweather.gov/api/data/metar?ids={STATION}&format=json&taf=true"
METEO_URL      = ("https://api.open-meteo.com/v1/forecast?"
                  "latitude=41.2753&longitude=28.7519"
                  "&hourly=temperature_2m&forecast_days=1&timezone=Europe/Istanbul")

# Котировки Polymarket — обновляй вручную
POLYMARKET_ODDS = {
    "15": 0.03,
    "16": 0.37,
    "17": 0.43,
    "18": 0.22,
    "≥19": 0.09,
}

state = {
    "day_max":            None,
    "last_metar_raw":     "",
    "last_metar_data":    None,
    "last_taf_raw":       "",
    "alerted_thresholds": set(),
    "bot_offset":         0,
    "morning_brief_sent": False,
    "temp_history":       [],
    "model_max":          None,
    "model_forecast":     None,
    "predicted_max":      None,
}

# ─────────────────────────────────────────────────────────
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────────────────

def fetch(url):
    return fetch_text(url, timeout=15, user_agent="PolymeteoX/2.0", source="LTFMHTTP")

def tg_api(method, params):
    timeout = 15 if method == "getUpdates" else 12
    return telegram_request(method, params, timeout=timeout, source="LTFMTG")

def send_tg(chat_id, msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=chat_id, source="LTFMTG")

# ─────────────────────────────────────────────────────────
# ПАРСИНГ
# ─────────────────────────────────────────────────────────

def parse_metar(raw):
    d = {
        "raw": raw, "time_utc": None,
        "temp_c": None, "temp_c_precise": None,
        "dewpoint_c": None, "wind_dir": None,
        "wind_kt": None, "wind_gust": None,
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
        d["temp_c_precise"] = (-1 if m.group(1)=='1' else 1) * int(m.group(2)) / 10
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

def parse_taf(raw):
    r = {}
    m = re.search(r'TX(\d{2})/(\d{4})Z', raw)
    if m: r["tx"], r["tx_time"] = int(m.group(1)), m.group(2)
    m = re.search(r'TN(\d{2})/(\d{4})Z', raw)
    if m: r["tn"], r["tn_time"] = int(m.group(1)), m.group(2)
    return r

def get_best_temp(d):
    if d["temp_c_precise"] is not None: return d["temp_c_precise"], True
    if d["temp_c"] is not None: return float(d["temp_c"]), False
    return None, False

def get_outcome(t):
    if t is None: return "?"
    r = round_half_up(t)
    if r >= 19: return "≥19°C"
    if r <= 14: return "≤14°C"
    return f"{r}°C"

# ─────────────────────────────────────────────────────────
# ЗАГРУЗКА МОДЕЛИ
# ─────────────────────────────────────────────────────────

def load_model():
    raw = fetch(METEO_URL)
    if not raw: return
    try:
        data = json.loads(raw)
        times = data["hourly"]["time"]
        temps = data["hourly"]["temperature_2m"]
        state["model_forecast"] = list(zip(times, temps))
        state["model_max"] = max(temps)
        print(f"  📊 LTFM Модель MAX: {state['model_max']:.1f}°C")
    except:
        pass

# ─────────────────────────────────────────────────────────
# ИНТЕЛЛЕКТУАЛЬНЫЙ ПРОГНОЗ MAX
# ─────────────────────────────────────────────────────────

def predict_max(current_t, wind_dir, wind_kt, spread, phenomena, taf_tx):
    now_utc      = datetime.now(timezone.utc).hour + datetime.now(timezone.utc).minute / 60
    PEAK_UTC     = 11.0   # для Стамбула пик ~14:00 мест. = 11:00 UTC
    hours_to_peak = max(0, PEAK_UTC - now_utc)
    past_peak    = now_utc > PEAK_UTC

    model_max    = state.get("model_max")
    forecast     = state.get("model_forecast")

    # Текущая T по модели (для расчёта смещения)
    model_now = None
    if forecast:
        h = int(now_utc)
        now_key = datetime.now(timezone.utc).strftime(f"%Y-%m-%dT{h:02d}:00")
        for t, v in forecast:
            if t[:13] == now_key[:13]:
                model_now = v; break

    model_bias = (current_t - model_now) if model_now else 0.0
    base_max   = (model_max + model_bias) if model_max else current_t

    # Тип ветра для LTFM
    wind_bonus = 0.0
    wind_note  = ""
    if wind_dir and wind_dir != "VRB":
        wd = int(wind_dir)
        if 180 <= wd <= 240:   # Южный — тёплый воздух
            wind_bonus = min(1.5, (wind_kt or 0) / 10 * 1.0)
            wind_note  = f"🔥 Южный тёплый ветер +{wind_bonus:.1f}°C"
        elif 0 <= wd <= 90 or wd >= 330:   # Северный — холодный
            wind_bonus = -0.5
            wind_note  = "❄️ Северный холодный ветер -0.5°C"
        else:
            wind_note  = f"Ветер {wd}° — нейтральный"
    
    rain_penalty = -2.0 if phenomena else 0.0
    rain_note    = "⛈ Осадки — штраф -2°C" if phenomena else "✅ Без осадков"

    if past_peak:
        predicted = current_t
        heat_note = "Пик УЖЕ ПРОШЁЛ"
    else:
        rate = 0.7 if not phenomena else 0.2
        if spread and spread >= 8: rate *= 1.1
        heat_note = f"⏱ {hours_to_peak:.1f}ч до пика, +{hours_to_peak*rate*0.4:.1f}°C потенциал"
        candidate = base_max + wind_bonus + rain_penalty
        candidate = max(candidate, current_t + hours_to_peak * rate * 0.4 + wind_bonus + rain_penalty)
        predicted = max(current_t, candidate)

    taf_note = ""
    if taf_tx:
        diff = predicted - taf_tx
        if abs(diff) > 1.0:
            taf_note = f"⚠️ Прогноз {predicted:.1f}°C vs TAF TX={taf_tx}°C (разница {diff:+.1f}°C)"
        else:
            taf_note = f"✅ Согласуется с TAF TX={taf_tx}°C"

    state["predicted_max"] = round(predicted, 1)

    bias_note = ""
    if model_bias > 0.5:
        bias_note = f"⬆️ Реальная T на {model_bias:.1f}°C ВЫШЕ модели"
    elif model_bias < -0.5:
        bias_note = f"⬇️ Реальная T на {abs(model_bias):.1f}°C ниже модели"

    return round(predicted, 1), {
        "model_max": model_max, "model_bias": model_bias, "bias_note": bias_note,
        "wind_note": wind_note, "rain_note": rain_note, "heat_note": heat_note,
        "taf_note": taf_note, "past_peak": past_peak,
    }

# ─────────────────────────────────────────────────────────
# СООБЩЕНИЯ
# ─────────────────────────────────────────────────────────

def build_status(d, day_max):
    temp, precise = get_best_temp(d)
    pred = state.get("predicted_max")
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    return (
        f"🇹🇷 <b>LTFM Istanbul | {d['time_utc']}</b>\n"
        f"📡 Источник: NOAA / weather.gov\n\n"
        f"🌡 T: <b>{temp:.1f}°C</b>" + (" ✅RMK" if precise else " ⚠️окр.") + "\n"
        + (f"💧 Спред: {spread}°C\n" if spread else "")
        + (f"📈 MAX: <b>{day_max:.1f}°C</b>\n" if day_max else "")
        + (f"🧠 Прогноз MAX: <b>{pred:.1f}°C</b>\n" if pred else "")
        + f"\n🎯 Текущий исход: <b>{get_outcome(day_max or temp)}</b>"
        + (f"\n🎯 Прогноз финала: <b>{get_outcome(pred)}</b>" if pred else "")
    )

def build_analysis(d, taf_raw, day_max):
    temp, precise = get_best_temp(d)
    taf           = parse_taf(taf_raw) if taf_raw else {}
    spread        = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    sky_str       = " ".join(d["sky"]) if d["sky"] else ("CAVOK ✅" if d["cavok"] else "—")
    ph_str        = " ".join(d["phenomena"]) if d["phenomena"] else "нет осадков ✅"
    wind_str      = f"{d['wind_dir']}° {d['wind_kt']}kt" if d["wind_kt"] else "штиль"
    if d["wind_gust"]: wind_str += f" G{d['wind_gust']}kt"
    now_str       = datetime.now().strftime("%d.%m.%Y %H:%M")

    pred, factors = predict_max(temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"))

    # Риск .5
    risk_05 = "✅ Вдали от границ"
    for thr in ALERT_THRESHOLDS:
        if abs(temp - thr) < 0.6:
            below, above = int(thr-0.5), int(thr+0.5)
            risk_05 = f"🚨 T={temp:.1f}°C близко к {thr:.1f}°C → {below}°C или {above}°C"
            break

    lines = [
        f"🇹🇷 <b>LTFM Istanbul | PRO PIPELINE v3.0</b>",
        f"📡 Источник: NOAA / weather.gov",
        f"📅 {now_str} | {d['time_utc'] or '—'}",
        f"\n<code>{d['raw']}</code>",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🌡 T: <b>{temp:.1f}°C</b>" + (" ✅RMK" if precise else " ⚠️окр."),
    ]
    if spread is not None: lines.append(f"💧 Td: {d['dewpoint_c']}°C | Спред: <b>{spread}°C</b>")
    if d["qnh_hpa"]:       lines.append(f"🔵 QNH: {d['qnh_hpa']} hPa")

    lines += [
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        f"💨 Ветер: {wind_str}",
        f"☁️ Облачность: {sky_str}",
        f"⛈ Явления: {ph_str}",
        f"📏 Риск .5: {risk_05}",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        "🧠 <b>ПРОГНОЗ ДНЕВНОГО MAX</b>",
    ]
    if factors["model_max"]: lines.append(f"  📊 Модель: {factors['model_max']:.1f}°C")
    if factors["bias_note"]: lines.append(f"  {factors['bias_note']}")
    lines += [
        f"  {factors['wind_note']}",
        f"  {factors['rain_note']}",
        f"  {factors['heat_note']}",
    ]
    if factors["taf_note"]: lines.append(f"  {factors['taf_note']}")
    if taf.get("tx"):        lines.append(f"📋 TAF TX: {taf['tx']}°C в {taf['tx_time']}Z")
    if day_max:              lines.append(f"\n📈 Наблюдаемый MAX: <b>{day_max:.1f}°C</b>")

    lines += [
        f"\n  🎯 <b>ПРОГНОЗ MAX: {pred:.1f}°C → {get_outcome(pred)}</b>",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🎯 <b>ТЕКУЩИЙ ИСХОД: ► {get_outcome(day_max or temp)} ◄</b>",
        f"🎯 <b>ПРОГНОЗ ФИНАЛА: ► {get_outcome(pred)} ◄</b>",
        f"\n🔗 {RESOLUTION_URL}",
    ]
    return "\n".join(lines)

def build_odds(temp, day_max):
    outcome_key = get_outcome(day_max or temp).replace("°C","").replace("≥","≥").replace("≤","≤")
    lines = [
        f"💰 <b>LTFM — Котировки vs T</b>",
        f"T={temp:.1f}°C | MAX={day_max:.1f if day_max else '—'}°C",
        f"Прогноз: {get_outcome(state.get('predicted_max') or temp)}",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for key, price in sorted(POLYMARKET_ODDS.items(), key=lambda x: -x[1]):
        mark = " ◄ ТЕКУЩИЙ" if key in outcome_key or outcome_key in key else ""
        bar = "█" * int(price * 20)
        lines.append(f"  {key}°C: {price:.0%} {bar}{mark}")

    pred = state.get("predicted_max")
    if pred:
        pk = get_outcome(pred).replace("°C","")
        price = POLYMARKET_ODDS.get(pk, None)
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        if price and price < 0.2:
            lines.append(f"🚀 EDGE: рынок даёт {pk}°C только {price:.0%}, а наш прогноз именно туда!")
        elif price and price > 0.5:
            lines.append(f"⚠️ Рынок уже переоценил {pk}°C ({price:.0%}) — осторожно!")
        else:
            lines.append(f"⚡ {pk}°C торгуется по {price:.0%}" if price else "")
    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# БОТ И АЛЕРТЫ
# ─────────────────────────────────────────────────────────

def handle_command(chat_id, text):
    cmd = text.strip().lower().split()[0]
    d, dm = state["last_metar_data"], state["day_max"]

    if cmd in ["/ltfm", "/ltfmstatus"]:
        if not d: send_tg(chat_id, "⏳ Загрузка..."); return
        temp, _ = get_best_temp(d)
        send_tg(chat_id, build_status(d, dm))

    elif cmd == "/ltfmanalysis":
        if not d: send_tg(chat_id, "⏳ Загрузка..."); return
        send_tg(chat_id, build_analysis(d, state["last_taf_raw"], dm))

    elif cmd == "/ltfmodds":
        if not d: send_tg(chat_id, "⏳ Загрузка..."); return
        temp, _ = get_best_temp(d)
        send_tg(chat_id, build_odds(temp, dm))

def bot_listener():
    offset = state["bot_offset"]
    while True:
        try:
            resp = tg_api("getUpdates", {"timeout": 5, "offset": offset, "limit": 5})
            if resp.get("ok") and resp["result"]:
                for upd in resp["result"]:
                    offset = upd["update_id"] + 1
                    state["bot_offset"] = offset
                    if "message" in upd and "text" in upd["message"]:
                        cid = str(upd["message"]["chat"]["id"])
                        txt = upd["message"]["text"]
                        print(f"  [BOT LTFM] {txt}")
                        handle_command(cid, txt)
        except: pass
        time.sleep(2)

def check_alerts(temp):
    for thr in ALERT_THRESHOLDS:
        if abs(temp - thr) <= ALERT_MARGIN:
            key = f"{thr:.1f}"
            if key not in state["alerted_thresholds"]:
                state["alerted_thresholds"].add(key)
                below, above = int(thr-0.5), int(thr+0.5)
                send_tg(TELEGRAM_CHAT_ID,
                    f"🚨 <b>LTFM Istanbul | ГРАНИЦА!</b>\n"
                    f"T = <b>{temp:.1f}°C</b> у порога {thr:.1f}°C\n"
                    f"Ниже: <b>{below}°C</b> ({POLYMARKET_ODDS.get(str(below),'?')})\n"
                    f"Выше: <b>{above}°C</b> ({POLYMARKET_ODDS.get(str(above),'?')})\n"
                    f"⚡ ДЕЙСТВУЙ!\n🔗 {RESOLUTION_URL}"
                )

# ─────────────────────────────────────────────────────────
# КОНСОЛЬ
# ─────────────────────────────────────────────────────────

def print_status(d, temp, day_max):
    pred = state.get("predicted_max")
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    spread = spread if spread is not None else "—"
    now_l = datetime.now().strftime("%H:%M:%S")
    nearest = min(ALERT_THRESHOLDS, key=lambda x: abs(temp - x))
    dist = abs(temp - nearest)
    print("\n" + "═"*56)
    print(f"  🇹🇷 LTFM Istanbul | {now_l} | {d['time_utc'] or '??'}")
    print(f"  📡 Источник: NOAA / weather.gov")
    print("═"*56)
    print(f"  🌡  T: {temp:.1f}°C | Спред: {spread}°C")
    if d["wind_kt"]: print(f"  💨 {d['wind_dir']}° {d['wind_kt']}kt" + (f" G{d['wind_gust']}kt" if d["wind_gust"] else ""))
    if d["sky"]:     print(f"  ☁️  {' '.join(d['sky'])}")
    if d["phenomena"]: print(f"  ⛈  {' '.join(d['phenomena'])}")
    print("─"*56)
    if day_max: print(f"  📈 MAX: {day_max:.1f}°C | До .5: {dist:.2f}°C ({nearest:.1f})")
    if pred:    print(f"  🧠 ПРОГНОЗ MAX: {pred:.1f}°C → {get_outcome(pred)}")
    print(f"  🎯 ИСХОД: ► {get_outcome(day_max or temp)} ◄")
    out_k = get_outcome(pred or day_max or temp).replace("°C","")
    odds = POLYMARKET_ODDS.get(out_k)
    if odds: print(f"  💰 Polymarket {out_k}°C: {odds:.0%}")
    print("═"*56)

# ─────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────

def main():
    print(f"""
╔══════════════════════════════════════════════════════╗
║   POLYMARKET MONITOR — LTFM (Istanbul)             ║
║   Источник: NOAA / weather.gov                     ║
║   Контракт: {TARGET_DATE}                          ║
╚══════════════════════════════════════════════════════╝
""")
    print("  📊 Загружаю Open-Meteo прогноз для LTFM...")
    load_model()

    threading.Thread(target=bot_listener, daemon=True).start()

    # Обновляем модель каждые 30 мин
    def refresh():
        while True:
            time.sleep(1800)
            load_model()
    threading.Thread(target=refresh, daemon=True).start()

    send_tg(TELEGRAM_CHAT_ID,
        "🇹🇷 <b>LTFM Istanbul Monitor запущен!</b>\n\n"
        f"📅 Контракт: {TARGET_DATE}\n"
        f"📡 Источник: NOAA / weather.gov\n"
        f"📊 Модель MAX: {state['model_max']:.1f}°C\n\n" if state["model_max"] else ""
        "Котировки:\n"
        + "\n".join(f"  {k}°C — {v:.0%}" for k, v in sorted(POLYMARKET_ODDS.items(), key=lambda x: -x[1] if isinstance(x[1], float) else 0))
        + "\n\nКоманды: /ltfm /ltfmanalysis /ltfmodds"
    )

    while True:
        metar_raw = fetch(METAR_URL)
        taf_raw   = fetch(TAF_URL)

        if taf_raw:
            for line in taf_raw.split("\n"):
                if "TAF" in line and STATION in line:
                    state["last_taf_raw"] = line.strip(); break

        if not metar_raw:
            print(f"  ❌ [{datetime.now().strftime('%H:%M:%S')}] Нет данных LTFM")
            time.sleep(POLL_INTERVAL); continue

        metar_line = ""
        for line in metar_raw.split("\n"):
            line = line.strip()
            if line.startswith(STATION):
                metar_line = line; break

        if not metar_line or metar_line == state["last_metar_raw"]:
            print(f"  [{datetime.now().strftime('%H:%M:%S')}] LTFM без изменений...")
            time.sleep(POLL_INTERVAL); continue

        state["last_metar_raw"] = metar_line
        d = parse_metar(metar_line)
        state["last_metar_data"] = d
        temp, precise = get_best_temp(d)
        if temp is None:
            time.sleep(POLL_INTERVAL); continue

        state["temp_history"].append((datetime.now().strftime("%H:%M"), temp))
        taf = parse_taf(state["last_taf_raw"])
        spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
        predict_max(temp, d["wind_dir"], d["wind_kt"], spread, d["phenomena"], taf.get("tx"))

        if state["day_max"] is None or temp > state["day_max"]:
            if state["day_max"] is not None:
                pred = state.get("predicted_max")
                send_tg(TELEGRAM_CHAT_ID,
                    f"📈 <b>LTFM Istanbul | НОВЫЙ MAX</b>\n"
                    f"T = <b>{temp:.1f}°C</b> (было {state['day_max']:.1f}°C)\n"
                    f"🎯 Исход: <b>{get_outcome(temp)}</b>"
                    + (f"\n🧠 Прогноз финала: <b>{get_outcome(pred)}</b>" if pred else "")
                )
            state["day_max"] = temp

        print_status(d, temp, state["day_max"])
        check_alerts(temp)
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        dm = state["day_max"]
        print(f"\n  ⏹ MAX={dm:.1f if dm else '—'}°C → {get_outcome(dm)}")
