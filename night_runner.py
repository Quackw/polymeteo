#!/usr/bin/env python3
"""
ARCH_TAG: legacy
ARCH_ROLE: legacy orchestration path that is not part of the canonical live or nightly contours.

╔══════════════════════════════════════════════════════════╗
║  POLYMETEO NIGHT RUNNER                                 ║
║  Запускает все инструменты по расписанию               ║
║  Пока ты спишь — бот работает                          ║
╚══════════════════════════════════════════════════════════╝

Расписание:
  Сейчас     → Сканер Polymarket (все контракты)
  Сейчас     → Бэктест PRO PIPELINE  
  Сейчас     → База станций
  Сейчас     → Edge Finder (анализ LLBG)
  07:00 UTC  → Утренний брифинг по всем инструментам
  Каждые 5 мин → Edge Finder (обновление)
"""

import subprocess
import sys
import time
import threading
import urllib.request
import json
import os
from datetime import datetime, timezone

from project_config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from project_paths import BASE_DIR
from project_runtime import log_event, send_telegram

BASE_DIR = str(BASE_DIR)

morning_sent = False

def send_tg(msg):
    send_telegram(msg, chat_id=TELEGRAM_CHAT_ID, source="NightRunnerTG")

def run_script(script_name):
    """Запускаем Python-скрипт."""
    path = f"{BASE_DIR}/{script_name}"
    print(f"\n  🚀 Запускаю {script_name}...")
    try:
        result = subprocess.run(
            [sys.executable, path],
            cwd=BASE_DIR,
            timeout=300,
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print(f"  ✅ {script_name} завершён")
        else:
            print(f"  ❌ Ошибка в {script_name}:\n{result.stderr[:300]}")
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        print(f"  ⏱ {script_name} превысил timeout (5 мин)")
        return False
    except Exception as e:
        log_event("NightRunner", f"run_script failed for {script_name}: {e}")
        return False


def run_data_retention_maintenance():
    """Run external/ retention safely after nightly maintenance."""
    try:
        from scripts.data_retention_job import DEFAULT_RETENTION_DAYS, run_data_retention_job

        retention_days = int(os.getenv("POLYMETEO_RETENTION_DAYS", str(DEFAULT_RETENTION_DAYS)))
        delete_enabled = os.getenv("POLYMETEO_RETENTION_DELETE", "").strip() == "1"
        result = run_data_retention_job(retention_days=retention_days, dry_run=not delete_enabled)
        mode = "delete" if delete_enabled else "dry-run"
        print(
            "  🧹 external retention "
            f"{mode}: candidates={result['candidate_count']} deleted={result['deleted_count']}"
        )
        log_event(
            "NightRunner",
            "external retention "
            f"mode={mode} candidates={result['candidate_count']} deleted={result['deleted_count']}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"data retention maintenance failed: {e}")
        print(f"  ⚠️ external retention skipped: {e}")
        return False

def night_sequence():
    """Ночная последовательность задач."""
    now = datetime.now().strftime("%H:%M")
    print(f"\n{'═'*55}")
    print(f"  🌙 НОЧНОЙ ЦИКЛ | {now}")
    print(f"{'═'*55}")

    send_tg(
        f"🌙 <b>Ночной цикл запущен ({now})</b>\n\n"
        "Выполняю:\n"
        "1️⃣ Сканер Polymarket\n"
        "2️⃣ Бэктест алгоритма\n"
        "3️⃣ Edge Finder\n"
        "4️⃣ База станций\n\n"
        "Результаты пришлю по очереди..."
    )

    # 1. Сканер
    run_script("market/polymarket_scanner.py")
    time.sleep(5)

    # 2. Бэктест
    run_script("backtest.py")
    time.sleep(5)

    # 3. Edge Finder
    run_script("edge_finder.py")
    time.sleep(5)

    # 4. База станций (генерируем JSON)
    run_script("db/stations_db.py")
    time.sleep(5)

    # 5. Heavy external data retention (dry-run unless explicitly armed).
    run_data_retention_maintenance()

    send_tg(
        "✅ <b>Ночной цикл завершён!</b>\n\n"
        "Все отчёты отправлены выше ⬆️\n"
        "Следующее обновление Edge Finder через 5 минут.\n"
        "Утренний брифинг в 10:00 по-твоему (07:00 UTC)"
    )

def morning_brief():
    """Утренний комплексный брифинг."""
    global morning_sent
    send_tg(
        "🌅 <b>ДОБРОЕ УТРО! Утренний брифинг</b>\n\n"
        "Запускаю финальный анализ перед открытием торгов...\n"
        "Жди отчёты от всех модулей 👇"
    )
    run_script("edge_finder.py")
    time.sleep(3)
    run_script("market/polymarket_scanner.py")
    morning_sent = True

def scheduler():
    """Основной планировщик задач."""
    global morning_sent

    edge_interval = 30 * 60  # каждые 30 минут (не спамить)
    last_edge = 0

    while True:
        now = datetime.now(timezone.utc)
        current_time = time.time()

        # Утренний брифинг в 07:00 UTC
        if now.hour == 7 and now.minute < 3 and not morning_sent:
            print("  🌅 Запускаю утренний брифинг...")
            threading.Thread(target=morning_brief, daemon=True).start()
        elif now.hour != 7:
            morning_sent = False

        # Edge Finder каждые 30 минут
        if current_time - last_edge >= edge_interval:
            run_script("edge_finder.py")
            last_edge = current_time

        time.sleep(30)

def main():
    print(f"""
╔══════════════════════════════════════════════════════╗
║  🌙 POLYMETEO NIGHT RUNNER                         ║
║  {datetime.now().strftime('%d.%m.%Y %H:%M')}                               ║
╚══════════════════════════════════════════════════════╝
""")

    # 1. Сразу запускаем ночной цикл
    threading.Thread(target=night_sequence, daemon=False).start()

    # 2. Запускаем планировщик (edge finder каждые 5 мин + утренний брифинг)
    time.sleep(10)  # Даём время ночному циклу стартовать
    scheduler()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  ⏹ Night Runner остановлен")
