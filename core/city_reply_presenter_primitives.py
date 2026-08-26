import re
from typing import Any, Dict, Iterable, Optional

from core.city_reply_context import CityReplyContextContract
from core.text_formatters import (
    format_human_runtime_risk_line,
    format_human_safety_risk_line,
)

_LATE_DAY_DUPLICATE_HINTS = (
    "день почти закрыт",
    "рост почти закончился",
    "пик, похоже, уже сформирован",
    "пик уже был",
    "максимум почти выбран",
    "сильный добор сверху",
    "потенциал почти выбран",
    "до пика",
)

_EARLY_DAY_DUPLICATE_HINTS = (
    "день ещё не начался",
    "день только формируется",
    "до активного прогрева",
    "основной дневной ход",
    "после рассвета",
    "ранний этап дня",
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _looks_like_late_day_duplicate(line: str) -> bool:
    normalized = str(line or "").strip().lower()
    return any(fragment in normalized for fragment in _LATE_DAY_DUPLICATE_HINTS)


def _looks_like_early_day_duplicate(line: str) -> bool:
    normalized = str(line or "").strip().lower()
    return any(fragment in normalized for fragment in _EARLY_DAY_DUPLICATE_HINTS)


def _late_day_close_line(*, forecast_value: float, day_max_observed: Optional[float]) -> str:
    if day_max_observed is not None and abs(float(day_max_observed) - float(forecast_value)) <= 0.3:
        return f"📉 Базовый сценарий: день, скорее всего, закроется текущим максимумом <b>{day_max_observed:.1f}°C</b>."
    return f"📉 Базовый сценарий: день, скорее всего, закроется около <b>{forecast_value:.1f}°C</b> без заметного добора сверху."


def _strip_html(text: Optional[str]) -> str:
    return _HTML_TAG_RE.sub("", str(text or "")).strip()


def _clean_fragment(text: Optional[str]) -> Optional[str]:
    cleaned = _strip_html(text).strip()
    if not cleaned:
        return None
    return cleaned.rstrip(".")


def _build_models_taf_line(
    *,
    model_agreement_line: Optional[str],
    forecast_value: float,
    taf_tx: Optional[float],
) -> Optional[str]:
    parts = []
    model_fragment = _clean_fragment(model_agreement_line)
    if model_fragment:
        parts.append(model_fragment)
    if taf_tx is not None:
        diff = float(forecast_value) - float(taf_tx)
        if abs(diff) <= 0.7:
            parts.append(f"TAF рядом: TX {taf_tx:.1f}°C")
        else:
            parts.append(f"TAF {taf_tx:.1f}°C, расхождение {diff:+.1f}°C")
    if not parts:
        return None
    return "; ".join(parts) + "."


def _apply_phrase_guardrail(text: Optional[str], *, temperature_phase: str, time_of_day_phase: str) -> Optional[str]:
    if not text:
        return text
    guarded = str(text)
    if temperature_phase in {"past_peak", "closing_day"}:
        guarded = guarded.replace("до пика ещё", "день уже закрывается, поэтому до пика больше не считаем")
        guarded = guarded.replace("ещё можем", "без нового факта уже не ждём")
        guarded = guarded.replace("добор ещё возможен", "заметный добор уже маловероятен")
        guarded = guarded.replace("пик уже близко", "пик уже был")
        guarded = guarded.replace("следующий METAR подтвердит рост", "следующий METAR только подтвердит, что closeout остаётся в силе")
        guarded = guarded.replace("перепишем максимум", "увидим новый факт выше текущего максимума")
    if time_of_day_phase in {"night", "late_night", "dawn"}:
        guarded = guarded.replace("середина дня", "ранняя часть дня")
        guarded = guarded.replace("пик уже рядом", "до дневного пика ещё далеко")
    return guarded


def _market_relation_summary(alignment_line: Optional[str]) -> str:
    plain = _strip_html(alignment_line)
    if not plain:
        return "рынок сейчас без явного температурного перевеса"
    for pattern in (
        r"рынок выше нас на\s*([+\-]?\d+(?:\.\d+)?)°c",
        r"мы выше на\s*([+\-]?\d+(?:\.\d+)?)°c",
    ):
        match = re.search(pattern, plain, re.IGNORECASE)
        if match:
            delta = match.group(1)
            if "рынок выше нас" in match.group(0).lower():
                return f"рынок выше нас на +{abs(float(delta)):.1f}°C"
            return f"рынок ниже нас на +{abs(float(delta)):.1f}°C"
    if "совпадаем" in plain.lower():
        return "мы примерно на уровне рынка"
    return _clean_fragment(plain) or "рынок сейчас без явного температурного перевеса"


def _build_low_confidence_clause(
    *,
    context: CityReplyContextContract,
    confidence: float,
    spread: Optional[float],
) -> Optional[str]:
    try:
        conf = float(confidence)
    except Exception:
        conf = None
    safety_status = (context.safety_context.safety_audit or {}).get("status")
    early_warning = context.growth_context.early_warning_info or {}
    freshness_context = context.freshness_context

    if context.safety_context.runtime_status in {"failed", "blocked", "partial"}:
        return "Уверенность ниже: последний цикл данных прошёл не полностью."
    if safety_status in {"danger", "watch", "caution"}:
        return "Уверенность ниже: safety-check уже видит красный или жёлтый флаг."
    if freshness_context.metar_age_min is not None and float(freshness_context.metar_age_min) >= 35:
        return f"Уверенность ниже: METAR уже стареет, {int(float(freshness_context.metar_age_min))} мин без новой сводки."
    if spread is not None and spread <= 4:
        return "Уверенность ниже: воздух влажный, и дальнейший прогрев читается хуже."
    if freshness_context.model_spread is not None and freshness_context.model_spread >= 2.5:
        return f"Уверенность ниже: модели спорят на {float(freshness_context.model_spread):.1f}°C."
    if early_warning.get("status") in {"break_risk", "upstream_risk", "fragile", "stalling"}:
        summary = _clean_fragment(early_warning.get("summary"))
        if summary:
            return f"Уверенность ниже: {summary}."
    if conf is not None and conf < 70:
        return "Уверенность ниже: сценарий пока не получил достаточно чистого подтверждения."
    return None


def _build_now_lines(
    *,
    temperature_phase: str,
    current_temp: float,
    day_max_observed: Optional[float],
    metar_age_min: Optional[float],
    spread: Optional[float],
    trajectory_info: Dict[str, Any],
    conditions_line: str,
) -> list[str]:
    age_text = "METAR age неизвестен"
    if metar_age_min is not None:
        age_text = f"METAR {int(float(metar_age_min))} мин"

    current_line = f"{age_text} | сейчас {float(current_temp):.1f}°C"
    if day_max_observed is not None:
        current_line += f" | максимум дня уже {float(day_max_observed):.1f}°C"
    trend_rate = trajectory_info.get("trend_rate")
    if trend_rate is not None:
        current_line += f" | темп {float(trend_rate):+.1f}°C/ч"

    conditions_plain = _clean_fragment(conditions_line)
    if temperature_phase in {"past_peak", "closing_day"}:
        if spread is not None and spread >= 12:
            spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, но день уже идёт к закрытию"
        elif spread is not None and spread <= 4:
            spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, и новый рост уже тем более маловероятен"
        elif spread is not None:
            spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный, день уже близок к закрытию"
        else:
            spread_line = "Спред сейчас не виден, но день уже близок к закрытию"
    elif temperature_phase == "near_peak":
        if spread is not None and spread >= 12:
            spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, но окно добора уже короткое"
        elif spread is not None and spread <= 4:
            spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, и запас на рост быстро тает"
        elif spread is not None:
            spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный, главный вопрос решится в ближайший час"
        else:
            spread_line = "Спред сейчас не виден, поэтому добор к пику читается хуже"
    elif spread is not None and spread >= 12:
        spread_line = f"Spread {float(spread):.1f}°C — воздух сухой, добор ещё возможен"
    elif spread is not None and spread <= 4:
        spread_line = f"Spread {float(spread):.1f}°C — воздух влажный, прогрев идёт тяжелее"
    elif spread is not None:
        spread_line = f"Spread {float(spread):.1f}°C — воздух нейтральный по прогреву"
    else:
        spread_line = "Спред сейчас не виден, поэтому потенциал прогрева читается хуже"
    lines = [current_line + ".", spread_line + "."]
    if conditions_plain:
        lines.append(conditions_plain + ".")
    return lines


def _build_weather_outlook_clause(
    *,
    precip_prob: Optional[float],
    ts_label: Optional[str],
    cape_risk: Optional[str],
    cloud_cover: Optional[float],
    late_day_mode: bool,
) -> str:
    if late_day_mode:
        return "День уже идёт к закрытию, и сильный новый прогрев маловероятен"
    if ts_label:
        return "Окно грозы есть, поэтому Tmax держится только пока конвекция не зашла в город"
    if cape_risk and "ВЫСОКИЙ" in str(cape_risk):
        return "Есть окно конвекции, и это главный риск для Tmax"
    if precip_prob is not None and float(precip_prob) >= 60:
        return "Дождь уже выглядит рабочим сценарием, поэтому Tmax может быстро срезаться"
    if precip_prob is not None and float(precip_prob) >= 30:
        return "Окно дождя есть, но это пока не базовый слом сценария"
    if cloud_cover is not None and float(cloud_cover) >= 75:
        return "Плотная облачность уже ограничивает прогрев"
    if cloud_cover is not None and float(cloud_cover) <= 35:
        return "Ближайшие часы выглядят сухими и без жёсткой облачной шапки"
    return "Явного погодного слома пока нет, но сценарий держится только на следующем блоке наблюдений"


def _build_tmax_lines(
    *,
    temperature_phase: str,
    forecast_value: float,
    display_tmax: float,
    risk_value: Optional[float],
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    day_max_observed: Optional[float],
    model_agreement_line: Optional[str],
    taf_tx: Optional[float],
    context: CityReplyContextContract,
    market_alignment_line: Optional[str],
) -> list[str]:
    if temperature_phase in {"past_peak", "closing_day"}:
        if day_max_observed is not None and abs(float(day_max_observed) - float(display_tmax)) <= 0.3:
            base_line = f"База: день, скорее всего, закроется текущим максимумом <b>{day_max_observed:.1f}°C</b>."
        else:
            base_line = f"База: закрытие дня около <b>{display_tmax:.1f}°C</b>."
    elif temperature_phase == "near_peak":
        base_line = f"База: <b>{display_tmax:.1f}°C</b> | пик уже рядом"
        if day_max_observed is not None:
            gain_left = max(0.0, float(display_tmax) - float(day_max_observed))
            if gain_left <= 0.3:
                base_line += " | максимум почти выбран"
            else:
                base_line += f" | запас на рост около <b>{gain_left:.1f}°C</b>"
        base_line += "."
    else:
        base_line = f"База: <b>{display_tmax:.1f}°C</b>"
        if risk_value is not None and risk_value > float(forecast_value) + 0.4:
            base_line += f" | риск-сценарий: <b>{risk_value:.1f}°C</b>"
        if peak_time_label and hours_to_peak is not None and float(hours_to_peak) < 999:
            base_line += f" | пик около <b>{peak_time_label}</b>"
        base_line += "."

    lines = [base_line]

    model_line = _build_models_taf_line(
        model_agreement_line=model_agreement_line,
        forecast_value=forecast_value,
        taf_tx=taf_tx,
    )
    if model_line:
        lines.append(model_line)

    if context.ltac_context.is_ltac:
        history_hint = next(
            (
                _clean_fragment(line)
                for line in (
                    context.history_context.yesterday_explanations
                    or context.growth_context.fallback_context_lines
                )
                if line
            ),
            None,
        )
        if history_hint:
            lines.append(f"Для Анкары важен исторический контекст: {history_hint.lower()}.")

    market_hint = _clean_fragment(market_alignment_line)
    if market_hint and (
        "рынок выше нас" in market_hint.lower()
        or "мы выше на" in market_hint.lower()
        or "совпадаем" in market_hint.lower()
    ):
        lines.append(f"Рынок: {market_hint}.")

    return lines[:3]


def _build_near_term_timing_line(
    *,
    temperature_phase: str,
    phase: str,
    hours_to_peak: Optional[float],
    peak_time_label: Optional[str],
) -> str:
    if temperature_phase in {"past_peak", "closing_day"}:
        return "В ближайшие 1–2 часа день, скорее всего, просто пойдёт к закрытию без нового серьёзного добора."
    if phase in {"late_night", "night"}:
        return "До рассвета сильного роста обычно не бывает: главный вопрос начнётся после первых дневных наблюдений."
    if phase == "dawn":
        return "Ближайший час нужен, чтобы понять, запускается ли нормальный утренний прогрев после рассвета."
    if temperature_phase == "near_peak":
        return "Следующий час решит, добираем ли ещё вверх или максимум уже почти выбран."
    if hours_to_peak is None or float(hours_to_peak) >= 999:
        return "Точное окно пика пока не читается, поэтому главный триггер — следующий METAR."
    if float(hours_to_peak) <= 1.0:
        return "Пик уже близко: в ближайший час станет ясно, добираем ли ещё вверх или максимум почти выбран."
    if float(hours_to_peak) <= 3.0:
        return f"Главное окно добора — ближайшие 2–3 часа, пик ориентиром около {peak_time_label or 'локального пика'}."
    return "До пика ещё есть время, поэтому день пока читается как развивающийся сценарий, а не как финальная оценка."


def _build_peak_line(
    *,
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    late_day_mode: bool,
    peak_locked: bool,
    day_max_observed: Optional[float],
) -> str:
    if late_day_mode or peak_locked:
        if day_max_observed is not None:
            return (
                f"Пик, скорее всего, уже был; текущий максимум {float(day_max_observed):.1f}°C "
                "пока выглядит финальным ориентиром дня."
            )
        return "Пик, скорее всего, уже был; без нового максимума день просто пойдёт к закрытию."
    if hours_to_peak is None or float(hours_to_peak) >= 999:
        return "Пик Tmax пока не читается по времени, нужно следующее обновление аэропорта."
    if float(hours_to_peak) <= 1.0:
        if peak_time_label:
            return f"Пик Tmax в ближайший час, ориентир около {peak_time_label} местного."
        return "Пик Tmax в ближайший час."
    if peak_time_label:
        return f"Пик Tmax ориентиром около {peak_time_label} местного, до него ~{float(hours_to_peak):.1f}ч."
    return f"До пика ещё около {float(hours_to_peak):.1f}ч."


def _build_precip_timing_line(
    *,
    precip_prob: Optional[float],
    precip_label: Optional[str],
    ts_label: Optional[str],
    cape_risk: Optional[str],
    cloud_cover: Optional[float],
    taf_timeline_lines: Optional[Iterable[str]],
) -> str:
    taf_line = next(
        (
            _clean_fragment(line)
            for line in (taf_timeline_lines or [])
            if line and "опасных изменений" not in str(line).lower()
        ),
        None,
    )
    if ts_label:
        return f"Есть окно грозы: {_clean_fragment(ts_label) or 'TAF держит конвективный риск'}."
    if cape_risk and "ВЫСОКИЙ" in str(cape_risk):
        return "Окно грозы есть: конвекция уже не нулевая и может быстро срезать Tmax."
    if precip_prob is not None and float(precip_prob) >= 60:
        if precip_label:
            return f"Дождь выглядит реальным сценарием: {_clean_fragment(precip_label)}."
        return f"Дождь выглядит реальным сценарием: вероятность осадков около {int(float(precip_prob))}%."
    if precip_prob is not None and float(precip_prob) >= 30:
        if precip_label:
            return f"Окно осадков есть: {_clean_fragment(precip_label)}."
        return f"Окно осадков есть: вероятность около {int(float(precip_prob))}%."
    if taf_line:
        return f"TAF/nowcast: {taf_line}."
    if cloud_cover is not None and float(cloud_cover) <= 35:
        return "Ближайшие часы выглядят сухими: явного окна дождя пока нет."
    return "TAF/nowcast пока не показывают жёсткий погодный слом в ближайшие часы."


def _build_why_line(
    *,
    temperature_phase: str,
    spread: Optional[float],
    factors: Optional[Dict[str, Any]],
    cloud_cover: Optional[float],
    model_agreement_line: Optional[str],
    primary_driver: Optional[str] = None,
    secondary_driver: Optional[str] = None,
    main_limiter: Optional[str] = None,
) -> str:
    factors = factors or {}
    if primary_driver and main_limiter:
        return f"{str(primary_driver).capitalize()}, но {str(main_limiter)}."
    if main_limiter:
        return f"Главный ограничитель — {str(main_limiter)}."
    if primary_driver and secondary_driver:
        return f"{str(primary_driver).capitalize()}; дополнительно помогает {str(secondary_driver)}."
    if primary_driver:
        return f"Главный драйвер — {str(primary_driver)}."
    drivers = []
    drags = []

    if temperature_phase in {"past_peak", "closing_day"}:
        if float(factors.get("rain_penalty") or 0.0) <= -0.5:
            return "После пика главный риск — только если осадки резко перепишут уже выбранный максимум."
        return "Пик уже выбран или почти выбран: без нового факта день обычно не переписывает максимум."

    if temperature_phase == "near_peak":
        if float(factors.get("cloud_penalty") or 0.0) <= -0.8 or (cloud_cover is not None and float(cloud_cover) >= 70):
            return "Окно на добор короткое: облака могут быстро закрыть оставшийся рост."
        if spread is not None and spread <= 4:
            return "Окно на добор короткое: влажный воздух быстро сжимает запас на рост."
        return "Окно на добор короткое: следующий час решит, перепишем ли максимум."

    if spread is not None and spread >= 12:
        drivers.append("сухой воздух даёт месту для прогрева")
    elif spread is not None and spread <= 4:
        drags.append("влажный воздух тормозит прогрев")

    if float(factors.get("wind_bonus") or 0.0) >= 0.5:
        drivers.append("ветер сейчас помогает добору")
    if float(factors.get("cloud_penalty") or 0.0) <= -0.8 or (cloud_cover is not None and float(cloud_cover) >= 70):
        drags.append("облака режут солнце")
    if float(factors.get("rain_penalty") or 0.0) <= -0.5:
        drags.append("осадки уже давят на Tmax")
    if float(factors.get("ts_penalty") or 0.0) <= -1.0:
        drags.append("гроза может быстро обрушить максимум")
    if float(factors.get("sea_breeze_penalty") or 0.0) <= -0.8:
        drags.append("смена ветра может охладить станцию")

    if not drivers and not drags and model_agreement_line:
        return _clean_fragment(model_agreement_line) + "."
    if drivers and drags:
        return f"{drivers[0].capitalize()}, но {drags[0]}."
    if drags:
        return f"Главный ограничитель — {drags[0]}."
    if drivers:
        return f"Главный драйвер — {drivers[0]}."
    return "Пока нет одного доминирующего погодного драйвера: Tmax держится на сумме солнца, облаков и следующего METAR."


def _build_human_conclusion_line(
    *,
    phase: str,
    temperature_phase: str,
    forecast_value: float,
    display_tmax: float,
    risk_value: Optional[float],
    day_max_observed: Optional[float],
    peak_time_label: Optional[str],
    hours_to_peak: Optional[float],
    precip_prob: Optional[float],
    ts_label: Optional[str],
) -> str:
    if temperature_phase in {"past_peak", "closing_day"}:
        if day_max_observed is not None and abs(float(day_max_observed) - float(forecast_value)) <= 0.3:
            return f"День уже закрывается: текущий максимум {day_max_observed:.1f}°C пока выглядит финальным."
        return f"День уже закрывается: база около {display_tmax:.1f}°C, сильный добор сверху уже маловероятен."

    if temperature_phase == "near_peak":
        return (
            f"Пик уже рядом: база {display_tmax:.1f}°C, и следующий METAR быстро покажет, "
            "есть ли ещё небольшой добор."
        )

    if phase in {"late_night", "night"}:
        return f"Это пока ночной ориентир: до рассвета сценарий {forecast_value:.1f}°C ещё может сдвинуться."

    if phase == "dawn":
        return (
            f"Это пока ранний ориентир: после рассвета быстро увидим, запускается ли нормальный прогрев; "
            f"пока база дня {forecast_value:.1f}°C."
        )

    if ts_label:
        return f"База {forecast_value:.1f}°C держится, пока в город не заходит гроза."

    if precip_prob is not None and float(precip_prob) >= 60:
        return f"База {forecast_value:.1f}°C держится, пока дождь не приходит раньше пика."

    if peak_time_label and hours_to_peak is not None and float(hours_to_peak) <= 1.0:
        return f"Пик уже близко: если следующий METAR не ускорится, день останется около {forecast_value:.1f}°C."

    if risk_value is not None and risk_value > float(forecast_value) + 0.4:
        return (
            f"База {forecast_value:.1f}°C, верхний риск до {risk_value:.1f}°C, "
            "если облака и влага не срежут прогрев."
        )

    return (
        f"Пока день идёт к {forecast_value:.1f}°C; решающими остаются облака, влажность "
        "и следующее обновление аэропорта."
    )
