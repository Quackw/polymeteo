from typing import Dict, List, Optional


def classify_forecast_error(error_c: float) -> str:
    if abs(error_c) <= 0.5:
        return "accurate"
    if error_c > 0:
        return "underforecast"
    return "overforecast"


def explain_forecast_day(day_record: Dict) -> List[str]:
    if not day_record:
        return []

    predicted = day_record.get("predicted_max")
    real = day_record.get("real_max")
    error = day_record.get("error")
    if predicted is None or real is None or error is None:
        return []

    error = float(error)
    lines = []
    classification = classify_forecast_error(error)

    if classification == "accurate":
        lines.append("✅ Прогноз был точным: итог дня остался в рабочем коридоре.")
    elif classification == "underforecast":
        lines.append(f"📈 День вышел теплее прогноза на {abs(error):.1f}°C.")
    else:
        lines.append(f"📉 День вышел холоднее прогноза на {abs(error):.1f}°C.")

    model_range = day_record.get("model_range") or []
    if len(model_range) == 2:
        spread = float(model_range[1]) - float(model_range[0])
        if spread >= 1.5:
            lines.append("📡 Модели заранее расходились, сценарий был менее устойчивым.")

    cloud_cover = day_record.get("cloud_cover")
    humidity = day_record.get("humidity")
    used_taf_tx = day_record.get("used_taf_tx")
    consensus_status = day_record.get("consensus_status")
    nowcast_status = day_record.get("nowcast_status")
    anomaly_rarity = day_record.get("anomaly_rarity")

    if classification == "overforecast":
        if consensus_status in ("local_hotspot", "mixed"):
            lines.append("🛰 Вероятная причина: внутридневной сигнал был хрупким или локальным относительно соседних станций.")
        elif nowcast_status == "high":
            lines.append("🚨 Вероятная причина: nowcast заранее показывал высокий риск поломки сценария.")
        elif cloud_cover is not None and cloud_cover >= 70:
            lines.append("☁️ Вероятная причина: облачность сильнее ограничила прогрев, чем ожидалось.")
        elif humidity is not None and humidity >= 70:
            lines.append("💧 Вероятная причина: влажный воздух и испарение ослабили рост температуры.")
        elif used_taf_tx:
            lines.append("📋 Вероятная причина: TAF оказался слишком оптимистичным якорем.")
        else:
            lines.append("⚠️ Вероятная причина: дневной прогрев сорвался раньше ожидаемого.")

    elif classification == "underforecast":
        if anomaly_rarity in ("very_warm", "very_cold"):
            lines.append("📈 Вероятная причина: день оказался более экстремальным по режиму, чем ожидалось.")
        elif cloud_cover is not None and cloud_cover <= 25:
            lines.append("☀️ Вероятная причина: небо оказалось чище, и прогрев пошёл сильнее.")
        elif humidity is not None and humidity <= 40:
            lines.append("💨 Вероятная причина: сухой воздух ускорил прогрев сильнее ожидаемого.")
        else:
            lines.append("🔥 Вероятная причина: локальный прогрев или адвекция оказались сильнее модели.")

    best_signal_decision = day_record.get("best_signal_decision")
    best_signal_contract = day_record.get("best_signal_contract")
    best_signal_time_utc = day_record.get("best_signal_time_utc")
    if best_signal_decision:
        signal_label = best_signal_decision.replace("_", " ")
        time_part = f" в {best_signal_time_utc} UTC" if best_signal_time_utc else ""
        contract_part = f" по {best_signal_contract}" if best_signal_contract else ""
        if best_signal_decision == "BUY" and classification == "accurate":
            lines.append(f"🎯 Лучший intraday-сигнал {signal_label}{contract_part}{time_part} выглядел оправданно.")
        elif best_signal_decision == "BUY" and classification == "overforecast":
            lines.append(f"🎯 Лучший intraday-сигнал {signal_label}{contract_part}{time_part} оказался слишком агрессивным.")
        elif best_signal_decision == "WAIT" and classification == "overforecast":
            lines.append(f"🛡 Осторожный сигнал {signal_label}{time_part} был полезен: сценарий действительно сломался.")

    return lines


def summarize_recent_post_analysis(stats_log: List[Dict], limit: int = 3) -> List[str]:
    if not stats_log:
        return []

    lines = []
    for record in stats_log[-limit:]:
        record_lines = explain_forecast_day(record)
        if not record_lines:
            continue
        lines.append(f"📅 {record.get('date', 'день')}: {record_lines[0]}")
        if len(record_lines) > 1:
            lines.append(f"   {record_lines[1]}")
    return lines


def is_boundary_day_record(day_record: Dict) -> bool:
    if not day_record:
        return False

    boundary_risk_status = day_record.get("boundary_risk_status")
    if boundary_risk_status in ("high", "medium"):
        return True

    boundary_margin = day_record.get("boundary_margin")
    if boundary_margin is not None and abs(float(boundary_margin)) <= 0.5:
        return True

    error = day_record.get("error")
    if error is not None and abs(float(error)) <= 1.0:
        decision = str(day_record.get("decision") or "").upper()
        if decision in ("BUY", "WAIT", "NO_TRADE", "REDUCE"):
            return True

    return False


def explain_boundary_day(day_record: Dict) -> List[str]:
    if not is_boundary_day_record(day_record):
        return []

    lines: List[str] = []
    predicted = day_record.get("predicted_max")
    real = day_record.get("real_max")
    error = day_record.get("error")
    decision = str(day_record.get("decision") or "").upper()
    boundary_risk_status = day_record.get("boundary_risk_status")
    boundary_risk_summary = day_record.get("boundary_risk_summary")
    best_signal_decision = day_record.get("best_signal_decision")
    best_signal_contract = day_record.get("best_signal_contract")
    timeline = day_record.get("decision_timeline") or []

    if predicted is not None and real is not None and error is not None and abs(float(error)) <= 1.0:
        lines.append(
            f"🧱 Пограничный день: прогноз {float(predicted):.1f}°C и факт {float(real):.1f}°C оказались в соседних или близких бакетах."
        )
    else:
        lines.append("🧱 Пограничный день: исход держался рядом с границей соседнего бакета.")

    if boundary_risk_status == "high" and boundary_risk_summary:
        lines.append(f"⚠️ Late-day risk был высоким: {boundary_risk_summary}.")
    elif boundary_risk_status == "medium" and boundary_risk_summary:
        lines.append(f"⚠️ Late-day risk был заметным: {boundary_risk_summary}.")

    if decision == "BUY":
        lines.append("🎯 Вывод для торговли: агрессивный BUY на таком дне слишком хрупкий, лучше уменьшать размер или ждать подтверждения.")
    elif decision == "WAIT":
        lines.append("🛡 Вывод для торговли: WAIT на таком дне выглядит оправданно, потому что один поздний апдейт мог поменять исход.")
    elif decision == "NO_TRADE":
        lines.append("🛡 Вывод для торговли: NO TRADE на таком дне выглядит разумно, потому что хвост в соседний бакет был жив до конца.")

    if best_signal_decision == "BUY" and best_signal_contract:
        lines.append(f"📉 Лучший intraday-сигнал {best_signal_decision} по {best_signal_contract} нужно трактовать осторожнее на boundary-днях.")

    if timeline:
        short_points = []
        for item in timeline[-3:]:
            point = f"{item.get('timestamp_utc', '--')} {item.get('decision', '?')}"
            if item.get("contract_label"):
                point += f" {item['contract_label']}"
            short_points.append(point)
        if short_points:
            lines.append(f"🕘 Смена мнения внутри дня: {' → '.join(short_points)}.")

    return lines


def summarize_recent_boundary_days(stats_log: List[Dict], limit: int = 3) -> List[str]:
    if not stats_log:
        return []

    boundary_records = [record for record in stats_log if is_boundary_day_record(record)]
    if not boundary_records:
        return []

    lines = []
    for record in boundary_records[-limit:]:
        record_lines = explain_boundary_day(record)
        if not record_lines:
            continue
        lines.append(f"🧱 {record.get('date', 'день')}: {record_lines[0]}")
        if len(record_lines) > 1:
            lines.append(f"   {record_lines[1]}")
    return lines
