#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║  MULTI-CITY MONITOR                                     ║
║  Следит за несколькими станциями одновременно           ║
║  Утренний брифинг по всем активным контрактам           ║
╚══════════════════════════════════════════════════════════╝

Команды боту:
  /all      — сводка по всем станциям
  /add ICAO — добавить станцию
  /remove ICAO — убрать станцию
  /status   — все текущие T
"""

import urllib.request
import json
import re
import time
import threading
from datetime import datetime, timezone

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from core.project_runtime import fetch_text, project_alerts_enabled, send_telegram, telegram_request

POLL_INTERVAL      = 120   # 2 минуты для мульти-режима
MORNING_BRIEF_UTC  = 7

# Активные станции для мониторинга
# Формат: ICAO → описание контракта
STATIONS = {
    "LLBG": "Tel Aviv — Apr 2 🔴 АКТИВНЫЙ",
    "LIMC": "Milan Malpensa",
    "LTAC": "Ankara Esenboga",
    "EGLL": "London Heathrow",
    "LFPG": "Paris CDG",
}

state = {
    "temps":       {},      # ICAO → current_temp
    "day_maxes":   {},      # ICAO → day_max
    "metars":      {},      # ICAO → last metar line
    "alerted":     set(),
    "bot_offset":  0,
    "morning_sent": False,
}

def fetch(url):
    return fetch_text(url, timeout=12, user_agent="PolyMultiBot/1.0", source="MultiHTTP")

def send_tg(chat_id, msg):
    if not project_alerts_enabled():
        return
    send_telegram(msg, chat_id=chat_id, source="MultiTG")

def tg_request(method, params):
    return telegram_request(method, params, timeout=12, source="MultiTG")

def parse_metar_temp(icao):
    url = f"https://tgftp.nws.noaa.gov/data/observations/metar/stations/{icao}.TXT"
    raw = fetch(url)
    if not raw: return None, None
    for line in raw.split("\n"):
        line = line.strip()
        if line.startswith(icao):
            m = re.search(r'\b(M?)(\d{2})/(M?)(\d{2})\b', line)
            if not m: return None, line
            t = (-1 if m.group(1)=='M' else 1) * int(m.group(2))
            rmk = re.search(r'T([01])(\d{3})([01])(\d{3})', line)
            if rmk:
                t = (-1 if rmk.group(1)=='1' else 1) * int(rmk.group(2)) / 10
            return t, line
    return None, None

def get_outcome(t):
    if t is None: return "?"
    r = round(t)
    if r <= 20: return "≤20°C"
    if r >= 30: return "≥30°C"
    return f"{r}°C"

def fetch_all_stations():
    """Опрашиваем все станции."""
    for icao in list(STATIONS.keys()):
        t, metar = parse_metar_temp(icao)
        if t is not None:
            state["temps"][icao]  = t
            state["metars"][icao] = metar
            if icao not in state["day_maxes"] or t > state["day_maxes"][icao]:
                old = state["day_maxes"].get(icao)
                state["day_maxes"][icao] = t
                if old is not None and t > old:
                    send_tg(TELEGRAM_CHAT_ID,
                        f"📈 <b>{icao} ({STATIONS[icao]}) — НОВЫЙ MAX</b>\n"
                        f"T = <b>{t:.1f}°C</b> (было {old:.1f}°C)\n"
                        f"🎯 Исход: <b>{get_outcome(t)}</b>"
                    )
        time.sleep(0.5)

def build_all_status():
    lines = [
        f"🌍 <b>МУЛЬТИ-МОНИТОР | {datetime.now().strftime('%d.%m %H:%M')}</b>",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for icao, desc in STATIONS.items():
        t = state["temps"].get(icao)
        dm = state["day_maxes"].get(icao)
        t_str = f"{t:.1f}°C" if t is not None else "—"
        dm_str = f"MAX:{dm:.1f}°C" if dm is not None else ""
        outcome = get_outcome(dm if dm else t)
        lines.append(f"🛫 <b>{icao}</b> ({desc})\n   T={t_str} {dm_str} → <b>{outcome}</b>")
    return "\n".join(lines)

def build_morning_brief():
    lines = [
        f"🌅 <b>УТРЕННИЙ БРИФИНГ — {datetime.now().strftime('%d.%m.%Y')}</b>",
        "Данные по всем активным контрактам:",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
    ]
    for icao, desc in STATIONS.items():
        t = state["temps"].get(icao)
        t_str = f"{t:.1f}°C" if t is not None else "нет данных"
        lines += [
            f"\n🛫 <b>{icao} — {desc}</b>",
            f"   Текущая T: {t_str} | Прогноз: —",
            f"   🎯 Исход: {get_outcome(t)}",
        ]
    lines += [
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        "Команды: /all /status\n/add ICAO — добавить станцию",
    ]
    return "\n".join(lines)

def handle_command(chat_id, text):
    parts = text.strip().split()
    cmd = parts[0].lower()

    if cmd in ["/start", "/help"]:
        send_tg(chat_id,
            "🌍 <b>Multi-City Monitor</b>\n\n"
            "/all — сводка по всем станциям\n"
            "/status — то же самое\n"
            "/add ICAO — добавить (пример: /add EGLL)\n"
            "/remove ICAO — убрать станцию\n"
            "/list — список активных станций"
        )

    elif cmd in ["/all", "/status"]:
        send_tg(chat_id, build_all_status())

    elif cmd == "/list":
        lines = ["📡 <b>Активные станции:</b>"]
        for icao, desc in STATIONS.items():
            lines.append(f"• {icao} — {desc}")
        send_tg(chat_id, "\n".join(lines))

    elif cmd == "/add" and len(parts) > 1:
        icao = parts[1].upper()
        if icao not in STATIONS:
            STATIONS[icao] = icao
            send_tg(chat_id, f"✅ Добавлена станция <b>{icao}</b>\nДанные появятся через 2 минуты.")
        else:
            send_tg(chat_id, f"ℹ️ {icao} уже отслеживается")

    elif cmd == "/remove" and len(parts) > 1:
        icao = parts[1].upper()
        if icao in STATIONS:
            del STATIONS[icao]
            send_tg(chat_id, f"✅ Станция <b>{icao}</b> удалена")
        else:
            send_tg(chat_id, f"❌ Станция {icao} не найдена")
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

def morning_brief_thread():
    while True:
        now = datetime.now(timezone.utc)
        if now.hour == MORNING_BRIEF_UTC and now.minute < 3 and not state["morning_sent"]:
            print("  🌅 Утренний брифинг (мульти)...")
            send_tg(TELEGRAM_CHAT_ID, build_morning_brief())
            state["morning_sent"] = True
        elif now.hour != MORNING_BRIEF_UTC:
            state["morning_sent"] = False
        time.sleep(60)

def main():
    print("""
╔══════════════════════════════════════════════════════╗
║  MULTI-CITY MONITOR                                 ║
╚══════════════════════════════════════════════════════╝
""")
    threading.Thread(target=bot_listener,      daemon=True).start()
    threading.Thread(target=morning_brief_thread, daemon=True).start()

    send_tg(TELEGRAM_CHAT_ID,
        "🌍 <b>Multi-City Monitor запущен!</b>\n"
        f"Слежу за {len(STATIONS)} станциями.\n"
        "Команды: /all /add /remove /list"
    )

    while True:
        print(f"  [{datetime.now().strftime('%H:%M:%S')}] Опрашиваю {len(STATIONS)} станций...")
        fetch_all_stations()

        print("─" * 50)
        for icao in STATIONS:
            t = state["temps"].get(icao)
            dm = state["day_maxes"].get(icao)
            print(f"  {icao}: T={t:.1f if t else '—'}°C  MAX={dm:.1f if dm else '—'}°C  → {get_outcome(dm or t)}")

        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  ⏹ Остановлен")
