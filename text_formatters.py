from typing import Dict, Iterable, List, Optional


def format_temperature_sources_line(metar_temp_raw, wu_temp) -> Optional[str]:
    if wu_temp is not None and metar_temp_raw is not None:
        diff = float(wu_temp) - float(metar_temp_raw)
        diff_str = f" Δ{diff:+.0f}" if abs(diff) >= 0.5 else ""
        return f"  📡 METAR: <b>{float(metar_temp_raw):.1f}°C</b> | 🎯 WU live: <b>{float(wu_temp):.1f}°C</b>{diff_str}"
    if metar_temp_raw is not None:
        return f"  📡 METAR: <b>{float(metar_temp_raw):.1f}°C</b>"
    return None


def format_conditions_line(wind_str: str, weather_str: str, humidity) -> str:
    hum_str = f" | 💦 {float(humidity):.0f}%" if humidity is not None else ""
    return f"  💨 {wind_str} | {weather_str}{hum_str}"


def format_spread_line(spread, td_str: str) -> Optional[str]:
    if spread is None:
        return None
    return f"  💧 Спред T–Td: <b>{float(spread):.1f}°C</b> (точка росы {td_str})"


def format_models_line(models: Dict[str, float], spread=None) -> Optional[str]:
    if not models:
        return None
    line = "📡 Модели: " + " | ".join(f"{name} {value:.1f}" for name, value in models.items())
    if spread is not None:
        line += f" | разброс {float(spread):.1f}°C"
    return line


def format_verdict_line(verdict_counts: Dict[str, int], decision_key: str, label: str) -> Optional[str]:
    good = verdict_counts.get(f"{decision_key}:good", 0)
    bad = verdict_counts.get(f"{decision_key}:bad", 0)
    mixed = verdict_counts.get(f"{decision_key}:mixed", 0)
    if not (good or bad or mixed):
        return None
    parts = [f"good {good}", f"bad {bad}"]
    if mixed:
        parts.append(f"mixed {mixed}")
    return f"  {label}: " + " | ".join(parts)


def format_status_problem_line(mark: str, name: str, problems: Iterable[str]) -> str:
    return f"{mark} {name}: {'; '.join(problems)}"


def format_human_freshness_line(
    metar_age_min,
    runtime_status: Optional[str] = None,
    runtime_publish_status: Optional[str] = None,
) -> str:
    if runtime_status in {"failed", "blocked"}:
        return "Свежесть: последнее обновление дошло не полностью, поэтому ответ лучше читать осторожно."
    if runtime_status == "partial":
        return "Свежесть: данные обновились частично, сценарий рабочий, но без большого запаса."
    if metar_age_min is None:
        return "Свежесть: время последнего обновления аэропорта сейчас не определено."
    age = int(metar_age_min)
    if age <= 10:
        return f"Свежесть: данные свежие, обновление аэропорта было {age} мин назад."
    if age <= 25:
        return f"Свежесть: данные ещё рабочие, обновление аэропорта было {age} мин назад."
    if age <= 35:
        return f"Свежесть: данные всё ещё пригодны, но уже не самые свежие — обновление было {age} мин назад."
    line = f"Свежесть: обновление аэропорта уже заметно стареет — {age} мин назад."
    if runtime_publish_status in {"stale", "blocked"}:
        line += " Возможен сдвиг сценария до следующего обновления."
    return line


def format_human_trust_line(
    confidence,
    *,
    airport_quality_score: Optional[float] = None,
    runtime_status: Optional[str] = None,
    runtime_publish_status: Optional[str] = None,
    safety_status: Optional[str] = None,
    model_spread: Optional[float] = None,
    early_day_mode: bool = False,
    late_day_mode: bool = False,
) -> str:
    try:
        conf = float(confidence)
    except Exception:
        conf = None

    if runtime_status in {"failed", "blocked"} or runtime_publish_status == "blocked":
        return "Надёжность: низкая — данные дошли не до конца, это не тот ответ, которому стоит полностью доверять."
    if safety_status == "danger":
        return "Надёжность: низкая — в текущем сценарии есть красные флаги, лучше ждать подтверждение."
    if runtime_status == "partial":
        return "Надёжность: средняя — сценарий читается, но последнее обновление прошло частично."
    if safety_status in {"watch", "caution"}:
        return "Надёжность: средняя — базовый сценарий есть, но у него сейчас нет большого запаса."

    if early_day_mode:
        if conf is not None and conf >= 85 and (airport_quality_score is None or airport_quality_score >= 0.8):
            return "Надёжность: средняя — данные свежие, но это всё ещё ранний сценарий до основного дневного прогрева."
        if conf is not None and conf >= 70:
            return "Надёжность: средняя — день ещё формируется, поэтому верхний сценарий лучше подтверждать следующими дневными обновлениями."
        return "Надёжность: пониженная — сейчас слишком ранний этап дня для уверенного вывода по максимуму."

    if conf is not None and conf >= 85 and (airport_quality_score is None or airport_quality_score >= 0.8):
        if late_day_mode:
            return "Надёжность: высокая — день уже закрывается, и текущий максимум пока выглядит устойчиво."
        if model_spread is not None and model_spread <= 1.2:
            return "Надёжность: высокая — данные свежие, а модели между собой почти не спорят."
        return "Надёжность: высокая — свежие данные и сценарий выглядит устойчиво."
    if conf is not None and conf >= 70:
        if late_day_mode:
            if model_spread is not None and model_spread >= 2.5:
                return "Надёжность: средняя — день уже близок к закрытию, но модели между собой заметно спорят."
            return "Надёжность: средняя — основной максимум, похоже, уже выбран, но финальное закрытие лучше подтвердить ещё одним обновлением."
        if model_spread is not None and model_spread >= 2.5:
            return "Надёжность: средняя — базовый сценарий есть, но модели спорят между собой."
        return "Надёжность: средняя — сценарий есть, но до пика ещё остаётся пространство для сдвига."
    if late_day_mode:
        return "Надёжность: пониженная — день уже закрывается, но финальный максимум лучше подтвердить ещё одним обновлением."
    return "Надёжность: пониженная — лучше дождаться ещё одного обновления перед уверенным выводом."


def format_human_model_agreement_line(model_spread: Optional[float], model_count: int = 0) -> Optional[str]:
    if model_spread is None or model_count <= 1:
        return None
    if model_spread <= 1.2:
        return f"Модели в целом согласны между собой: разброс всего {float(model_spread):.1f}°C."
    if model_spread <= 2.5:
        return f"Модели расходятся умеренно: разброс около {float(model_spread):.1f}°C."
    return f"Модели спорят заметно: разброс уже {float(model_spread):.1f}°C."


def format_human_safety_risk_line(audit: Optional[Dict]) -> Optional[str]:
    if not audit:
        return None
    status = audit.get("status")
    if status == "ok":
        return None

    issues = audit.get("issues") or []
    first_issue = issues[0].get("message") if issues else None
    if status == "danger":
        base = "⚠️ Сейчас есть серьёзный риск, поэтому прогноз лучше читать без большого запаса."
    elif status == "watch":
        base = "⚠️ Есть заметный риск, из-за которого сценарий может ещё сдвинуться."
    else:
        base = "⚠️ Есть ограничения, из-за которых сценарий пока не выглядит полностью устойчивым."

    if first_issue:
        return f"{base} {_humanize_safety_issue_message(first_issue)}"
    return base


def format_human_airport_truth_line(raw_line: Optional[str]) -> Optional[str]:
    if not raw_line:
        return None

    line = str(raw_line).strip()
    replacements = {
        "Airport source:": "По данным аэропорта:",
        "airport update стареет": "обновление аэропорта уже не самое свежее",
        "airport update свежий": "обновление аэропорта свежее",
        "свежее airport update": "свежее обновление аэропорта",
        "airport update ещё рабочий": "обновление аэропорта ещё рабочее",
        "airport update": "обновление аэропорта",
    }
    for source, target in replacements.items():
        line = line.replace(source, target)
    return line


def format_human_reason_lines(
    reason_lines: Iterable[str],
    *,
    max_items: int = 4,
) -> List[str]:
    cleaned: List[str] = []
    seen = set()
    replacements = {
        "airport update": "обновление аэропорта",
        "METAR-данных": "данных соседних аэропортов",
        "METAR": "аэропортовые наблюдения",
        "model": "модельный",
        "runtime": "рабочий",
        "publish": "публикация",
        "следующий обновление аэропорта": "следующее обновление аэропорта",
    }

    for raw in reason_lines:
        if not raw:
            continue
        text = str(raw).strip()
        for source, target in replacements.items():
            text = text.replace(source, target)
        text = " ".join(text.split())
        if text in seen:
            continue
        seen.add(text)
        cleaned.append(text)
        if len(cleaned) >= max_items:
            break
    return cleaned


def format_human_status_label(
    *,
    runtime_status: Optional[str] = None,
    runtime_publish_status: Optional[str] = None,
    is_ltac: bool = False,
) -> Optional[str]:
    if runtime_status in {"failed", "blocked"} or runtime_publish_status == "blocked":
        prefix = "LTAC" if is_ltac else "Ответ"
        return f"⚠️ <b>{prefix} сейчас в режиме с ограничениями.</b>"
    if runtime_status == "partial":
        prefix = "LTAC" if is_ltac else "Ответ"
        return f"⚠️ <b>{prefix} сейчас частично ограничен.</b>"
    return None


def format_human_runtime_risk_line(
    stage: Optional[str],
    reason: Optional[str],
) -> Optional[str]:
    if not stage and not reason:
        return None

    stage_labels = {
        "publish": "финальный ответ собрался не полностью",
        "parse": "часть наблюдений не удалось разобрать",
        "metar_fetch": "аэропортовые данные не пришли вовремя",
        "state": "обновление состояния прошло не полностью",
    }
    reason_labels = {
        "trade_snapshot_not_ready": "данные обновились, но итоговый ответ ещё не успел полностью собраться",
        "metar_unavailable": "аэропортовые наблюдения сейчас недоступны",
        "temperature_missing": "в свежем наблюдении не хватило температуры",
        "source_unavailable": "источник данных сейчас недоступен",
        "validation_failed": "последнее обновление не прошло внутреннюю проверку",
    }

    human_stage = stage_labels.get(stage, None)
    human_reason = reason_labels.get(reason, None)

    if human_stage and human_reason:
        return f"⚠️ Ограничение: {human_stage}; {human_reason}."
    if human_reason:
        return f"⚠️ Ограничение: {human_reason}."
    if human_stage:
        return f"⚠️ Ограничение: {human_stage}."
    return f"⚠️ Ограничение: {reason or stage}."


def _humanize_safety_issue_message(message: str) -> str:
    text = str(message).strip()
    replacements = {
        "разные части бота дают разные MAX": "сигналы внутри системы пока расходятся по ожидаемому максимуму",
        "аэропорт уже у модельного потолка задолго до пика, низкий MAX опасен": "аэропорт уже близко к ожидаемому потолку, поэтому низкий сценарий выглядит ненадёжно",
        "уверенность ограничена до": "уровень уверенности пришлось понизить до",
        "forecast ниже уже наблюденного MAX": "прогноз не должен быть ниже уже достигнутого максимума",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    return text
