import math

from forecast.project_anomalies import compute_temperature_anomaly
from evidence.project_station_consensus import compute_station_consensus


def build_simple_anomaly_lines(predicted_max, hist_stats):
    anomaly_info = compute_temperature_anomaly(predicted_max, hist_stats)
    if not anomaly_info:
        return []
    anomaly = anomaly_info["anomaly"]
    lines = []

    if anomaly_info["category"] == "much_warmer":
        lines.append(f"🌡 День намного теплее обычного, примерно на {anomaly:.1f}°C.")
    elif anomaly_info["category"] == "warmer":
        lines.append(f"🌡 День теплее обычного примерно на {anomaly:.1f}°C.")
    elif anomaly_info["category"] == "slightly_warmer":
        lines.append(f"🌡 День немного теплее обычного, на {anomaly:.1f}°C.")
    elif anomaly_info["category"] == "much_colder":
        lines.append(f"🌡 День намного холоднее обычного, примерно на {abs(anomaly):.1f}°C.")
    elif anomaly_info["category"] == "colder":
        lines.append(f"🌡 День холоднее обычного примерно на {abs(anomaly):.1f}°C.")
    elif anomaly_info["category"] == "slightly_colder":
        lines.append(f"🌡 День немного холоднее обычного, на {abs(anomaly):.1f}°C.")
    else:
        lines.append("🌡 День близок к обычному для этой даты.")

    if anomaly_info["rarity"] == "very_warm":
        lines.append("📊 Для этой даты это один из самых тёплых сценариев.")
    elif anomaly_info["rarity"] == "warm":
        lines.append("📊 Для этой даты это заметно тёплый день.")
    elif anomaly_info["rarity"] == "very_cold":
        lines.append("📊 Для этой даты это один из самых холодных сценариев.")
    elif anomaly_info["rarity"] == "cold":
        lines.append("📊 Для этой даты день выходит прохладнее обычного.")
    else:
        lines.append("📊 По сезону это вполне обычный сценарий.")

    if anomaly_info.get("station_climate") == "tight":
        lines.append("📉 У этой станции исторически узкий разброс, поэтому отклонение заметнее.")
    elif anomaly_info.get("station_climate") == "wide":
        lines.append("📈 Для этой станции такой разброс по климату обычнее, чем кажется.")

    if anomaly_info.get("intensity") == "extreme":
        lines.append("⚠️ По робастной оценке это очень сильное отклонение от нормы.")
    elif anomaly_info.get("intensity") == "strong":
        lines.append("⚠️ По робастной оценке это сильное отклонение от нормы.")

    return lines


def build_simple_station_consensus_lines(primary_temp, nearby, wu_temp=None, pws_temp=None):
    consensus = compute_station_consensus(primary_temp, nearby=nearby, wu_temp=wu_temp, pws_temp=pws_temp)
    if not consensus or consensus["status"] == "insufficient_data":
        return []

    lines = []

    if consensus["status"] == "confirmed":
        lines.append("🛰 Соседние станции подтверждают картину — это не похоже на случайный локальный скачок.")
    elif consensus["status"] == "local_hotspot":
        lines.append("🛰 На этой станции заметно теплее, чем вокруг — похоже на локальный перегрев, осторожно.")
    elif consensus["status"] == "local_cool_bias":
        lines.append("🛰 Вокруг теплее, чем на этой станции — текущая точка может недооценивать общий прогрев.")
    elif consensus["status"] == "mixed":
        lines.append("🛰 По соседним станциям картина неровная — сигнал пока выглядит хрупким.")
    else:
        lines.append("🛰 В целом соседние станции не спорят с текущим сценарием.")

    if consensus["spread"] <= 1.4:
        lines.append(f"📡 Рядом станции держатся близко друг к другу: {consensus['min_temp']:.1f}–{consensus['max_temp']:.1f}°C.")
    else:
        lines.append(f"📡 По соседним точкам есть разброс: {consensus['min_temp']:.1f}–{consensus['max_temp']:.1f}°C.")

    return lines


def build_decision_context_lines(
    predicted_max,
    hist_stats,
    primary_temp,
    nearby,
    wu_temp,
    pws_temp,
    confidence,
    hours_to_peak,
    factors,
    nowcast_info=None,
    regime_info=None,
):
    lines = []
    anomaly_lines = build_simple_anomaly_lines(predicted_max, hist_stats)
    if anomaly_lines:
        lines.append(anomaly_lines[0])

    consensus_lines = build_simple_station_consensus_lines(primary_temp, nearby, wu_temp=wu_temp, pws_temp=pws_temp)
    if consensus_lines:
        lines.append(consensus_lines[0])

    if regime_info:
        lines.append(f"🧭 Режим дня: {regime_info.get('title', 'не определён')} — {regime_info.get('summary', '')}".strip())

    peak_locked = bool((factors or {}).get("peak_locked"))
    past_peak = bool((factors or {}).get("past_peak"))
    risk_flags = 0
    if (factors or {}).get("ts_penalty", 0) < -1.0:
        risk_flags += 1
    if (factors or {}).get("rain_penalty", 0) < -0.5:
        risk_flags += 1
    if (factors or {}).get("visibility_penalty", 0) < -0.5:
        risk_flags += 1
    if abs((factors or {}).get("sea_breeze_penalty", 0.0)) >= 1.0:
        risk_flags += 1
    if abs((factors or {}).get("cloud_penalty", 0.0)) >= 1.0:
        risk_flags += 1

    regime_key = (regime_info or {}).get("regime")
    if peak_locked or past_peak:
        if regime_key != "post_peak_lock":
            lines.append("✅ Сценарий уже почти закрыт: новый сильный рост температуры маловероятен.")
    elif confidence >= 85 and risk_flags == 0:
        lines.append("✅ Сценарий выглядит устойчивым: сильных факторов против прогноза сейчас не видно.")
    elif confidence >= 70 and risk_flags <= 1:
        lines.append("🟡 Сценарий в целом рабочий, но стоит следить за последними часами до пика.")
    else:
        lines.append("⚠️ Сценарий хрупкий: перед ставкой лучше дождаться ещё одного подтверждения.")

    if not peak_locked and not past_peak and hours_to_peak is not None:
        if hours_to_peak <= 1.0:
            lines.append("⏱ До пика меньше часа — сейчас особенно важны последние обновления.")
        elif hours_to_peak <= 2.0:
            lines.append("⏱ До пика недалеко, поэтому ситуация ещё может слегка сдвинуться.")

    if nowcast_info:
        if nowcast_info.get("status") == "high":
            lines.append("🚨 Прямо сейчас есть признаки, что сценарий может быстро измениться.")
        elif nowcast_info.get("status") == "medium":
            lines.append("⚠️ Есть несколько сигналов, за которыми стоит следить до входа в ставку.")

    return lines[:3]


def build_decision_screen_lines(
    edge_info=None,
    consensus_info=None,
    nowcast_info=None,
    boundary_risk_info=None,
    decision_info=None,
    hours_to_peak=None,
    past_peak=False,
):
    lines = []

    if past_peak:
        lines.append("🕐 Пик уже был")
    elif hours_to_peak is not None:
        if hours_to_peak <= 0.5:
            lines.append(f"🕐 До пика меньше часа: ~{hours_to_peak*60:.0f} мин")
        else:
            lines.append(f"🕐 До пика ещё ~{hours_to_peak:.1f} ч")
    else:
        lines.append("🕐 Время пика сейчас неясно")

    if edge_info:
        action = str(edge_info.get("action") or "?").upper()
        contract = edge_info.get("contract_label") or edge_info.get("threshold") or "?"
        edge_pct = edge_info.get("edge_pct")
        lines.append(
            f"📊 Рынок: {action} {contract}"
            + (f" | {float(edge_pct):+.0%}" if edge_pct is not None else "")
        )
    else:
        lines.append("📊 Рынок: перевеса нет")

    if consensus_info:
        status = consensus_info.get("status")
        status_label = {
            "confirmed": "подтверждён",
            "soft_confirmed": "в целом подтверждён",
            "local_hotspot": "локальный перегрев",
            "local_cool_bias": "локальное охлаждение",
            "mixed": "станции расходятся",
            "insufficient_data": "данных мало",
        }.get(status, status or "нет данных")
        parts = [f"🛰 Соседи: {status_label}"]
        min_temp = consensus_info.get("min_temp")
        max_temp = consensus_info.get("max_temp")
        if min_temp is not None and max_temp is not None:
            parts.append(f"{float(min_temp):.1f}–{float(max_temp):.1f}°C")
        lines.append(" | ".join(parts))
    else:
        lines.append("🛰 Соседи: данных нет")

    if nowcast_info:
        status = nowcast_info.get("status")
        status_label = {
            "low": "спокойно",
            "medium": "есть риск",
            "high": "высокий риск",
        }.get(status, status or "нет данных")
        lines.append(f"⚡️ Nowcast: {status_label}")
    else:
        lines.append("⚡️ Nowcast: данных нет")

    if decision_info:
        decision = str(decision_info.get("decision") or "NO_TRADE").replace("_", " ")
        reason = decision_info.get("reason") or ""
        lines.append(f"🎯 Итог: {decision}" + (f" — {reason}" if reason else ""))
    else:
        lines.append("🎯 Итог: нет решения")

    return lines


def build_tomorrow_decision_context_lines(tmax_ensemble, today_max, model_values):
    lines = []

    if tmax_ensemble is not None and today_max is not None:
        diff = float(tmax_ensemble) - float(today_max)
        if diff >= 3.0:
            lines.append(f"🌡 Завтра выглядит заметно теплее сегодня, примерно на {diff:.1f}°C.")
        elif diff >= 1.0:
            lines.append(f"🌡 Завтра немного теплее сегодня, примерно на {diff:.1f}°C.")
        elif diff <= -3.0:
            lines.append(f"🌡 Завтра выглядит заметно холоднее сегодня, примерно на {abs(diff):.1f}°C.")
        elif diff <= -1.0:
            lines.append(f"🌡 Завтра немного холоднее сегодня, примерно на {abs(diff):.1f}°C.")
        else:
            lines.append("🌡 Завтрашний сценарий близок к сегодняшнему по температуре.")

    values = [v for v in (model_values or []) if v is not None]
    if len(values) >= 2:
        spread = max(values) - min(values)
        if spread < 0.8:
            lines.append("📡 Модели хорошо согласованы, сценарий на завтра выглядит устойчивым.")
        elif spread < 1.5:
            lines.append("📡 Модели в целом близки, но небольшой люфт по сценарию остаётся.")
        else:
            lines.append("⚠️ Модели заметно расходятся, поэтому завтрашний сценарий пока хрупкий.")

    return lines


def build_compact_expert_signal(
    predicted_max,
    hist_stats,
    primary_temp,
    nearby,
    wu_temp=None,
    pws_temp=None,
    nowcast_info=None,
):
    lines = []

    anomaly_lines = build_simple_anomaly_lines(predicted_max, hist_stats)
    if anomaly_lines:
        lines.append(anomaly_lines[0])

    consensus_lines = build_simple_station_consensus_lines(
        primary_temp, nearby, wu_temp=wu_temp, pws_temp=pws_temp
    )
    if consensus_lines:
        lines.append(consensus_lines[0])

    nowcast_info = nowcast_info or {}
    status = nowcast_info.get("status")
    signal = nowcast_info.get("signal")
    reasons = nowcast_info.get("reasons") or []
    lead_reason = reasons[0] if reasons else None
    if status == "high":
        if lead_reason:
            lines.append(f"🚨 Nowcast-риск высокий: {lead_reason}, сценарий лучше перепроверить.")
        else:
            lines.append("🚨 Nowcast-риск высокий: сценарий может быстро измениться, вход лучше отложить.")
    elif status == "medium":
        if signal == "marine_turn":
            lines.append("⚠️ Nowcast: видны первые признаки морского разворота, лучше дождаться ещё одного апдейта.")
        elif lead_reason:
            lines.append(f"⚠️ Nowcast-риск средний: {lead_reason}, перед входом лучше дождаться подтверждения.")
        else:
            lines.append("⚠️ Nowcast-риск средний: перед входом желательно дождаться ещё одного подтверждения.")
    elif status == "low":
        if signal == "stable_heating" and lead_reason:
            lines.append(f"✅ Nowcast спокойный: {lead_reason}.")
        else:
            lines.append("✅ Nowcast спокойный: признаков резкой поломки сценария пока мало.")

    if not lines:
        lines.append("⏳ Для краткого экспертного вывода пока мало данных.")

    return lines[:4]


def build_growth_focus_lines(
    current_temp,
    predicted_max,
    hours_to_peak,
    past_peak,
    factors,
    trajectory_info=None,
    consensus_info=None,
    nowcast_info=None,
    day_state_info=None,
):
    trajectory_info = trajectory_info or {}
    consensus_info = consensus_info or {}
    nowcast_info = nowcast_info or {}
    day_state_info = day_state_info or {}
    factors = factors or {}

    lines = []
    remaining = None
    if current_temp is not None and predicted_max is not None:
        remaining = max(0.0, float(predicted_max) - float(current_temp))

    status = trajectory_info.get("status")
    required_rate = trajectory_info.get("required_rate")
    day_state = str(day_state_info.get("state") or "")
    day_summary = day_state_info.get("summary")

    if day_state == "PRE_SUNRISE":
        if remaining is not None and hours_to_peak is not None:
            lines.append(f"🌅 До активного прогрева ещё далеко: после рассвета дню ещё предстоит добрать около +{remaining:.1f}°C за ~{hours_to_peak:.1f}ч.")
        else:
            lines.append("🌅 Сейчас ещё ранний этап дня: основной дневной прогрев начнётся после рассвета.")
    elif day_state == "PEAK_LOCKED":
        lines.append("📉 День почти закрыт: пик уже был или максимум почти выбран.")
    elif day_state == "ACCELERATING":
        if remaining is not None and hours_to_peak is not None:
            lines.append(f"📈 День ещё разгоняется: до цели осталось около +{remaining:.1f}°C за ~{hours_to_peak:.1f}ч.")
        else:
            lines.append("📈 День ещё разгоняется: темп роста пока поддерживает верхний сценарий.")
    elif day_state == "BUILDING":
        if remaining is not None and hours_to_peak is not None:
            lines.append(f"🌤 День только формируется: до цели ещё около +{remaining:.1f}°C за ~{hours_to_peak:.1f}ч, поэтому сильный вывод пока рано делать.")
        else:
            lines.append("🌤 День только формируется: потенциал роста есть, но вывод пока ранний.")
    elif day_state == "STALLING":
        if remaining is not None and hours_to_peak is not None:
            lines.append(f"🟡 День замедляется: без нового импульса добрать +{remaining:.1f}°C за ~{hours_to_peak:.1f}ч будет непросто.")
        else:
            lines.append("🟡 День замедляется: без нового подтверждения сильный добор сверху неочевиден.")
    elif day_state == "UNSTABLE":
        lines.append("⚠️ День нервный: один новый апдейт ещё может резко изменить сценарий.")
    elif past_peak or factors.get("peak_locked"):
        lines.append("📉 Рост почти закончился: пик, похоже, уже сформирован.")
    elif remaining is not None and remaining <= 0.3:
        lines.append("📉 Потенциал почти выбран: сильный добор сверху уже маловероятен.")
    elif status == "on_track":
        detail = f"нужно добрать около +{remaining:.1f}°C" if remaining is not None else "темп пока поддерживается"
        if hours_to_peak is not None:
            lines.append(f"📈 Темп ещё жив: {detail} за ~{hours_to_peak:.1f}ч.")
        else:
            lines.append(f"📈 Темп ещё жив: {detail}.")
    elif status in {"fragile", "behind"}:
        if remaining is not None and hours_to_peak is not None:
            lines.append(f"🟡 Добор ещё возможен, но темп хрупкий: нужно +{remaining:.1f}°C за ~{hours_to_peak:.1f}ч.")
        else:
            lines.append("🟡 Добор ещё возможен, но текущий темп не выглядит уверенным.")
    else:
        lines.append("🟡 Темп дня пока нейтральный: без нового подтверждения сильный добор неочевиден.")

    rain_pen = float(factors.get("rain_penalty") or 0.0)
    cloud_pen = float(factors.get("cloud_penalty") or 0.0)
    sea_pen = float(factors.get("sea_breeze_penalty") or 0.0)
    wind_bonus = float(factors.get("wind_bonus") or 0.0)
    if day_state == "PRE_SUNRISE":
        lines.append("🌙 До рассвета главный сигнал дадут первые дневные обновления аэропорта и старт прогрева.")
    elif rain_pen <= -0.5:
        lines.append("🌧 Главный стоп-фактор: осадки уже мешают прогреву.")
    elif sea_pen <= -0.8:
        lines.append("🌊 Главный стоп-фактор: морской бриз сдерживает дальнейший рост.")
    elif cloud_pen <= -0.8:
        lines.append("☁️ Главный стоп-фактор: облачность режет прогрев.")
    elif wind_bonus >= 0.5 and not (past_peak or factors.get("peak_locked") or day_state == "PEAK_LOCKED"):
        lines.append("🔥 Фон в плюс: ветер помогает добирать температуру.")
    else:
        if past_peak or factors.get("peak_locked") or day_state == "PEAK_LOCKED":
            lines.append("🌥 После пика дальше всё решат ветер, инерция прогрева и следующее airport update.")
        else:
            lines.append("☀️ Фон нейтральный: дальше всё решат солнце, ветер и следующий airport update.")

    consensus_status = consensus_info.get("status")
    if consensus_status in {"confirmed", "soft_confirmed"}:
        confirm_line = "🛰 Соседи подтверждают сценарий."
    elif consensus_status in {"local_hotspot", "local_cool_bias", "mixed"}:
        confirm_line = "🛰 Соседи неидеальны: это делает сценарий менее надёжным."
    else:
        confirm_line = "🛰 По соседям сигнала мало: подтверждение умеренное."

    nowcast_status = nowcast_info.get("status")
    if nowcast_status == "high":
        confirm_line += " Сейчас есть риск быстрой смены сценария."
    elif nowcast_status == "medium":
        confirm_line += " Есть краткосрочный риск, лучше следить за следующим обновлением."

    lines.append(confirm_line)
    if len(lines) < 3 and day_summary and day_state not in {"PRE_SUNRISE", "PEAK_LOCKED", "ACCELERATING", "STALLING", "UNSTABLE", "BUILDING"}:
        lines.append(f"🧭 Состояние дня: {day_summary}.")
    return lines[:3]


def build_tomorrow_key_factors(cfg, fh, fd, tmax_ensemble):
    factors_list = []
    risks_list = []

    cloud = fh.get("cloud_cover")
    if cloud is not None:
        if cloud < 15:
            factors_list.append(f"☀️ ясно: облаков почти нет ({cloud:.0f}%) — солнце не режется")
        elif cloud < 40:
            factors_list.append(f"⛅ небольшая облачность ({cloud:.0f}%) — прогреву почти не мешает")
        elif cloud < 75:
            risks_list.append(f"⛅ переменная облачность ({cloud:.0f}%) — верхушка дня может выйти мягче")
        else:
            risks_list.append(f"☁️ плотная облачность ({cloud:.0f}%) — нагрев заметно слабее")

    precip_prob = fd.get("precip_prob") or 0
    precip_sum = fd.get("precip_sum") or 0
    if precip_prob >= 60:
        risks_list.append(f"🌧 дождь {precip_prob:.0f}% ({precip_sum:.1f}мм)")
    elif precip_prob >= 30:
        risks_list.append(f"🌧 возможны осадки {precip_prob:.0f}%")

    wind_spd = fh.get("wind_spd")
    wind_dir = fh.get("wind_dir")
    if wind_spd is not None and wind_dir is not None:
        wkmh = round(wind_spd)
        wd = int(wind_dir) % 360
        sr = cfg.get("wind_south_range", (135, 225))
        cr = cfg.get("wind_cold_range", (315, 90))
        if sr[0] <= wd <= sr[1]:
            factors_list.append(f"🔥 южный ветер {wkmh}км/ч — теплее")
        elif wd >= cr[0] or wd <= cr[1]:
            risks_list.append(f"❄️ северный ветер {wkmh}км/ч — холоднее")

    dew = fh.get("dew_point")
    if dew is not None and tmax_ensemble is not None:
        sprd = tmax_ensemble - dew
        if sprd >= 15:
            factors_list.append(f"💧 сухой воздух (спред {sprd:.0f}°C)")
        elif sprd <= 5:
            risks_list.append(f"💧 влажно (спред {sprd:.0f}°C) — нагрев медленный")

    return factors_list, risks_list


def build_tomorrow_focus_lines(
    tmax_ensemble,
    today_max,
    model_values,
    factors_list=None,
    risks_list=None,
):
    factors_list = factors_list or []
    risks_list = risks_list or []
    lines = []

    if tmax_ensemble is not None and today_max is not None:
        diff = float(tmax_ensemble) - float(today_max)
        if diff >= 2.5:
            lines.append(f"🌡 Базовый сценарий: завтра заметно теплее сегодня, примерно на {diff:.1f}°C.")
        elif diff >= 0.8:
            lines.append(f"🌡 Базовый сценарий: завтра немного теплее сегодня, примерно на {diff:.1f}°C.")
        elif diff <= -2.5:
            lines.append(f"🌡 Базовый сценарий: завтра заметно холоднее сегодня, примерно на {abs(diff):.1f}°C.")
        elif diff <= -0.8:
            lines.append(f"🌡 Базовый сценарий: завтра немного холоднее сегодня, примерно на {abs(diff):.1f}°C.")
        else:
            lines.append("🌡 Базовый сценарий: завтра близко к сегодняшнему дню.")

    values = [v for v in (model_values or []) if v is not None]
    if len(values) >= 2:
        spread = max(values) - min(values)
        if spread < 0.8:
            lines.append("📡 Модели согласованы: базовый сценарий выглядит устойчивым.")
        elif spread < 1.5:
            lines.append("📡 Модели близки: сценарий рабочий, но без большого запаса.")
        else:
            lines.append("⚠️ Модели расходятся: завтрашний сценарий пока хрупкий.")

    if factors_list:
        lines.append(f"✅ Главный плюс: {factors_list[0]}.")
    elif risks_list:
        lines.append(f"⚠️ Главный риск: {risks_list[0]}.")

    if risks_list and len(lines) < 3:
        lines.append(f"⚠️ Главный риск: {risks_list[0]}.")

    return lines[:3]


def build_tomorrow_expert_lines(
    cfg,
    icao,
    fh,
    fd,
    models,
    tmax_ensemble,
    today_max,
    tmr_odds,
    get_outcome,
    analyze_cape,
    analyze_cloud_type,
    analyze_soil_moisture,
    analyze_sea_breeze,
):
    exp = []

    all_vals = [v for v in models.values() if v is not None]
    if len(all_vals) >= 2:
        lo, hi = min(all_vals), max(all_vals)
        spread_v = hi - lo
        if spread_v < 0.8:
            exp.append(f"📡 Все модели согласны: диапазон {lo:.1f}–{hi:.1f}°C (разброс {spread_v:.1f}°C) — <b>прогноз надёжный</b>.")
        elif spread_v < 1.5:
            exp.append(f"📡 Небольшое расхождение моделей: {lo:.1f}–{hi:.1f}°C (±{spread_v:.1f}°C) — умеренная уверенность.")
        else:
            exp.append(f"📡 ⚠️ Модели расходятся: {lo:.1f}–{hi:.1f}°C (разброс {spread_v:.1f}°C) — неопределённость высокая. Возможен исход {get_outcome(lo, icao)} или {get_outcome(hi, icao)}.")

    dew = fh.get("dew_point")
    if dew is not None and tmax_ensemble is not None:
        sprd = tmax_ensemble - dew
        hum = fh.get("humidity")
        hum_str = f", влажность {hum:.0f}%" if hum else ""
        if sprd >= 15:
            exp.append(f"💧 Воздух завтра очень сухой (спред T–Td={sprd:.1f}°C{hum_str}) — солнце будет эффективно греть, потерь на испарение минимум.")
        elif sprd >= 7:
            exp.append(f"💧 Влажность умеренная (спред {sprd:.1f}°C{hum_str}) — нагрев нормальный, без явных потерь.")
        else:
            exp.append(f"💧 Воздух влажный (спред {sprd:.1f}°C{hum_str}) — часть солнечной энергии уйдёт на испарение, прогрев замедлен.")

    cape_risk, cape_penalty, cape_desc = analyze_cape(fh.get("cape"), fh.get("lifted_index"))
    if cape_desc:
        exp.append(f"⚡ Конвекция: {cape_desc}")

    cloud_type, cloud_pen, cloud_desc = analyze_cloud_type(
        fh.get("cloud_low"), fh.get("cloud_mid"), fh.get("cloud_high"), fh.get("cloud_cover")
    )
    if cloud_type:
        exp.append(f"{cloud_type}: {cloud_desc}")

    wind_spd = fh.get("wind_spd")
    wind_dir = fh.get("wind_dir")
    if wind_spd is not None and wind_dir is not None:
        wkmh = round(wind_spd)
        wd = int(wind_dir) % 360
        sr = cfg.get("wind_south_range", (135, 225))
        cr = cfg.get("wind_cold_range", (315, 90))
        wr = cfg.get("wind_west_range", (255, 315))
        if sr[0] <= wd <= sr[1]:
            exp.append(f"🔥 Южный ветер {wkmh} км/ч приносит более тёплый воздух. Это помогает температуре расти и может поднять максимум выше модели.")
        elif wd >= cr[0] or wd <= cr[1]:
            exp.append(f"❄️ Северный ветер {wkmh} км/ч приносит более холодный воздух. Из-за этого температура скорее пойдёт к нижней границе модельного диапазона.")
        elif wr[0] <= wd <= wr[1]:
            exp.append(f"🌊 Ветер западный {wkmh} км/ч — влажный морской воздух. Умеренное охлаждение, возможна облачность.")
        elif wkmh <= 10:
            exp.append(f"💨 Ветер слабый ({wkmh} км/ч) — заметного притока более тёплого или холодного воздуха нет. Дальше всё в основном зависит от солнца и облаков.")

    precip_prob = fd.get("precip_prob") or 0
    precip_sum = fd.get("precip_sum") or 0
    if precip_prob >= 60:
        exp.append(f"🌧 Высокая вероятность дождя ({precip_prob:.0f}%, {precip_sum:.1f}мм) — мокрая поверхность поглощает тепло на испарение, MAX существенно снижается.")
    elif precip_prob >= 30:
        exp.append(f"🌧 Возможны осадки ({precip_prob:.0f}%) — при реализации MAX будет ниже прогноза.")

    soil_type, soil_pen, soil_desc = analyze_soil_moisture(fh.get("soil_moisture"), precip_prob)
    if soil_desc and soil_pen != 0:
        exp.append(f"🌱 Почва: {soil_desc}")

    if icao in ("EGLC", "LLBG") and tmax_ensemble is not None:
        wind_spd_tmr = fh.get("wind_spd")
        wind_dir_tmr = fh.get("wind_dir")
        wind_kt_tmr = round(wind_spd_tmr / 1.852) if wind_spd_tmr else None
        sb_risk, sb_pen, sb_desc = analyze_sea_breeze(
            icao, tmax_ensemble, str(int(wind_dir_tmr) % 360) if wind_dir_tmr else None, wind_kt_tmr, 14, fh
        )
        if sb_desc:
            exp.append(f"🌊 Морской бриз (прогноз): {sb_desc}")

    if today_max is not None and tmax_ensemble is not None:
        diff = tmax_ensemble - today_max
        if abs(diff) < 0.5:
            exp.append(f"📅 Завтра похоже на сегодня ({today_max:.1f}°C) — стабильная погода.")
        elif diff > 0:
            exp.append(f"📅 Потепление на {diff:.1f}°C относительно сегодня ({today_max:.1f}°C) — {'приходит тёплый воздух' if diff > 2 else 'незначительный рост'}.")
        else:
            exp.append(f"📅 Похолодание на {abs(diff):.1f}°C относительно сегодня ({today_max:.1f}°C) — {'смена воздушной массы' if abs(diff) > 2 else 'незначительное снижение'}.")

    if tmax_ensemble is not None:
        exact_outcome = get_outcome(tmax_ensemble, icao)
        our_key = exact_outcome.replace("°C", "")
        market_p = tmr_odds.get(our_key) if tmr_odds else None
        if market_p is not None:
            if market_p < 0.25:
                exp.append(f"<b>💹 Итог: прогноз {tmax_ensemble:.1f}°C → {exact_outcome}. Рынок даёт этот исход лишь {market_p:.0%} — потенциальный эдж!</b>")
            elif market_p > 0.75:
                exp.append(f"<b>Итог: прогноз {tmax_ensemble:.1f}°C → {exact_outcome}. Рынок уже оценивает {market_p:.0%} — переоценён, осторожно.</b>")
            else:
                exp.append(f"<b>Итог: прогноз {tmax_ensemble:.1f}°C → {exact_outcome}. Рынок {market_p:.0%} — умеренное совпадение.</b>")
        else:
            exp.append(f"<b>Итог: прогноз {tmax_ensemble:.1f}°C → {exact_outcome}.</b>")

    return exp


def build_today_expert_lines(
    icao,
    temp,
    d,
    fh,
    spread,
    factors,
    st,
    fcst_val,
    method,
    hours_to_peak,
    model_ref,
    model_range,
    day_max_observed,
    get_outcome,
    analyze_cape,
    analyze_cloud_type,
    analyze_soil_moisture,
    analyze_sea_breeze,
    now_local_h,
):
    exp = []

    cape_risk, cape_penalty, cape_desc = analyze_cape(fh.get("cape"), fh.get("lifted_index"))
    if cape_desc:
        exp.append(f"⚡ Конвекция: {cape_desc}")

    cloud_type, cloud_pen, cloud_desc = analyze_cloud_type(
        fh.get("cloud_low"), fh.get("cloud_mid"), fh.get("cloud_high"), fh.get("cloud_cover")
    )
    if cloud_type and cloud_type not in ("☀️ Ясно",):
        exp.append(f"{cloud_type}: {cloud_desc}")

    sb_risk, sb_penalty, sb_desc = analyze_sea_breeze(
        icao, temp, d.get("wind_dir"), d.get("wind_kt"), now_local_h, fh
    )
    if sb_desc:
        exp.append(f"🌊 Морской бриз: {sb_desc}")

    soil_type, soil_pen, soil_desc = analyze_soil_moisture(
        fh.get("soil_moisture"), factors.get("rain_penalty", 0)
    )
    if soil_desc and soil_pen != 0:
        exp.append(f"🌱 Почва: {soil_desc}")

    humidity_val = fh.get("humidity") or (
        max(0, min(100, round(100 - 5 * (d["temp_c"] - d["dewpoint_c"]))))
        if d.get("temp_c") is not None and d.get("dewpoint_c") is not None else None
    )
    if spread is not None:
        if spread >= 15:
            exp.append(f"💧 Воздух очень сухой (спред T–Td={spread:.1f}°C, влажность ~{humidity_val:.0f}%) — солнечная энергия вся идёт в нагрев, испарения нет. Это сильный плюс к максимуму.")
        elif spread >= 8:
            exp.append(f"💧 Влажность умеренная (спред {spread:.1f}°C, ~{humidity_val:.0f}%) — часть солнца тратится на испарение, прогрев немного замедлен.")
        elif spread < 4:
            exp.append(f"💧 Воздух влажный (спред {spread:.1f}°C, ~{humidity_val:.0f}%) — высокая влажность тормозит прогрев, может быть облачность или туман.")

    wind_lbl = factors.get("wind_label", "")
    wind_bon = factors.get("wind_bonus", 0.0)
    wind_kt = d.get("wind_kt") or 0
    wind_kmh = round(wind_kt * 1.852)
    wind_dir_s = d.get("wind_dir") or "—"

    if "горяч" in wind_lbl.lower() or "🔥" in wind_lbl:
        exp.append(f"🔥 Ветер {wind_dir_s}° {wind_kmh} км/ч несёт более тёплый воздух. Это добавляет примерно +{wind_bon:.1f}°C к прогнозу.")
    elif "холод" in wind_lbl.lower() or "❄️" in wind_lbl:
        exp.append(f"❄️ Ветер {wind_dir_s}° {wind_kmh} км/ч несёт более холодный воздух с севера или запада. Это снижает максимум примерно на {abs(wind_bon):.1f}°C и мешает росту температуры.")
    elif "морск" in wind_lbl.lower() or "🌊" in wind_lbl:
        exp.append(f"🌊 Ветер {wind_dir_s}° {wind_kmh} км/ч — морской бриз, несёт влажный прохладный воздух. Штраф {abs(wind_bon):.1f}°C, нагрев умеренный.")
    else:
        if wind_kmh <= 10:
            exp.append(f"💨 Ветер слабый ({wind_kmh} км/ч) — почти штиль. Сильного влияния ветра нет, поэтому дальше всё в основном решают солнце и облачность.")
        else:
            exp.append(f"💨 Ветер {wind_dir_s}° {wind_kmh} км/ч — нейтральный, существенно не влияет на MAX.")

    growth_label = factors.get("growth_label")
    growth_bias = float(factors.get("growth_bias") or 0.0)
    if growth_label:
        if abs(growth_bias) >= 0.2:
            bias_text = f"поправка {growth_bias:+.1f}°C"
            exp.append(f"📈 Темп роста: {growth_label}. Сейчас это даёт {bias_text} к базовому сценарию.")
        else:
            exp.append(f"📈 Темп роста: {growth_label}.")

    clear_morning_label = factors.get("clear_morning_label")
    if clear_morning_label:
        exp.append(f"☀️ Утренний добор: {clear_morning_label}.")

    rain_pen = factors.get("rain_penalty", 0.0)
    ts_pen = factors.get("ts_penalty", 0.0)
    if ts_pen < -1.0:
        ts_start = factors.get("ts_start_utc")
        if ts_start:
            ts_day, ts_hour = ts_start
            ts_time_str = f"начало ~{ts_hour:02d}:00 UTC"
        else:
            ts_time_str = "время неизвестно"
        exp.append(f"⛈ В прогнозе для авиации есть риск грозы ({ts_time_str}) — это около -{abs(ts_pen):.1f}°C к максимуму. Ливень и плотные облака быстро сбивают прогрев.")
    elif rain_pen < -0.5:
        exp.append(f"🌧 {factors.get('precip_label','Осадки').capitalize()} — штраф -{abs(rain_pen):.1f}°C. Мокрая поверхность поглощает тепло на испарение, нагрев замедляется.")

    stats_log = st.get("stats_log", [])
    if stats_log:
        from datetime import datetime, timedelta, timezone
        today_date = datetime.now(timezone.utc).date()
        yesterday_date = today_date - timedelta(days=1)
        yesterday_record = None
        for rec in reversed(stats_log):
            try:
                rec_date = datetime.strptime(rec.get("date", ""), "%Y-%m-%d").date()
                if rec_date == yesterday_date:
                    yesterday_record = rec
                    break
            except Exception:
                pass

        if yesterday_record and "real_max" in yesterday_record:
            yesterday_max = yesterday_record["real_max"]
            diff = fcst_val - yesterday_max if fcst_val is not None else None
            if diff is not None:
                if abs(diff) < 0.5:
                    exp.append(f"📅 Сравнение: вчера {yesterday_max:.1f}°C, сегодня прогноз {fcst_val:.1f}°C — стабильная погода.")
                elif diff > 0:
                    exp.append(f"📅 Потепление на {diff:.1f}°C относительно вчера ({yesterday_max:.1f}°C) — {'приходит тёплый воздух' if diff > 2 else 'небольшой рост температуры'}.")
                else:
                    exp.append(f"📅 Похолодание на {abs(diff):.1f}°C относительно вчера ({yesterday_max:.1f}°C) — {'смена воздушной массы' if abs(diff) > 2 else 'небольшое снижение'}.")

    exact_outcome = get_outcome(fcst_val, icao) if fcst_val is not None else "?"
    if method == "ACTUAL_MAX":
        if factors.get("peak_locked") and not factors.get("past_peak") and factors.get("peak_lock_reason"):
            exp.append(f"📉 Температура уже откатывается: {factors.get('peak_lock_reason')}. Скорее всего новый дневной пик уже не появится.")
        if model_ref is not None:
            delta = fcst_val - model_ref
            if abs(delta) <= 0.5:
                exp.append(f"📊 Модели дали {model_ref:.1f}°C, факт {fcst_val:.1f}°C — попали точно (Δ{delta:+.1f}°C). Хорошая точность на сегодня.")
            elif delta > 0:
                exp.append(f"📊 Модели дали {model_ref:.1f}°C, факт {fcst_val:.1f}°C — недооценка на {delta:.1f}°C.")
            else:
                exp.append(f"📊 Модели дали {model_ref:.1f}°C, факт {fcst_val:.1f}°C — переоценка на {abs(delta):.1f}°C.")
        if factors.get("has_inversion"):
            exp.append(f"⚠️ На высоте есть тёплый слой воздуха, который мешает облакам активно расти. Поэтому к прогнозу добавлен сдерживающий штраф {abs(factors.get('inversion_penalty',0)):.1f}°C.")
        exp.append(f"<b>Итог: MAX {fcst_val:.1f}°C → {exact_outcome}.</b>")

    elif method == "TREND_BASED":
        t_min_str = f"{hours_to_peak*60:.0f} мин"
        if model_ref is not None:
            delta = fcst_val - model_ref
            if abs(delta) <= 0.5:
                exp.append(f"📊 Тренд ({fcst_val:.1f}°C) и модели ({model_ref:.1f}°C) совпадают — <b>высокая уверенность</b>. До пика {t_min_str}.")
            elif delta > 0:
                exp.append(f"📊 Тренд {fcst_val:.1f}°C, модели {model_ref:.1f}°C — реальность обгоняет модели на {delta:.1f}°C.")
            else:
                exp.append(f"📊 Тренд {fcst_val:.1f}°C, модели {model_ref:.1f}°C — модели ожидают больше на {abs(delta):.1f}°C.")
        if factors.get("has_inversion"):
            t850_v = fh.get("t850")
            exp.append(f"⚠️ Инверсия ({t850_v:.1f}°C на 850hPa > T поверхности) — тёплый слой выше ограничивает дальнейший рост.")
        peak_confirmed = (
            day_max_observed is not None and temp is not None and day_max_observed > fcst_val + 0.3 and temp < day_max_observed - 0.4
        )
        if peak_confirmed:
            exp.append(f"<b>Итог: MAX уже достигнут {fcst_val:.1f}°C → {exact_outcome}.</b>")
        else:
            exp.append(f"<b>Итог: ожидаю MAX {fcst_val:.1f}°C → {exact_outcome}.</b>")

    else:
        t_str = f"{hours_to_peak:.1f}ч" if hours_to_peak < 24 else "—"
        if model_ref is not None and temp is not None:
            remaining_rise = model_ref - temp
            if remaining_rise <= 0:
                exp.append(f"📊 ⚠️ Текущая T ({temp:.1f}°C) уже достигла модельного MAX ({model_ref:.1f}°C) — до расчётного пика ещё {t_str}.")
            elif remaining_rise <= 1.5:
                exp.append(f"📊 Текущая T {temp:.1f}°C, осталось добрать {remaining_rise:.1f}°C до модельного MAX {model_ref:.1f}°C — умеренный рост за {t_str}.")
            else:
                exp.append(f"📊 Текущая T {temp:.1f}°C, модели ожидают рост ещё на {remaining_rise:.1f}°C → MAX {model_ref:.1f}°C. До пика {t_str} — есть запас.")

        if model_range:
            spread_v = model_range[1] - model_range[0]
            lo, hi = model_range[0], model_range[1]
            if spread_v >= 1.5:
                exp.append(f"📡 Модели расходятся: {lo:.1f}–{hi:.1f}°C (разброс {spread_v:.1f}°C) — высокая неопределённость. Диапазон исходов: от {get_outcome(lo,icao)} до {get_outcome(hi,icao)}.")
            elif spread_v < 0.8:
                exp.append(f"📡 Все модели согласны: {lo:.1f}–{hi:.1f}°C (разброс {spread_v:.1f}°C) — прогноз надёжный.")

        if factors.get("has_inversion"):
            t850_v = fh.get("t850")
            exp.append(f"⚠️ Инверсия ({t850_v:.1f}°C на 850hPa) — потолок прогрева. Температура не вырастет выше инверсионного слоя.")

        peak_confirmed = (
            day_max_observed is not None and temp is not None and day_max_observed > fcst_val + 0.3 and temp < day_max_observed - 0.4
        )
        if peak_confirmed:
            exp.append(f"<b>Итог: MAX уже достигнут {fcst_val:.1f}°C → {exact_outcome}.</b>")
        else:
            exp.append(f"<b>Итог: ожидаю MAX {fcst_val:.1f}°C → {exact_outcome}.</b>")

    return exp
