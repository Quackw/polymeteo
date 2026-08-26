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
from core.project_runtime import log_event, project_alerts_enabled, send_telegram

BASE_DIR = str(BASE_DIR)

morning_sent = False

def send_tg(msg):
    if not project_alerts_enabled():
        log_event("NightRunner", "telegram announcement skipped: alerts_disabled")
        return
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


def run_model_weight_recalibration_maintenance():
    """Refresh dynamic model weights and prove coverage before live can trust them."""
    try:
        from scripts.nightly_model_weight_refresh import run_nightly_model_weight_refresh

        result = run_nightly_model_weight_refresh()
        summary = result.get("summary") if isinstance(result.get("summary"), dict) else {}
        print(
            "  ⚖️ model weights refresh: "
            f"status={result.get('status')} cities={summary.get('runtime_city_count')} "
            f"weighted={summary.get('dynamic_weighted_cities')} "
            f"fallback={summary.get('dynamic_fallback_cities')} "
            f"missing={summary.get('dynamic_missing_cities')}"
        )
        log_event(
            "NightRunner",
            "model weights refresh "
            f"status={result.get('status')} cities={summary.get('runtime_city_count')} "
            f"weighted={summary.get('dynamic_weighted_cities')} "
            f"fallback={summary.get('dynamic_fallback_cities')} "
            f"missing={summary.get('dynamic_missing_cities')}",
        )
        return result.get("status") == "pass"
    except Exception as e:
        log_event("NightRunner", f"model weights refresh failed: {e}")
        print(f"  ⚠️ model weights refresh skipped: {e}")
        return False


def run_source_passport_audit_maintenance():
    """Refresh source-passport coverage for runtime cities."""
    try:
        from scripts.source_passport_audit import run_source_passport_audit

        result = run_source_passport_audit()
        print(
            "  🧭 source passport audit: "
            f"cities={result.get('city_count')} "
            f"missing_required={result.get('missing_required_model_city_count')}"
        )
        log_event(
            "NightRunner",
            "source passport audit "
            f"cities={result.get('city_count')} "
            f"missing_required={result.get('missing_required_model_city_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"source passport audit failed: {e}")
        print(f"  ⚠️ source passport audit skipped: {e}")
        return False


def run_qrf_feature_logging_maintenance():
    """Build shadow QRF feature rows from archived backtest snapshots."""
    try:
        from scripts.qrf_feature_logger import run_qrf_feature_logging

        result = run_qrf_feature_logging()
        print(
            "  🧠 QRF feature log: "
            f"rows={result.get('row_count')} resolved={result.get('resolved_count')} "
            f"exact={result.get('exact_count')}"
        )
        log_event(
            "NightRunner",
            "QRF feature log "
            f"rows={result.get('row_count')} resolved={result.get('resolved_count')} "
            f"exact={result.get('exact_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"QRF feature logging failed: {e}")
        print(f"  ⚠️ QRF feature logging skipped: {e}")
        return False


def run_weather_core_feature_logging_maintenance():
    """Build market-free weather core rows from archived backtest snapshots."""
    try:
        from scripts.weather_core_feature_logger import run_weather_core_feature_logging

        result = run_weather_core_feature_logging()
        print(
            "  🌦 weather core feature log: "
            f"rows={result.get('row_count')} resolved={result.get('resolved_count')} "
            f"exact={result.get('exact_hit_count')}"
        )
        log_event(
            "NightRunner",
            "weather core feature log "
            f"rows={result.get('row_count')} resolved={result.get('resolved_count')} "
            f"exact={result.get('exact_hit_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"weather core feature logging failed: {e}")
        print(f"  ⚠️ weather core feature logging skipped: {e}")
        return False


def run_exact_bucket_reliability_maintenance():
    """Build exact-bucket reliability diagnostics after QRF features refresh."""
    try:
        from scripts.polymeteo_exact_bucket_reliability import run_exact_bucket_reliability

        result = run_exact_bucket_reliability()
        strict = result.get("strict_exact_rows")
        all_rows = result.get("all_exact_rows")
        hit_rate = (result.get("strict_metrics") or {}).get("hit_rate")
        hit_text = f"{float(hit_rate) * 100:.1f}%" if hit_rate is not None else "n/a"
        print(
            "  🎯 exact bucket reliability: "
            f"strict={strict} all={all_rows} hit={hit_text}"
        )
        log_event(
            "NightRunner",
            "exact bucket reliability "
            f"strict={strict} all={all_rows} hit={hit_text}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"exact bucket reliability failed: {e}")
        print(f"  ⚠️ exact bucket reliability skipped: {e}")
        return False


def run_raw_metar_touch_audit_maintenance():
    """Check whether raw METAR upper-bucket touches later confirm or fail."""
    try:
        from scripts.raw_metar_touch_audit import run_raw_metar_touch_audit

        result = run_raw_metar_touch_audit()
        hit_rate = result.get("resolved_hit_rate")
        hit_text = f"{float(hit_rate) * 100:.1f}%" if hit_rate is not None else "n/a"
        print(
            "  🟡 raw METAR touch audit: "
            f"events={result.get('event_count')} resolved={result.get('resolved_count')} "
            f"confirmed={result.get('confirmed_count')} false={result.get('false_alarm_count')} "
            f"hit={hit_text}"
        )
        log_event(
            "NightRunner",
            "raw METAR touch audit "
            f"events={result.get('event_count')} resolved={result.get('resolved_count')} "
            f"confirmed={result.get('confirmed_count')} false={result.get('false_alarm_count')} "
            f"hit={hit_text}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"raw METAR touch audit failed: {e}")
        print(f"  ⚠️ raw METAR touch audit skipped: {e}")
        return False


def run_anti_upper_neighbor_audit_maintenance():
    """Check whether the anti-upper-neighbor guard saved or blocked entries."""
    try:
        from scripts.anti_upper_neighbor_audit import run_anti_upper_neighbor_audit

        result = run_anti_upper_neighbor_audit()
        save_rate = result.get("resolved_save_rate")
        save_text = f"{float(save_rate) * 100:.1f}%" if save_rate is not None else "n/a"
        print(
            "  🛑 anti-upper-neighbor audit: "
            f"events={result.get('event_count')} resolved={result.get('resolved_count')} "
            f"saved={result.get('saved_bad_entry_count')} save={save_text}"
        )
        log_event(
            "NightRunner",
            "anti-upper-neighbor audit "
            f"events={result.get('event_count')} resolved={result.get('resolved_count')} "
            f"saved={result.get('saved_bad_entry_count')} save={save_text}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"anti-upper-neighbor audit failed: {e}")
        print(f"  ⚠️ anti-upper-neighbor audit skipped: {e}")
        return False


def run_card_signal_scoreboard_maintenance():
    """Build daily scoreboard for card signals versus latest outcomes."""
    try:
        from scripts.card_signal_scoreboard import run_card_signal_scoreboard

        result = run_card_signal_scoreboard()
        print(
            "  🧾 card signal scoreboard: "
            f"date={result.get('date')} cities={result.get('city_count')} "
            f"problems={result.get('problem_city_count')}"
        )
        log_event(
            "NightRunner",
            "card signal scoreboard "
            f"date={result.get('date')} cities={result.get('city_count')} "
            f"problems={result.get('problem_city_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"card signal scoreboard failed: {e}")
        print(f"  ⚠️ card signal scoreboard skipped: {e}")
        return False


def run_operator_daily_market_report_maintenance():
    """Build readable daily operator lesson draft from snapshots."""
    try:
        from scripts.operator_daily_market_report import run_operator_daily_market_report

        result = run_operator_daily_market_report()
        print(
            "  🧾 operator daily report: "
            f"date={result.get('date')} cities={result.get('city_count')} "
            f"snapshots={result.get('snapshot_count')}"
        )
        log_event(
            "NightRunner",
            "operator daily report "
            f"date={result.get('date')} cities={result.get('city_count')} "
            f"snapshots={result.get('snapshot_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"operator daily report failed: {e}")
        print(f"  ⚠️ operator daily report skipped: {e}")
        return False


def run_weather_core_scoreboard_maintenance():
    """Build weather-only core diagnostics without Polymarket prices."""
    try:
        from scripts.polymeteo_weather_core_scoreboard import run_weather_core_scoreboard

        result = run_weather_core_scoreboard()
        core = (result.get("overall") or {}).get("core_blend") or {}
        hit_rate = core.get("exact_bucket_hit_rate")
        mae = core.get("mae_c")
        hit_text = f"{float(hit_rate) * 100:.1f}%" if hit_rate is not None else "n/a"
        mae_text = f"{float(mae):.2f}C" if mae is not None else "n/a"
        print(
            "  🌦 weather core scoreboard: "
            f"snapshots={result.get('strict_snapshot_count')} hit={hit_text} mae={mae_text}"
        )
        log_event(
            "NightRunner",
            "weather core scoreboard "
            f"snapshots={result.get('strict_snapshot_count')} hit={hit_text} mae={mae_text}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"weather core scoreboard failed: {e}")
        print(f"  ⚠️ weather core scoreboard skipped: {e}")
        return False


def run_weather_core_calibration_maintenance():
    """Build weather-only confidence calibration diagnostics."""
    try:
        from scripts.weather_core_calibration_report import run_weather_core_calibration_report

        result = run_weather_core_calibration_report()
        print(
            "  📏 weather core calibration: "
            f"resolved={result.get('resolved_count')}"
        )
        log_event(
            "NightRunner",
            f"weather core calibration resolved={result.get('resolved_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"weather core calibration failed: {e}")
        print(f"  ⚠️ weather core calibration skipped: {e}")
        return False


def run_weather_core_bias_corrections_maintenance():
    """Build city/regime weather-core bias corrections in shadow mode."""
    try:
        from scripts.weather_core_bias_corrections import run_weather_core_bias_corrections

        result = run_weather_core_bias_corrections()
        print(
            "  🧭 weather core bias corrections: "
            f"training={result.get('training_row_count')} cities={result.get('city_count')} "
            f"corrections={result.get('correction_count')}"
        )
        log_event(
            "NightRunner",
            "weather core bias corrections "
            f"training={result.get('training_row_count')} cities={result.get('city_count')} "
            f"corrections={result.get('correction_count')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"weather core bias corrections failed: {e}")
        print(f"  ⚠️ weather core bias corrections skipped: {e}")
        return False


def run_herbie_probability_closeout_maintenance():
    """Rebuild Herbie bucket probabilities and score them after closeout snapshots."""
    try:
        from scripts.polymeteo_2_0_herbie_bucket_probabilities import run_herbie_bucket_probabilities
        from scripts.polymeteo_2_0_herbie_probability_scoreboard import run_herbie_probability_scoreboard

        probability_result = run_herbie_bucket_probabilities()
        if int(probability_result.get("surface_count") or 0) <= 0:
            print(
                "  ⚠️ Herbie probability closeout skipped: "
                f"no fresh probability surfaces from {probability_result.get('source_path')}"
            )
            log_event(
                "NightRunner",
                "Herbie probability closeout skipped: "
                f"no fresh probability surfaces from {probability_result.get('source_path')}",
            )
            return False
        scoreboard_result = run_herbie_probability_scoreboard()
        hit_rate = scoreboard_result.get("top_hit_rate_confirmed")
        hit_text = f"{float(hit_rate) * 100:.1f}%" if hit_rate is not None else "n/a"
        print(
            "  🧪 Herbie probability closeout: "
            f"surfaces={probability_result.get('surface_count')} "
            f"rows={scoreboard_result.get('row_count')} "
            f"confirmed={scoreboard_result.get('confirmed_count')} hit={hit_text}"
        )
        log_event(
            "NightRunner",
            "Herbie probability closeout "
            f"surfaces={probability_result.get('surface_count')} "
            f"rows={scoreboard_result.get('row_count')} "
            f"confirmed={scoreboard_result.get('confirmed_count')} hit={hit_text}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"Herbie probability closeout failed: {e}")
        print(f"  ⚠️ Herbie probability closeout skipped: {e}")
        return False


def run_herbie_historical_backfill_maintenance():
    """Backfill a small number of historical Herbie cycles in shadow mode."""
    try:
        venv_python = "/Users/mac/.venvs/polymeteo2/bin/python"
        python_bin = venv_python if os.path.exists(venv_python) else sys.executable
        script_path = os.path.join(BASE_DIR, "scripts", "polymeteo_2_0_herbie_historical_backfill.py")
        env = dict(os.environ)
        env.setdefault("PYTHONPYCACHEPREFIX", "/private/tmp/polymeteo_pycache")
        result = subprocess.run(
            [
                python_bin,
                script_path,
                "--max-batches",
                "2",
                "--cycle-hours",
                "0,6,12,18",
                "--metadata-retries",
                "2",
            ],
            cwd=BASE_DIR,
            timeout=1200,
            capture_output=True,
            text=True,
            env=env,
        )
        output = (result.stdout or result.stderr or "").strip().splitlines()
        line = output[-1] if output else f"exit={result.returncode}"
        if result.returncode != 0:
            raise RuntimeError(line)
        print(
            "  🧊 Herbie historical backfill: "
            f"{line}"
        )
        log_event(
            "NightRunner",
            f"Herbie historical backfill {line}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"Herbie historical backfill failed: {e}")
        print(f"  ⚠️ Herbie historical backfill skipped: {e}")
        return False


def run_historical_replay_maintenance():
    """Join historical snapshots, Herbie probabilities, and operator lessons."""
    try:
        from scripts.polymeteo_2_0_historical_replay import run_historical_replay

        result = run_historical_replay()
        print(
            "  🧬 historical replay: "
            f"rows={result.get('row_count')} herbie={result.get('with_herbie')} "
            f"scored={result.get('scored')} report={result.get('md_path')}"
        )
        log_event(
            "NightRunner",
            "historical replay "
            f"rows={result.get('row_count')} herbie={result.get('with_herbie')} "
            f"scored={result.get('scored')}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"historical replay failed: {e}")
        print(f"  ⚠️ historical replay skipped: {e}")
        return False


def run_strategy_branch_report_maintenance():
    """Build hypothetical strategy branches from replay and scoreboards."""
    try:
        from scripts.polymeteo_2_0_strategy_branch_report import run_strategy_branch_report

        result = run_strategy_branch_report()
        branches = result.get("branches") or []
        print(
            "  🧭 strategy branch report: "
            f"branches={len(branches)} report={result.get('output_paths', {}).get('markdown')}"
        )
        log_event(
            "NightRunner",
            f"strategy branch report branches={len(branches)}",
        )
        return True
    except Exception as e:
        log_event("NightRunner", f"strategy branch report failed: {e}")
        print(f"  ⚠️ strategy branch report skipped: {e}")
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
    run_script("legacy/backtest.py")
    time.sleep(5)

    # 3. Edge Finder
    run_script("legacy/edge_finder.py")
    time.sleep(5)

    # 4. База станций (генерируем JSON)
    run_script("db/stations_db.py")
    time.sleep(5)

    # 5. Heavy external data retention (dry-run unless explicitly armed).
    run_data_retention_maintenance()

    # 6. Shadow model learning artifacts. These are reports/logs only.
    run_model_weight_recalibration_maintenance()
    run_source_passport_audit_maintenance()
    run_weather_core_feature_logging_maintenance()
    run_qrf_feature_logging_maintenance()
    run_weather_core_scoreboard_maintenance()
    run_weather_core_calibration_maintenance()
    run_weather_core_bias_corrections_maintenance()
    run_herbie_historical_backfill_maintenance()
    run_herbie_probability_closeout_maintenance()
    run_exact_bucket_reliability_maintenance()
    run_raw_metar_touch_audit_maintenance()
    run_anti_upper_neighbor_audit_maintenance()
    run_card_signal_scoreboard_maintenance()
    run_operator_daily_market_report_maintenance()
    run_historical_replay_maintenance()
    run_strategy_branch_report_maintenance()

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
    run_script("legacy/edge_finder.py")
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
            run_script("legacy/edge_finder.py")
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
