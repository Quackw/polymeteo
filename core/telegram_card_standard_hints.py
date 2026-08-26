from __future__ import annotations

from typing import Any, Dict, List

from forecast.project_historical_hint import build_historical_hint_summary
from forecast.project_model_signal import build_model_signal_summary
from forecast.project_range_hint import build_range_hint
from core.telegram_card_primitives import _sentence_start, _to_float
from gates.project_support_layer_rollout import (
    card_model_signal_enabled,
    card_range_hint_enabled,
    historical_hint_card_enabled,
)


def _reasoning_driver_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    growth_state = str(scenario.get("growth_state") or "")
    day_regime = str(scenario.get("day_regime") or "")
    main_support_key = str(scenario.get("main_support_key") or "")
    main_limit_key = str(scenario.get("main_limit_key") or "")

    if truth_mode == "source_mismatch":
        return "Текущая температура и рыночный ориентир по максимуму сейчас расходятся."
    if growth_state == "uncertain":
        return "Живая температура и уже записанный максимум пока не дают одной чистой линии."
    if scenario.get("post_peak_flag"):
        return "Основной прогрев, похоже, уже позади."
    if scenario.get("near_cap_flag"):
        return "Фон дня ещё не развалился, но основной запас вверх уже короткий."
    if growth_state == "working" and scenario.get("confidence_band") == "low":
        return "Фон дня ещё рабочий, но сигнал вверх уже не выглядит чистым."

    support_map = {
        "sun_open": "Солнце и открытое небо пока держат день рабочим.",
        "sun_help": "Солнце всё ещё поддерживает дневной ход.",
        "dry_air": "Сухой воздух не мешает прогреву, и фон пока остаётся рабочим.",
        "trend_live": "Локальный ход вверх ещё держится.",
        "wind_ok": "Сильного погодного тормоза по ветру пока не видно.",
    }
    limit_map = {
        "precip": "Осадки уже режут дневной ход.",
        "visibility": "Дымка и плохая видимость делают день тяжелее.",
        "low_cloud": "Низкая облачность сейчас держит день прохладнее.",
        "cloud_block": "Плотные облака уже режут рабочий прогрев.",
        "weak_sun": "Солнце сейчас работает слишком слабо.",
        "wind": "Ветер уже съедает часть прогрева.",
        "humidity": "Влажный воздух держит прогрев тяжелее.",
        "weak_trend": "Темп прогрева сам по себе пока слабый.",
    }

    if growth_state == "working":
        return support_map.get(main_support_key, "Фон дня пока остаётся рабочим.")
    if growth_state == "suppressed":
        return limit_map.get(main_limit_key, "День сейчас идёт тяжело для нового прогрева.")
    if growth_state == "mixed":
        return "Часть факторов ещё помогает дню, но главный тормоз уже заметен."
    if growth_state == "possible":
        return "Фон дня не развалился, но сигнал вверх пока не выглядит чистым."
    if day_regime in {"cloud_suppressed", "wet_suppressed", "wind_limited"}:
        return limit_map.get(main_limit_key, "День сейчас идёт тяжело для нового прогрева.")
    return "Явного драйвера для нового хода вверх сейчас не видно."


def _reasoning_path_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    current_gap = _to_float(scenario.get("current_gap_to_ceiling_c"))

    if truth_mode == "source_mismatch":
        return "Пока источники не сойдутся, этот максимум лучше не считать финальным."
    if scenario.get("growth_state") == "uncertain":
        return "До нового апдейта максимум лучше читать как рабочую отметку, а не как финал."
    if scenario.get("post_peak_flag"):
        return "Даже новый тёплый апдейт отсюда скорее даст только короткий хвост."
    if truth_mode == "pending_confirmation":
        return "Рынок уже видит этот уровень, но день ещё не закрыт."
    if truth_mode == "proxy_only":
        return "Максимум пока остаётся наблюдением, без подтверждения по рыночному источнику."
    if scenario.get("near_cap_flag"):
        return "Даже при следующем апдейте сильное ускорение отсюда выглядит маловероятным."
    if scenario.get("growth_state") == "working":
        if scenario.get("confidence_band") == "low":
            return "Запас вверх ещё может оставаться, но сильный добор отсюда не выглядит чистым."
        if current_gap is not None and current_gap >= 1.0:
            return "До дневного ориентира ещё есть запас, и текущий ход пока не сломан."
        return "Запас вверх ещё есть, но он уже не выглядит большим."
    if scenario.get("growth_state") == "suppressed":
        return "Даже при небольшом запасе по ориентиру день пока не показывает чистого импульса вверх."
    if scenario.get("growth_state") in {"mixed", "possible"}:
        return "Небольшой запас вверх остаётся, но он зависит от следующего чистого апдейта."
    return "Небольшой запас по ориентиру сам по себе ещё не делает сценарий сильным."


def _reasoning_caution_sentence(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    truth_mode = str(scenario.get("market_truth_mode") or "")
    diagnostics = scenario.get("support_diagnostics") or {}
    model_summary = diagnostics.get("model_summary") or {}
    model_divergence = str(model_summary.get("model_divergence") or "")
    range_relation = str(diagnostics.get("range_relation") or "")

    if truth_mode in {"source_mismatch", "pending_confirmation", "proxy_only"}:
        return ""
    if scenario.get("confidence_band") == "low":
        if model_divergence == "notable":
            return "Модели тоже заметно расходятся, поэтому вывод лучше держать осторожным."
        if range_relation in {"caution", "mild_caution"}:
            return "Поддерживающие сигналы здесь не дают чистого усиления, поэтому вывод лучше держать осторожным."
        return "По данным это всё ещё хрупкий сценарий, поэтому вывод лучше держать осторожным."
    if model_divergence == "notable":
        return "Модели здесь тоже расходятся, так что запас лучше читать осторожно."
    if range_relation == "caution":
        return "Поддерживающие сигналы пока не усиливают этот сценарий."
    return ""


def build_reasoning_line(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    sentences = [
        _reasoning_driver_sentence(snapshot, scenario),
        _reasoning_path_sentence(snapshot, scenario),
    ]
    caution = _reasoning_caution_sentence(snapshot, scenario)
    if caution:
        sentences.append(caution)

    cleaned: List[str] = []
    seen = set()
    for sentence in sentences:
        text = _sentence_start(str(sentence or "").strip().rstrip("."))
        if not text:
            continue
        normalized = text.casefold()
        if normalized in seen:
            continue
        seen.add(normalized)
        cleaned.append(text + ".")

    if not cleaned:
        return "Сценарий дня пока читается неполно."
    return " ".join(cleaned[:3])


def build_model_signal_line(snapshot: Dict[str, Any]) -> str:
    summary = build_model_signal_summary(
        snapshot.get("model_maxes"),
        model_avg=snapshot.get("model_max_avg"),
        model_range=snapshot.get("model_max_range"),
    )
    return str(summary.get("summary_line") or "Модели: данных недостаточно.")


def build_range_hint_line(snapshot: Dict[str, Any]) -> str:
    hint = build_range_hint(
        proxy_max_c=snapshot.get("day_max_c"),
        forecast_max_c=snapshot.get("forecast_max_c"),
        market_reference_max_c=snapshot.get("market_reference_max_c"),
        next_level_c=snapshot.get("next_level_target_c"),
        truth_status=snapshot.get("temperature_truth_contract_status") or snapshot.get("temperature_truth_status"),
        alert_status=snapshot.get("temperature_alert_status"),
        decision_ladder=snapshot.get("temperature_decision_ladder"),
        confidence=snapshot.get("confidence"),
        temperature_phase=snapshot.get("temperature_phase"),
    )
    return str(hint.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный.")


def build_historical_hint(snapshot: Dict[str, Any], scenario: Dict[str, Any]) -> str:
    summary = build_historical_hint_summary(
        snapshot,
        scenario=scenario,
        conclusion=scenario.get("conclusion"),
        confidence_band=scenario.get("confidence_band"),
        truth_status=scenario.get("market_truth_mode"),
    )
    return str(summary.get("summary_line") or "🟦 данных недостаточно.")


def _hint_core_text(text: str) -> str:
    cleaned = str(text or "").strip().lower()
    for prefix in ("📊 ", "⚠️ ", "✅ ", "🟦 "):
        if cleaned.startswith(prefix.lower()):
            cleaned = cleaned[len(prefix):]
            break
    return cleaned.rstrip(".").strip()


def historical_hint_visible(snapshot: Dict[str, Any], historical_hint: str) -> bool:
    if not historical_hint_card_enabled(str(snapshot.get("icao") or "")):
        return False
    core = _hint_core_text(historical_hint)
    if not core or core == "данных недостаточно":
        return False
    return True


def range_hint_visible(scenario: Dict[str, Any], range_hint: str) -> bool:
    if not card_range_hint_enabled():
        return False
    diagnostics = scenario.get("support_diagnostics") or {}
    relation = str(diagnostics.get("range_relation") or "")
    core = _hint_core_text(range_hint.replace("Диапазон: ", "", 1))
    if not core or "данных пока мало" in core or "сценарий нейтральный" in core:
        return False
    return relation == "aligned"


def model_signal_visible(model_signal: str) -> bool:
    if not card_model_signal_enabled():
        return False
    core = _hint_core_text(model_signal.replace("Модели: ", "", 1))
    if not core or "данных недостаточно" in core:
        return False
    return True


def airport_sensor_line(sensor: Dict[str, str]) -> str:
    status = str(sensor.get("status") or "")
    if status == "strong":
        return "репрезентативен"
    if status == "hot_bias":
        return "⚠️ риск завышения — аэропорт сейчас выглядит чуть теплее, чем стоило бы брать как строгий truth"
    if status == "cool_bias":
        return "⚠️ риск занижения — аэропорт может быть прохладнее города, нужна внешняя опора"
    if status == "caution":
        return "⚠️ нужна осторожность — локальные опоры спорят или данные уже стареют"
    return "только с подтверждением"
