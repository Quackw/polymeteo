# ARCH_TAG: live
# ARCH_ROLE: live card bridge from runtime payloads into the canonical Telegram renderer.

from datetime import datetime
from typing import Dict, Iterable, List, Optional

from core.city_reply_payload import (
    CityDetailedPresentationPayload,
    CityReplyPresentationPayload,
)
from core.telegram_weather_card import render_telegram_weather_card
from core.text_formatters import format_verdict_line


def _inject_status_label(
    text: str,
    *,
    status_label: Optional[str] = None,
    mode: str = "standard",
) -> str:
    if not status_label:
        return text
    if str(text or "").lstrip().startswith("[ 🔴"):
        return text
    lines = text.splitlines()
    if not lines:
        return status_label
    if len(lines) >= 2 and lines[1].startswith("📅 Локальная дата:"):
        return "\n".join([lines[0], status_label, *lines[1:]])
    if mode == "standard":
        insert_at = 1
        if len(lines) >= 3 and lines[1].startswith("🕐 ") and lines[2].startswith("☀️ "):
            insert_at = 3
        return "\n".join([*lines[:insert_at], status_label, *lines[insert_at:]])
    return "\n".join([lines[0], status_label, *lines[1:]])


def render_station_snapshot_card(
    weather_snapshot: Dict,
    *,
    status_label: Optional[str] = None,
    mode: str = "standard",
    allow_temporal_short_circuit: bool = True,
) -> str:
    if not allow_temporal_short_circuit:
        weather_snapshot = dict(weather_snapshot)
        weather_snapshot["manual_full_card"] = True
    text = render_telegram_weather_card(
        weather_snapshot,
        mode=mode,
    )
    return _inject_status_label(text, status_label=status_label, mode=mode)


def render_station_intro_lines(
    cfg_name: str,
    icao: str,
    user_time: str,
    local_time: str,
    offset_str: str,
    close_str: str,
    sunlight_line: Optional[str] = None,
) -> List[str]:
    lines = [
        f"<b>{cfg_name} ({icao})</b>",
        f"🕐 Твоё: <b>{user_time}</b> | Местное: <b>{local_time}</b> ({offset_str}) | {close_str}",
    ]
    if sunlight_line:
        lines.append(f"☀️ {sunlight_line}")
    return lines


def render_station_current_lines(
    observed_time_utc: Optional[str],
    age_suffix: str,
    airport_truth_line: Optional[str],
    temperature_sources_line: Optional[str],
    conditions_line: str,
    spread_line: Optional[str],
    satellite_line: Optional[str] = None,
) -> List[str]:
    lines = [
        "\n━━━━━━━━━━━━━━━━━━━━━━━━",
        f"🔵 <b>СЕЙЧАС</b> ({observed_time_utc or '—'} UTC{age_suffix})",
    ]
    if airport_truth_line:
        lines.append(f"  {airport_truth_line}")
    if temperature_sources_line:
        lines.append(temperature_sources_line)
    lines.append(conditions_line)
    if spread_line:
        lines.append(spread_line)
    if satellite_line:
        lines.append(f"  🛰 {satellite_line}")
    return lines


def render_station_forecast_intro_lines(
    local_date_str: str,
    method: str,
    hours_to_peak,
    past_peak_flag: bool,
    forecast_value,
    outcome: str,
    confidence: int,
    peak_lock_reason: Optional[str] = None,
) -> List[str]:
    lines = ["\n━━━━━━━━━━━━━━━━━━━━━━━━"]
    conf_e = "🟢" if confidence >= 85 else "🟡" if confidence >= 70 else "🔴"

    if method == "ACTUAL_MAX":
        if past_peak_flag:
            lines.append(
                f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — пик прошел {hours_to_peak or 0:.1f}ч назад"
            )
        else:
            lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — вероятно пик уже зафиксирован")
        if forecast_value is not None:
            lines.append(f"  ✅ <b>Базовый прогноз дня: {forecast_value:.1f}°C → {outcome}</b>")
        else:
            lines.append("  ⚠️ Прогноз недоступен (данные загружаются)")
        if peak_lock_reason and not past_peak_flag:
            lines.append(f"  📉 {peak_lock_reason}")
        return lines

    if method == "TREND_BASED":
        t_str = f"{hours_to_peak*60:.0f} мин" if hours_to_peak <= 1 else f"{hours_to_peak:.1f}ч"
        lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — до пика {t_str} (тренд)")
    else:
        t_str = f"{hours_to_peak:.1f}ч" if hours_to_peak < 999 else "—"
        lines.append(f"📊 <b>ПРОГНОЗ СЕГОДНЯ ({local_date_str})</b> — до пика {t_str} (модели)")

    if forecast_value is not None:
        lines.append(f"  🎯 <b>Базовый прогноз дня: {forecast_value:.1f}°C → {outcome}</b> {conf_e} {confidence}%")
    else:
        lines.append("  ⚠️ Прогноз недоступен (данные загружаются)")
    return lines


def render_tomorrow_card(
    title: str,
    relation_note: Optional[str],
    sunlight_line: Optional[str],
    scenario_lines: Iterable[str],
    verification_lines: Iterable[str],
    focus_lines: Optional[Iterable[str]] = None,
    conclusion_lines: Optional[Iterable[str]] = None,
) -> str:
    lines = [title]
    if relation_note:
        lines.append(relation_note)
    if sunlight_line:
        lines.append(f"☀️ {sunlight_line}")

    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("📊 <b>НАШ СЦЕНАРИЙ НА ЗАВТРА</b>")
    lines.extend(scenario_lines)

    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🔎 <b>Проверка прогноза</b>")
    lines.extend(verification_lines)

    focus_lines = list(focus_lines or [])
    if focus_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧭 <b>ЧТО ВАЖНО ЗАВТРА</b>")
        lines.extend(focus_lines)

    conclusion_lines = list(conclusion_lines or [])
    if conclusion_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧠 <b>ВЫВОД ДНЯ</b>")
        lines.extend(conclusion_lines)

    return "\n".join(line for line in lines if line is not None)


def render_status_report(checked_at_utc: datetime, status_rows: List[Dict], uptime_min: int) -> str:
    lines = [f"🔍 <b>PolymeteoX Status</b>  {checked_at_utc.strftime('%H:%M UTC')}\n"]
    all_ok = True
    for row in status_rows:
        if row["kind"] == "ok":
            lines.append(
                f"✅ {row['name']}: T={row['temperature_text']}, METAR {row['age_text']} назад, model={row['model_value']}°C"
            )
        else:
            lines.append(f"{row['mark']} {row['name']}: {'; '.join(row['problems'])}")
            if row["mark"] == "❌":
                all_ok = False
    lines.append("")
    lines.append("✅ Всё OK" if all_ok else "🚨 Есть проблемы!")
    lines.append(f"Uptime: {uptime_min} мин")
    return "\n".join(lines)


def render_performance_report(
    as_of: datetime,
    summary: Optional[Dict],
    boundary_lines: List[str],
    station_lines: List[str],
) -> str:
    lines = [f"📈 <b>КАЧЕСТВО РЕШЕНИЙ | {as_of.strftime('%d.%m.%Y')}</b>"]
    if not summary:
        lines.append("")
        lines.append("⏳ Для performance-отчёта пока мало данных.")
        lines.append("Новые дневные записи уже сохраняют BUY / WAIT / NO TRADE и контекст решения.")
        return "\n".join(lines)

    decision_counts = summary.get("decision_counts", {})
    verdict_counts = summary.get("verdict_counts", {})
    strong_patterns = summary.get("top_strong_patterns", [])
    weak_patterns = summary.get("top_weak_patterns", [])
    pattern_labels = {
        "consensus:confirmed": "сигнал подтверждён станциями",
        "consensus:soft_confirmed": "сигнал в целом подтверждён",
        "consensus:mixed": "станции расходятся",
        "consensus:local_hotspot": "локальный перегрев станции",
        "consensus:local_cool_bias": "локальное холодное смещение",
        "nowcast:low": "спокойный nowcast",
        "nowcast:medium": "средний nowcast-риск",
        "nowcast:high": "высокий nowcast-риск",
        "boundary:safe_boundary": "далеко от границы контракта",
        "boundary:close_boundary": "близко к границе контракта",
        "boundary:near_boundary": "почти на границе контракта",
        "anomaly:very_warm": "очень тёплый сценарий",
        "anomaly:very_cold": "очень холодный сценарий",
        "anomaly:warm": "тёплый сценарий",
        "anomaly:cold": "холодный сценарий",
    }

    lines.append("")
    lines.append(
        f"Всего дней: <b>{summary['sample_size']}</b> | "
        f"средняя ошибка <b>{summary['avg_error']:+.2f}°C</b> | "
        f"MAE <b>{summary['mae']:.2f}°C</b>"
    )

    decision_parts = []
    for key in ("BUY", "WAIT", "NO_TRADE", "REDUCE"):
        if decision_counts.get(key):
            decision_parts.append(f"{key.replace('_', ' ')} {decision_counts[key]}")
    if decision_parts:
        lines.append("Решения: " + " | ".join(decision_parts))
    else:
        lines.append("Решения: ⏳ старые записи ещё без enriched decision-лога")

    ext_veto = int(summary.get("external_nowcast_veto_count", 0))
    if ext_veto:
        lines.append(f"External nowcast veto: {ext_veto}")

    lines.append("")
    lines.append("<b>Насколько хорошо сработали решения</b>")
    for key, label in (
        ("BUY", "BUY"),
        ("WAIT", "WAIT"),
        ("NO_TRADE", "NO TRADE"),
        ("REDUCE", "REDUCE"),
    ):
        line = format_verdict_line(verdict_counts, key, label)
        if line:
            lines.append(line)

    top_consensus_failure = summary.get("top_consensus_failure")
    top_nowcast_failure = summary.get("top_nowcast_failure")
    if top_consensus_failure or top_nowcast_failure:
        lines.append("")
        lines.append("<b>Где сигнал чаще ломается</b>")
        if top_consensus_failure:
            lines.append(f"  Consensus: {top_consensus_failure[0]} ({top_consensus_failure[1]})")
        if top_nowcast_failure:
            lines.append(f"  Nowcast: {top_nowcast_failure[0]} ({top_nowcast_failure[1]})")

    if strong_patterns or weak_patterns:
        lines.append("")
        lines.append("<b>Когда боту особенно можно верить</b>")
        if strong_patterns:
            for tag, count in strong_patterns[:3]:
                lines.append(f"  ✅ {pattern_labels.get(tag, tag)} ({count})")
        else:
            lines.append("  ⏳ Пока мало enriched-истории для сильных паттернов")

        lines.append("")
        lines.append("<b>Когда лучше быть осторожнее</b>")
        if weak_patterns:
            for tag, count in weak_patterns[:3]:
                lines.append(f"  ⚠️ {pattern_labels.get(tag, tag)} ({count})")
        else:
            lines.append("  ⏳ Пока мало enriched-истории для слабых паттернов")

    if boundary_lines:
        lines.append("")
        lines.append("<b>Пограничные late-day дни</b>")
        lines.extend(boundary_lines)

    if station_lines:
        lines.append("")
        lines.append("<b>По городам</b>")
        lines.extend(station_lines)

    lines.append("")
    lines.append("📝 Полные verdict-метрики будут раскрываться по мере накопления новых дней с enriched-логом.")
    return "\n".join(lines)


def render_station_normal_card(
    *,
    title_lines: List[str],
    current_lines: Iterable[str],
    forecast_line: str,
    trust_line: str,
    freshness_line: str,
    reason_lines: Iterable[str],
    risk_line: Optional[str] = None,
    conclusion_line: Optional[str] = None,
) -> str:
    lines = list(title_lines)
    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🌤 <b>СЕЙЧАС</b>")
    lines.extend(current_lines)

    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("📊 <b>СЕГОДНЯ ЖДУ</b>")
    lines.append(f"  {forecast_line}")
    lines.append(f"  {trust_line}")
    lines.append(f"  {freshness_line}")
    if risk_line:
        lines.append(f"  {risk_line}")

    reason_lines = [line for line in reason_lines if line]
    if reason_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧭 <b>ПОЧЕМУ ТАК ДУМАЮ</b>")
        for reason_line in reason_lines[:4]:
            lines.append(f"  {reason_line}")

    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append("🧠 <b>КОРОТКО</b>")
    if conclusion_line:
        lines.append(f"  {conclusion_line}")
    elif reason_lines:
        lines.append(f"  {reason_lines[0]}")
    else:
        lines.append(f"  {forecast_line}")

    return "\n".join(line for line in lines if line is not None)


def render_station_payload_card(payload: CityReplyPresentationPayload) -> str:
    weather_snapshot = payload.metadata.get("telegram_weather_card_snapshot") or {}
    if weather_snapshot:
        return render_station_snapshot_card(
            weather_snapshot,
            status_label=payload.status_label,
            mode="standard",
        )

    if (
        payload.verdict_line
        or payload.now_lines
        or payload.tmax_lines
        or payload.timing_lines
        or payload.why_lines
        or payload.risk_lines
        or payload.change_lines
    ):
        lines = [payload.headline]
        if payload.subheadline:
            lines.append(payload.subheadline)
        if payload.status_label:
            lines.append(payload.status_label)

        if payload.card_kind == "tomorrow":
            verdict_title = "<b>ОБРАЗ ЗАВТРА</b>"
            tmax_title = "<b>СЦЕНАРИЙ TMAX</b>"
            why_title = "<b>ГЛАВНЫЙ КОНФЛИКТ</b>"
            now_title = "<b>ЧТО ДВИГАЕТ ДЕНЬ</b>"
            risk_title = "<b>МОДЕЛИ И РЫНОК</b>"
            conclusion_title = "<b>ЧЕЛОВЕЧЕСКИЙ ВЫВОД</b>"
        else:
            verdict_title = "<b>ВЕРДИКТ</b>"
            tmax_title = "<b>TMAX</b>"
            why_title = "<b>ПОЧЕМУ ТАК</b>"
            now_title = "<b>СЕЙЧАС</b>"
            risk_title = "<b>РИСК И ПЕРЕСМОТР</b>"
            conclusion_title = "<b>ЧЕЛОВЕЧЕСКИЙ ВЫВОД</b>"

        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append(verdict_title)
        lines.append(payload.verdict_line or payload.conclusion_line or payload.forecast_summary)

        if payload.now_lines:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(now_title)
            for line in payload.now_lines:
                lines.append(f"• {line}")

        if payload.tmax_lines:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(tmax_title)
            for line in payload.tmax_lines:
                lines.append(f"• {line}")

        if payload.timing_lines:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append("<b>ТАЙМИНГ</b>")
            for line in payload.timing_lines:
                lines.append(f"• {line}")

        if payload.why_lines:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(why_title)
            for line in payload.why_lines:
                lines.append(f"• {line}")

        risk_items = payload.risk_lines or payload.change_lines
        if risk_items:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(risk_title)
            for line in risk_items:
                lines.append(f"• {line}")

        if payload.conclusion_line:
            lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
            lines.append(conclusion_title)
            lines.append(payload.conclusion_line)

        return "\n".join(line for line in lines if line is not None)

    title_lines = [payload.headline]
    if payload.subheadline:
        title_lines.append(payload.subheadline)
    if payload.status_label:
        title_lines.append(payload.status_label)
    return render_station_normal_card(
        title_lines=title_lines,
        current_lines=[payload.current_summary, *payload.current_details],
        forecast_line=payload.forecast_summary,
        trust_line=payload.trust_label,
        freshness_line=payload.freshness_label,
        reason_lines=payload.reason_lines,
        risk_line=payload.risk_line,
        conclusion_line=payload.conclusion_line,
    )


def render_station_short_payload_card(payload: CityReplyPresentationPayload) -> str:
    weather_snapshot = payload.metadata.get("telegram_weather_card_snapshot") or {}
    if weather_snapshot:
        return render_station_snapshot_card(
            weather_snapshot,
            status_label=payload.status_label,
            mode="short",
        )
    return "\n".join(
        line
        for line in [
            payload.headline,
            payload.current_summary or payload.forecast_summary,
            payload.conclusion_line or payload.verdict_line,
        ]
        if line
    )


def render_station_full_payload_card(payload: CityReplyPresentationPayload) -> str:
    weather_snapshot = payload.metadata.get("telegram_weather_card_snapshot") or {}
    if weather_snapshot:
        return render_station_snapshot_card(
            weather_snapshot,
            status_label=payload.status_label,
            mode="full",
        )
    return render_station_payload_card(payload)


def render_station_detailed_payload_card(payload: CityDetailedPresentationPayload) -> str:
    weather_snapshot = payload.base_payload.metadata.get("telegram_weather_card_snapshot") or {}
    if weather_snapshot:
        text = render_station_snapshot_card(
            weather_snapshot,
            status_label=payload.base_payload.status_label,
            mode="full",
        )
        extras: List[str] = []
        if payload.key_signal_lines:
            extras.append("")
            extras.append("<b>Дополнительные сигналы</b>")
            extras.extend(f"• {line}" for line in payload.key_signal_lines[:3])
        if payload.trust_lines:
            extras.append("")
            extras.append("<b>Надёжность и свежесть</b>")
            extras.extend(f"• {line}" for line in payload.trust_lines[:3])
        if payload.expert_lines:
            extras.append("")
            extras.append("<b>Подробности</b>")
            extras.extend(f"• {line}" for line in payload.expert_lines[:3])
        return "\n".join([*text.splitlines(), *extras]).strip()

    lines = [payload.base_payload.headline]
    if payload.base_payload.subheadline:
        lines.append(payload.base_payload.subheadline)
    if payload.base_payload.status_label:
        lines.append(payload.base_payload.status_label)

    lines.extend(payload.current_block_lines)
    lines.extend(payload.current_extra_lines)
    lines.extend(payload.forecast_block_lines)
    lines.extend(payload.forecast_extra_lines)

    if payload.key_signal_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🧭 <b>ЧТО СЕЙЧАС ВАЖНО</b>")
        for key_signal_line in payload.key_signal_lines:
            lines.append(f"  {key_signal_line}")

    if payload.trust_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("🛡 <b>НАДЁЖНОСТЬ И СВЕЖЕСТЬ</b>")
        for trust_line in payload.trust_lines:
            lines.append(f"  {trust_line}")

    lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
    lines.append(payload.expert_heading)
    for expert_line in payload.expert_lines:
        lines.append(f"  {expert_line}")

    if payload.opportunity_lines:
        lines.append("\n━━━━━━━━━━━━━━━━━━━━━━━━")
        lines.append("💎 <b>РЫНОЧНЫЕ ВОЗМОЖНОСТИ</b>")
        for opportunity_line in payload.opportunity_lines:
            lines.append(f"  {opportunity_line}")

    for meta_line in payload.decision_meta_lines:
        lines.append(f"  {meta_line}")

    for yesterday_line in payload.yesterday_lines:
        lines.append(yesterday_line)

    for footer_line in payload.footer_lines:
        lines.append(footer_line)

    return "\n".join(line for line in lines if line is not None)


def render_ltac_model_report(snapshot: Dict) -> str:
    def fmt_temp(value) -> str:
        return f"{float(value):.1f}°C" if value is not None else "недоступно"

    lines = ["🇹🇷 <b>LTAC Ankara — model view</b>"]
    status = snapshot.get("status") or "invalid/latest_missing"

    current_temp = snapshot.get("current_temperature_nowcast")
    if status == "success":
        lines.append(f"Сейчас: <b>{fmt_temp(current_temp)}</b>")
    elif current_temp is not None:
        lines.append(f"Сейчас: последнее известное <b>{fmt_temp(current_temp)}</b>")
    else:
        lines.append("Сейчас: <b>недоступно</b>")

    daily_forecast = snapshot.get("predicted_daily_temperature")
    if status == "success" and daily_forecast is not None:
        lines.append(f"Сегодня максимум: <b>{fmt_temp(daily_forecast)}</b>")
    else:
        lines.append("Сегодня максимум: <b>недоступен</b>")

    lines.append(f"Target: <b>{snapshot.get('daily_target_name') or 'daily_tmax'}</b>")
    lines.append(f"Статус: <b>{status}</b>")
    lines.append(f"Fallback: <b>{str(bool(snapshot.get('fallback_used'))).lower()}</b>")

    model_name = snapshot.get("model_name") or "недоступна"
    model_version = snapshot.get("model_version") or "unknown"
    lines.append(f"Модель: <b>{model_name}</b> v{model_version}")

    artifact_path = snapshot.get("artifact_path")
    artifact_hash = snapshot.get("artifact_hash")
    if artifact_path:
        artifact_line = artifact_path
        if artifact_hash:
            artifact_line += f" [{artifact_hash[:12]}]"
        lines.append(f"Артефакт: <code>{artifact_line}</code>")

    if snapshot.get("prediction_timestamp"):
        lines.append(f"Обновлено: <b>{snapshot['prediction_timestamp']}</b>")

    if status == "success":
        lines.append("")
        lines.append(
            "Коротко: current nowcast и daily forecast показаны отдельно; "
            "live observations использованы как признаки, итог — model-driven."
        )
    else:
        if snapshot.get("error_reason"):
            lines.append(f"Причина: <code>{snapshot['error_reason']}</code>")
        lines.append("")
        lines.append(
            "Коротко: live observation не подменяет дневной прогноз; "
            "model-driven forecast сейчас недоступен."
        )
    return "\n".join(lines)
