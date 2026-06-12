from datetime import datetime, timezone
from typing import Callable, Dict


def build_status_message(
    *,
    stations: Dict,
    state: Dict,
    bot_state: Dict,
    temp_formatter: Callable,
    build_runtime_status_snapshots_fn: Callable,
    render_status_report_fn: Callable,
    time_fn: Callable,
) -> str:
    now_ts = time_fn()
    uptime = int((now_ts - bot_state.get("startup_ts", now_ts)) / 60)
    status_rows = build_runtime_status_snapshots_fn(stations, state, temp_formatter)
    return render_status_report_fn(datetime.now(timezone.utc), status_rows, uptime)


def build_performance_message(
    *,
    stations: Dict,
    state: Dict,
    build_performance_snapshot_fn: Callable,
    summarize_network_performance_fn: Callable,
    explain_boundary_day_fn: Callable,
    build_station_lines_for_performance_fn: Callable,
    render_performance_report_fn: Callable,
) -> str:
    performance_snapshot = build_performance_snapshot_fn(stations, state)
    summary = summarize_network_performance_fn(performance_snapshot["stats_by_station"])
    boundary_lines = []
    for record in reversed(performance_snapshot["boundary_records"]):
        record_lines = explain_boundary_day_fn(record)
        if not record_lines:
            continue
        cfg = stations.get(record.get("station_code"), {"name": record.get("station_code", "station")})
        boundary_lines.append(f"  🧱 {cfg['name']} | {record.get('date', 'день')}: {record_lines[0]}")
        if len(record_lines) > 1:
            boundary_lines.append(f"     {record_lines[1]}")
        if len(boundary_lines) >= 6:
            break

    return render_performance_report_fn(
        datetime.now(),
        summary,
        boundary_lines,
        build_station_lines_for_performance_fn(stations, summary),
    )


def send_bulk_tomorrow_analysis(
    *,
    chat_id,
    stations: Dict,
    iter_ui_icaos_fn: Callable,
    build_tomorrow_analysis_fn: Callable,
    send_tg_fn: Callable,
    sleep_fn: Callable,
    log_fn: Callable,
) -> None:
    for icao in iter_ui_icaos_fn():
        try:
            msg = build_tomorrow_analysis_fn(icao)
            log_fn(f"  [TMR] {icao}: {len(msg)} chars")
            send_tg_fn(msg, chat_id)
        except Exception as exc:
            log_fn(f"  [TMR ERROR] {icao}: {exc}")
            send_tg_fn(f"⚠️ {stations[icao]['name']}: ошибка при построении прогноза ({exc})", chat_id)
        sleep_fn(0.5)


def send_tomorrow_callback_analysis(
    *,
    icao: str,
    city_label: str,
    chat_id,
    send_tomorrow_analysis_card_fn: Callable,
    send_tg_fn: Callable,
) -> None:
    try:
        send_tomorrow_analysis_card_fn(icao, chat_id)
    except Exception as exc:
        send_tg_fn(f"⚠️ {city_label}: ошибка ({exc})", chat_id)
