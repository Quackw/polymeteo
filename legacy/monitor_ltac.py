#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║   POLYMARKET MONITOR — LTAC (Ankara Esenboga)           ║
║   Источник расчёта: Weather Underground (WU)            ║
║   Контракт: Highest temperature in Ankara on Apr 2      ║
╚══════════════════════════════════════════════════════════╝

⚠️  КРИТИЧНО: Polymarket использует Weather Underground,
    а НЕ NOAA/METAR! Это другой источник данных!
    URL: https://www.wunderground.com/history/daily/tr/çubuk/LTAC

Котировки Polymarket (на момент создания):
  17°C — 44% (ФАВОРИТ)
  16°C — 20%
  18°C — 17%
  15°C — 12%
  14°C — 6%
  19°C — 4%
  ≥20°C — 1%

Telegram команды:
  /status   — текущая T и дневной MAX
  /analysis — разбор по PRO PIPELINE v3.0
  /odds     — текущие котировки и рекомендация
  /help     — список команд
"""

import urllib.request
import urllib.parse
import re
import time
import json
import threading
from datetime import datetime, timezone

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from core.project_runtime import fetch_text, project_alerts_enabled, send_telegram, telegram_request
from forecast.project_weather import compute_spread, round_half_up

# ─────────────────────────────────────────────────────────
# НАСТРОЙКИ
# ─────────────────────────────────────────────────────────

STATION             = "LTAC"
TARGET_DATE         = "2026-04-02"

ALERT_THRESHOLDS    = [13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5]
ALERT_MARGIN        = 0.3
POLL_INTERVAL       = 60
MORNING_BRIEF_UTC   = 7

# Котировки Polymarket (обновляй вручную)
POLYMARKET_ODDS = {
    "14": 0.06,
    "15": 0.12,
    "16": 0.20,
    "17": 0.44,
    "18": 0.17,
    "19": 0.04,
    "≥20": 0.01,
}

METAR_URL = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{STATION}.TXT"
TAF_URL   = f"https://tgftp.nws.noaa.gov/data/forecasts/taf/stations/{STATION}.TXT"
WU_URL    = f"https://www.wunderground.com/history/daily/tr/%C3%A7ubuk/LTAC"

state = {
    "day_max":              None,
    "last_metar_raw":       "",
    "last_metar_data":      None,
    "last_taf_raw":         "",
    "alerted_thresholds":   set(),
    "bot_offset":           0,
    "morning_brief_sent":   False,
    "temp_history":         [],
}

# ─────────────────────────────────────────────────────────
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ─────────────────────────────────────────────────────────

def fetch_url(url):
    return fetch_text(url, timeout=15, user_agent="PolymeteoXBot/2.0", source="LTACHTTP", strip=True)

def tg_request(method, params):
    timeout = 15 if method == "getUpdates" else 10
    return telegram_request(method, params, timeout=timeout, source="LTACTG")

def send_tg(chat_id, msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=chat_id, source="LTACTG")

# ─────────────────────────────────────────────────────────
# ПАРСИНГ METAR + TAF
# ─────────────────────────────────────────────────────────

def parse_metar(raw):
    d = {
        "raw": raw, "time_utc": None,
        "temp_c": None, "temp_c_precise": None,
        "dewpoint_c": None,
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

def parse_taf(taf_raw):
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
    if r >= 20: return "≥20°C"
    if r <= 13: return "≤13°C"
    return f"{r}°C"

# ─────────────────────────────────────────────────────────
# PRO PIPELINE v3.0 + WU ИСТОЧНИК
# ─────────────────────────────────────────────────────────

def build_analysis(d, taf_raw, day_max):
    temp, precise = get_best_temp(d)
    outcome = get_outcome(day_max if day_max else temp)
    taf = parse_taf(taf_raw) if taf_raw else {}
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    now_str = datetime.now().strftime("%d.%m.%Y %H:%M")

    if spread is None:    spread_comm = "—"
    elif spread >= 12:    spread_comm = "🔥 Сухой воздух — потенциал прогрева высокий"
    elif spread >= 6:     spread_comm = "⚡ Умеренный — прогрев возможен"
    else:                 spread_comm = "💧 Влажный — Latent Heat Trap активен"

    sky_str = " ".join(d["sky"]) if d["sky"] else ("CAVOK ✅" if d["cavok"] else "—")
    if d["cavok"]: insol = "✅ CAVOK — полная инсоляция"
    elif any(x in sky_str for x in ["BKN","OVC"]): insol = "⚠️ Плотная облачность — прогрев под угрозой"
    else: insol = "🌤 Переменная — риск прострела к .5"

    wind_str = f"{d['wind_dir']}° {d['wind_kt']}kt" if d["wind_kt"] else "штиль"
    if d["wind_gust"]: wind_str += f" G{d['wind_gust']}kt"
    ph_str = " ".join(d["phenomena"]) if d["phenomena"] else "нет осадков ✅"

    # Ближайшая граница .5
    risk_05 = "✅ Вдали от границ"
    if temp:
        for thr in ALERT_THRESHOLDS:
            if abs(temp - thr) < 0.6:
                below, above = int(thr-0.5), int(thr+0.5)
                risk_05 = f"🚨 T={temp:.1f}°C близко к {thr:.1f}°C → {below}°C или {above}°C"
                break

    # Котировки vs прогноз
    predicted_outcome = get_outcome(taf.get("tx", temp))
    predicted_key = str(round_half_up(taf.get("tx", temp if temp else 17)))
    market_price = POLYMARKET_ODDS.get(predicted_key, "?")
    edge_comment = ""
    if isinstance(market_price, float):
        if market_price > 0.5:
            edge_comment = f"⚠️ Рынок ПЕРЕОЦЕНИВАЕТ {predicted_key}°C ({market_price:.0%}) — возможна арбитражная ситуация"
        elif market_price < 0.2:
            edge_comment = f"💡 Рынок НЕДООЦЕНИВАЕТ {predicted_key}°C ({market_price:.0%}) — есть потенциальный edge!"

    lines = [
        f"🌍 <b>LTAC — Ankara | PRO PIPELINE v3.0</b>",
        f"⚠️ ИСТОЧНИК РАСЧЁТА: <b>Weather Underground</b>",
        f"📅 {now_str} | {d['time_utc'] or '—'}",
        f"\n<code>{d['raw']}</code>",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        "🌡 <b>ТЕКУЩЕЕ СОСТОЯНИЕ</b>",
        f"  T: <b>{temp:.1f}°C</b> ({temp*9/5+32:.1f}°F)" + (" [RMK✅]" if precise else " [округл.]"),
    ]
    if d["dewpoint_c"]: lines.append(f"  Td: {d['dewpoint_c']}°C | Спред ΔT: <b>{spread}°C</b>")
    if d["qnh_hpa"]:    lines.append(f"  QNH: {d['qnh_hpa']} hPa")
    lines += [
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        "⚙️ <b>АНАЛИЗ</b>",
        f"\n🔸 А. Термодинамика: {spread_comm}",
        f"🔸 Б. Ветер: {wind_str}",
        f"🔸 В. Осадки: {ph_str}",
    ]
    if d["phenomena"]: lines.append("   ⚠️ Мокрая поверхность — блокировка прогрева!")
    lines += [
        f"🔸 Г. Инсоляция ({sky_str}): {insol}",
        f"🔸 Д. Риск .5: {risk_05}",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    if taf.get("tx"): lines.append(f"📋 TAF TX: <b>{taf['tx']}°C</b> в {taf['tx_time']}Z")
    if taf.get("tn"): lines.append(f"📋 TAF TN: {taf['tn']}°C в {taf['tn_time']}Z")
    if day_max:        lines.append(f"\n📈 Дневной MAX: <b>{day_max:.1f}°C</b>")
    lines.append(f"\n🎯 <b>ИСХОД WU: ► {outcome} ◄</b>")

    if edge_comment:
        lines.append(f"\n💰 {edge_comment}")

    lines.append(f"\n🔗 {WU_URL}")
    return "\n".join(lines)

def build_odds_message(temp, day_max):
    """Сравниваем текущую T с котировками Polymarket."""
    outcome = get_outcome(day_max if day_max else temp)
    outcome_key = outcome.replace("°C","").replace("≥","").replace("≤","")

    lines = [
        f"💰 <b>LTAC Ankara — Котировки vs реальная T</b>",
        f"📅 {datetime.now().strftime('%d.%m %H:%M')} | T={temp:.1f}°C | MAX={day_max:.1f if day_max else '—'}°C",
        f"\n🎯 Текущий прогнозный исход: <b>{outcome}</b>",
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        "<b>Котировки Polymarket:</b>",
    ]

    for key, price in sorted(POLYMARKET_ODDS.items(), key=lambda x: float(x[1]) if isinstance(x[1], float) else 0, reverse=True):
        marker = " ◄ ТЕКУЩИЙ" if key == outcome_key or f"≥{key}" == outcome else ""
        bar = "█" * int(price * 20)
        lines.append(f"  {key}°C: {price:.0%} {bar}{marker}")

    # Рекомендация
    current_price = POLYMARKET_ODDS.get(outcome_key, None)
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    if current_price:
        if current_price >= 0.44:
            lines.append(f"💡 Рынок уже заложил {outcome} — цена высокая ({current_price:.0%}). Осторожно!")
        elif current_price <= 0.15:
            lines.append(f"🚀 Потенциальный edge! Рынок даёт {outcome} только {current_price:.0%}, хотя T уже там!")
        else:
            lines.append(f"⚡ Нейтральная зона. {outcome} торгуется по {current_price:.0%}.")

    return "\n".join(lines)

# ─────────────────────────────────────────────────────────
# БОТ
# ─────────────────────────────────────────────────────────

def handle_command(chat_id, text):
    cmd = text.strip().lower().split()[0]
    d  = state["last_metar_data"]
    dm = state["day_max"]

    if cmd in ["/help", "/start"]:
        send_tg(chat_id,
            "🤖 <b>LTAC Ankara Monitor</b>\n\n"
            "⚠️ Источник: <b>Weather Underground</b>\n\n"
            "/status — текущая T и MAX\n"
            "/analysis — PRO PIPELINE v3.0\n"
            "/odds — котировки vs реальная T\n"
            "/help — это сообщение"
        )
    elif cmd == "/status":
        if not d:
            send_tg(chat_id, "⏳ Загружаю данные..."); return
        temp, precise = get_best_temp(d)
        send_tg(chat_id,
            f"🛫 <b>LTAC | {d['time_utc']}</b>\n"
            f"⚠️ Источник: Weather Underground\n\n"
            f"🌡 T: <b>{temp:.1f}°C</b>" + (" ✅RMK" if precise else " ⚠️окр.") + "\n"
            + (f"📈 MAX: <b>{dm:.1f}°C</b>\n" if dm else "")
            + f"\n🎯 Исход WU: <b>{get_outcome(dm if dm else temp)}</b>"
        )
    elif cmd == "/analysis":
        if not d:
            send_tg(chat_id, "⏳ Загружаю данные..."); return
        send_tg(chat_id, build_analysis(d, state["last_taf_raw"], dm))
    elif cmd == "/odds":
        if not d:
            send_tg(chat_id, "⏳ Загружаю данные..."); return
        temp, _ = get_best_temp(d)
        send_tg(chat_id, build_odds_message(temp, dm))
    else:
        send_tg(chat_id, "❓ /help — список команд")

def bot_listener():
    offset = state["bot_offset"]
    while True:
        try:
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
        except:
            pass
        time.sleep(2)

def morning_briefing():
    while True:
        now = datetime.now(timezone.utc)
        if now.hour == MORNING_BRIEF_UTC and now.minute < 2 and not state["morning_brief_sent"]:
            d = state["last_metar_data"]
            if d:
                temp, _ = get_best_temp(d)
                msg = "🌅 <b>Утренний брифинг — LTAC Ankara</b>\n"
                msg += build_analysis(d, state["last_taf_raw"], state["day_max"])
                msg += "\n\n" + build_odds_message(temp, state["day_max"])
                send_tg(TELEGRAM_CHAT_ID, msg)
                state["morning_brief_sent"] = True
        elif now.hour != MORNING_BRIEF_UTC:
            state["morning_brief_sent"] = False
        time.sleep(60)

# ─────────────────────────────────────────────────────────
# КОНСОЛЬНЫЙ ВЫВОД
# ─────────────────────────────────────────────────────────

def print_status(d, temp, precise, day_max):
    now_l = datetime.now().strftime("%H:%M:%S")
    spread = compute_spread(d["temp_c_precise"] if d["temp_c_precise"] is not None else d["temp_c"], d["dewpoint_c_precise"] if d["dewpoint_c_precise"] is not None else d["dewpoint_c"])
    spread = spread if spread is not None else "—"
    outcome = get_outcome(day_max if day_max else temp)
    nearest = min(ALERT_THRESHOLDS, key=lambda x: abs(temp - x))
    dist = abs(temp - nearest)
    print("\n" + "═"*56)
    print(f"  🛫 LTAC Ankara | {now_l} | {d['time_utc'] or '??'}")
    print(f"  ⚠️  Источник расчёта: Weather Underground")
    print("═"*56)
    print(f"  🌡  T: {temp:.1f}°C ({temp*9/5+32:.1f}°F)" + (" [RMK]" if precise else ""))
    if d["dewpoint_c"]: print(f"  💧 Td: {d['dewpoint_c']}°C | Спред: {spread}°C")
    if d["qnh_hpa"]:    print(f"  🔵 QNH: {d['qnh_hpa']} hPa")
    if d["wind_kt"]:    print(f"  💨 Ветер: {d['wind_dir']}° {d['wind_kt']}kt" + (f" G{d['wind_gust']}kt" if d["wind_gust"] else ""))
    if d["sky"]:        print(f"  ☁️  {' '.join(d['sky'])}")
    if d["phenomena"]:  print(f"  ⛈  {' '.join(d['phenomena'])}")
    print("─"*56)
    if day_max:
        print(f"  📈 ДНЕВНОЙ MAX: {day_max:.1f}°C | До .5: {dist:.2f}°C ({nearest:.1f})")
    print(f"  🎯 ИСХОД WU: ► {outcome} ◄")
    # Котировка
    out_key = str(round_half_up(day_max if day_max else temp))
    odds = POLYMARKET_ODDS.get(out_key, "?")
    print(f"  💰 Polymarket: {out_key}°C = {odds:.0%}" if isinstance(odds, float) else f"  💰 Polymarket: {odds}")
    print("═"*56)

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
                    f"🚨 <b>LTAC | ГРАНИЦА POLYMARKET!</b>\n"
                    f"T = <b>{temp:.1f}°C</b> | Граница: <b>{thr:.1f}°C</b>\n"
                    f"Ниже → <b>{below}°C</b> ({POLYMARKET_ODDS.get(str(below), '?')})\n"
                    f"Выше → <b>{above}°C</b> ({POLYMARKET_ODDS.get(str(above), '?')})\n\n"
                    f"⚡ <b>ДЕЙСТВУЙ НЕМЕДЛЕННО!</b>\n"
                    f"🔗 Источник: Weather Underground"
                )

# ─────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────

def main():
    print(f"""
╔══════════════════════════════════════════════════════╗
║   POLYMARKET MONITOR — LTAC (Ankara)               ║
║   Источник: Weather Underground                    ║
║   Контракт: {TARGET_DATE}                          ║
╚══════════════════════════════════════════════════════╝
""")
    threading.Thread(target=bot_listener,   daemon=True).start()
    threading.Thread(target=morning_briefing, daemon=True).start()

    send_tg(TELEGRAM_CHAT_ID,
        "🇹🇷 <b>LTAC Ankara Monitor запущен!</b>\n\n"
        f"📅 Контракт: {TARGET_DATE}\n"
        "⚠️ Источник: <b>Weather Underground</b>\n"
        "🌡 Прогноз рынка: 17°C (44%) — фаворит\n\n"
        "Котировки:\n"
        + "\n".join(f"  {k}°C — {v:.0%}" for k, v in sorted(POLYMARKET_ODDS.items(), key=lambda x: -x[1] if isinstance(x[1], float) else 0))
        + "\n\nКоманды: /status /analysis /odds /help"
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

        if not metar_line or metar_line == state["last_metar_raw"]:
            print(f"  [{datetime.now().strftime('%H:%M:%S')}] Нет изменений (LTAC)...")
            time.sleep(POLL_INTERVAL); continue

        state["last_metar_raw"] = metar_line
        d = parse_metar(metar_line)
        state["last_metar_data"] = d
        temp, precise = get_best_temp(d)

        if temp is None:
            time.sleep(POLL_INTERVAL); continue

        ts = datetime.now().strftime("%H:%M")
        state["temp_history"].append((ts, temp))

        if state["day_max"] is None or temp > state["day_max"]:
            if state["day_max"] is not None:
                out_key = str(round_half_up(temp))
                odds = POLYMARKET_ODDS.get(out_key, "?")
                send_tg(TELEGRAM_CHAT_ID,
                    f"📈 <b>LTAC | НОВЫЙ ДНЕВНОЙ MAX</b>\n"
                    f"T = <b>{temp:.1f}°C</b> (было {state['day_max']:.1f}°C)\n"
                    f"🎯 Исход WU: <b>{get_outcome(temp)}</b>\n"
                    f"💰 Polymarket: {out_key}°C = {odds:.0%}" if isinstance(odds, float) else ""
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
        print(f"\n\n  ⏹  Остановлен. MAX: {dm:.1f if dm else '—'}°C → {get_outcome(dm)}\n")
