from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from core.telegram_card_primitives import _as_text, _to_float


def _first_present(snapshot: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = snapshot.get(key)
        if value is not None and value != "":
            return value
    return None


def _fmt_card_temp(value: Any) -> str:
    number = _to_float(value)
    return f"{number:.1f}°C" if number is not None else "нет данных"


def _bold_temperature_text(text: str) -> str:
    if text in {"", "—", "нет данных"}:
        return text
    return f"<b>{_as_text(text)}</b>"


def _fmt_card_temp_bold(value: Any) -> str:
    return _bold_temperature_text(_fmt_card_temp(value))


def _fmt_card_prob(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "нет данных"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def _fmt_bucket_label(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "—"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}°C"
    return f"{number:.1f}°C"


def _fmt_bucket_label_bold(value: Any) -> str:
    return _bold_temperature_text(_fmt_bucket_label(value))


def _target_bucket_from_snapshot(snapshot: Dict[str, Any]) -> Optional[float]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        probabilities = {}
    return _to_float(
        _first_present(
            probabilities,
            "strike_c",
        )
        or _first_present(
            context,
            "target_strike_c",
            "canonical_bucket",
        )
        or _first_present(
            snapshot,
            "target_strike",
            "market_strike",
            "market_reference_bucket",
            "temperature_truth_bucket",
        )
    )


def _bucket_temperature_context(snapshot: Dict[str, Any], *, include_boundary: bool) -> str:
    target = _target_bucket_from_snapshot(snapshot)
    if target is None:
        return ""
    upper = target + 1.0
    parts = [f"T {_fmt_bucket_label_bold(target)} → сосед {_fmt_bucket_label_bold(upper)}"]
    if include_boundary:
        parts.append(f"граница {_fmt_bucket_label_bold(target + 0.5)}")
    return " (" + ", ".join(parts) + ")"


def _bucket_probability_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        return None
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    if probabilities.get("p_bucket_current") is None:
        return None

    strike = _to_float(probabilities.get("strike_c") or context.get("target_strike_c"))
    if strike is None:
        return None
    lower = _fmt_bucket_label_bold(strike - 1.0)
    current = _fmt_bucket_label_bold(strike)
    upper = _fmt_bucket_label_bold(strike + 1.0)
    sample_size = _to_float(probabilities.get("calibration_sample_size"))
    sample_text = f", n={int(round(sample_size))}" if sample_size is not None else ""
    tail_note = ""
    if probabilities.get("evt_tail_diagnostic_flag"):
        tail_note = ", tail-check"
    return (
        f"• Бакеты L/C/U: {lower} {_fmt_card_prob(probabilities.get('p_bucket_lower'))} / "
        f"{current} {_fmt_card_prob(probabilities.get('p_bucket_current'))} / "
        f"{upper} {_fmt_card_prob(probabilities.get('p_bucket_upper'))} "
        f"(shadow{sample_text}{tail_note})"
    )


def _exact_bucket_probability(snapshot: Dict[str, Any], target_strike: Any) -> Optional[float]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        return None
    operator = str(context.get("market_contract_operator") or "exact").strip().lower()
    if operator not in {"", "exact"}:
        return None
    probabilities = context.get("probabilities") or {}
    if not isinstance(probabilities, dict):
        return None
    current_prob = _to_float(probabilities.get("p_bucket_current"))
    context_strike = _to_float(probabilities.get("strike_c") or context.get("target_strike_c"))
    strike = _to_float(target_strike)
    if current_prob is None or context_strike is None or strike is None:
        return None
    if abs(context_strike - strike) > 0.05:
        return None
    return current_prob


def _display_probability_and_edge(
    snapshot: Dict[str, Any],
    target_strike: Any,
    *,
    quant_has_base: bool,
) -> Tuple[str, str, str]:
    exact_prob = _exact_bucket_probability(snapshot, target_strike)
    market_prob = _to_float(snapshot.get("market_implied_prob"))
    if market_prob is not None and abs(market_prob) <= 1.0:
        market_pct = market_prob * 100.0
    else:
        market_pct = market_prob
    if exact_prob is not None:
        exact_pct = exact_prob * 100.0 if abs(exact_prob) <= 1.0 else exact_prob
        edge_pct = exact_pct - market_pct if market_pct is not None else None
        label = f"{_fmt_card_prob(exact_prob)} (exact bucket)"
        edge = _fmt_card_edge(edge_pct if edge_pct is not None else snapshot.get("edge_pct"))
        return label, edge, "exact"
    if quant_has_base:
        return _fmt_card_prob(snapshot.get("bot_true_prob")), _fmt_card_edge(snapshot.get("edge_pct")), "threshold"
    return "история молчит", _fmt_card_edge(snapshot.get("edge_pct")), "missing"


def _upside_bucket_warning_line(snapshot: Dict[str, Any], target_strike: Any) -> Optional[str]:
    target = _to_float(target_strike)
    if target is None:
        return None
    scenario_values = [
        _to_float(snapshot.get("anchor_tmax_c") or snapshot.get("gamma_anchor_tmax")),
        _to_float(snapshot.get("parallel_consensus_max_c")),
        _to_float(snapshot.get("monte_carlo_p50_tmax_c")),
        _to_float(snapshot.get("forecast_max_c")),
    ]
    warmest = max([value for value in scenario_values if value is not None], default=None)
    if warmest is None or warmest - target < 1.0:
        return None
    return (
        f"• Верхний риск: сценарии смотрят до ~{_fmt_card_temp_bold(warmest)}; "
        f"{_fmt_bucket_label_bold(target)} не читать как уверенный финал"
    )


def _boundary_risk_display_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    status = str(
        _first_present(
            context,
            "boundary_risk_status",
        )
        or snapshot.get("boundary_risk_status")
        or ""
    ).strip().lower()
    if not status:
        return None
    label_map = {
        "high": "высокий",
        "medium": "средний",
        "low": "низкий",
    }
    label = label_map.get(status, _humanize_token(status))
    margin = _to_float(_first_present(context, "boundary_margin_c") or snapshot.get("boundary_margin_c"))
    gap = _to_float(_first_present(context, "gap_to_next_bucket_c") or snapshot.get("boundary_gap_to_next_bucket_c"))
    details: List[str] = []
    if margin is not None:
        details.append(f"от контракта до границы {margin:.1f}°C")
    if gap is not None:
        details.append(f"до следующего бакета {gap:.1f}°C")
    suffix = f" ({', '.join(details)})" if details else ""
    return f"• Риск границы: {label}{suffix}"


def _truth_status_display_line(snapshot: Dict[str, Any]) -> Optional[str]:
    context = snapshot.get("bucket_probability_context") or {}
    if not isinstance(context, dict):
        context = {}
    truth_status = str(
        context.get("truth_status")
        or snapshot.get("temperature_truth_contract_status")
        or snapshot.get("temperature_truth_status")
        or ""
    ).strip()
    canonical = str(context.get("canonical_status") or snapshot.get("temperature_truth_status") or "").strip()
    max_value = _first_present(context, "canonical_max_c") or snapshot.get("temperature_truth_max_c")
    if not truth_status and not canonical:
        return None
    lowered = truth_status.lower()
    if lowered == "market_confirmed" or canonical == "settlement_finalized":
        label = "confirmed"
        meaning = "можно читать как подтверждённый максимум"
    elif lowered == "source_mismatch":
        label = "conflict"
        meaning = "источники спорят, финальный бакет не фиксируем"
    elif (
        lowered in {"pending_confirmation", "proxy_only", "display_only", "candidate"}
        or "proxy" in canonical.lower()
        or "open" in canonical.lower()
    ):
        label = "provisional"
        meaning = "это ещё кандидат, ждём подтверждение WU/рынка"
    else:
        label = _humanize_token(truth_status or canonical)
        meaning = "статус максимума уточняется"
    value = _fmt_card_temp_bold(max_value)
    return f"• Статус max: {label} | {value} — {meaning}"


def _fmt_card_edge(value: Any) -> str:
    number = _to_float(value)
    if number is None:
        return "рынок не дал цену"
    if abs(number) <= 1.0:
        number *= 100.0
    sign = "+" if number > 0 else ""
    return f"{sign}{number:.0f}%"


def _fmt_card_units(value: Any, grade: str) -> str:
    number = _to_float(value)
    if number is None:
        number = {"A": 3.0, "B": 1.5, "C": 0.5, "D": 0.0}.get(str(grade or "").upper(), 0.0)
    return f"{number:.1f}"


def _fmt_card_usd(value: Any, units: str) -> str:
    number = _to_float(value)
    if number is None:
        unit_number = _to_float(units) or 0.0
        number = unit_number * 1.0
    return f"{number:.2f}"


def _meaningful_gate_status(value: Any, *, gate_name: str = "") -> str:
    text = str(value or "").strip()
    upper = text.upper()
    if "SOURCE DISAGREEMENT" in upper:
        return "🔴 источники спорят"
    if "MISSING" in upper or "NULL" in upper:
        return "🔴 нет надёжных данных"
    if "BLOCK" in upper or "CLOSED" in upper:
        return "🔴 закрыто"
    if "PRE-MARKET" in upper or "WATCH" in upper:
        return "🟡 наблюдаем, вход ещё рано"
    if "SNIPER" in upper:
        return "🟢 открыто: окно входа"
    if "OPEN" in upper:
        return "🟢 открыто"
    if "PASS" in upper:
        return "🟢 проверка пройдена"
    if text:
        return _humanize_token(text)
    return "ожидание данных"


def _meaningful_trading_status(value: Any, *, blocked: bool = False) -> str:
    if blocked:
        return "🔴 вход запрещён: источники ненадёжны"
    text = str(value or "").strip()
    key = text.lower().replace(" ", "_")
    mapping = {
        "morning_build": "утро: собираем ход дня, вход только после подтверждения",
        "pre_market": "рано для сделки: ждём рабочее окно",
        "watch": "наблюдение: рынок ещё не подтверждён",
        "tracking": "наблюдение: день развивается",
        "peak_search": "поиск дневного максимума",
        "open": "🟢 можно рассматривать вход",
        "stable": "🟢 стабильный сценарий",
        "unstable": "🟠 нестабильно: нужен меньший размер или ожидание",
        "stalling": "🟡 рост замедляется",
        "peak_locked": "🔒 пик почти зафиксирован",
        "blocked": "🔴 вход запрещён",
    }
    return mapping.get(key, _humanize_token(text or "ожидание данных"))


def _meaningful_bias(value: Any) -> str:
    text = str(value or "").strip()
    key = text.lower().replace(" ", "_")
    mapping = {
        "target_heating": "за продолжение прогрева",
        "heating": "температура ещё может расти",
        "cooling": "прогрев сломан, выше идти трудно",
        "flat": "флэт: рынок лучше не догонять",
        "wait": "ждать подтверждения",
        "no_trade": "сделку пропускаем",
        "ожидание_данных": "ждём подтверждения",
    }
    return mapping.get(key, _humanize_token(text or "ждём подтверждения"))


def _meaningful_rr_status(value: Any, *, blocked: bool = False) -> str:
    if blocked:
        return "вход запрещён до восстановления источников"
    text = str(value or "").strip()
    key = text.lower()
    if not text or "ожидание" in key:
        return "ждём цену рынка"
    if "poor" in key or "плох" in key:
        return "цена плохая: риск/прибыль не нравится"
    if "dead" in key:
        return "цена выглядит как мёртвый рынок"
    if "ok" in key or "pass" in key or "допуст" in key:
        return "цена допустима"
    return _humanize_token(text)


def _meaningful_grade(grade: str) -> str:
    letter = str(grade or "D").strip().upper()[:1] or "D"
    mapping = {
        "A": "A: сильный сигнал, полный dry-run размер",
        "B": "B: рабочий сигнал, стандартный размер",
        "C": "C: слабый сигнал, только малый размер",
        "D": "D: не входить",
    }
    return mapping.get(letter, f"{letter}: осторожно")


def _humanize_token(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "ожидание данных"
    replacements = {
        "soft_confirmed": "мягко подтверждено",
        "confirmed": "подтверждено",
        "waiting_market": "ждём рынок",
        "no_market": "рынок не найден",
        "source_degraded": "источники ослаблены",
        "BLOCKED": "заблокировано",
        "OPEN": "открыто",
        "PASS": "проверка пройдена",
        "WAIT": "ждать",
    }
    if text in replacements:
        return replacements[text]
    lowered = text.lower()
    if lowered in replacements:
        return replacements[lowered]
    text = text.replace("_", " ").replace("-", " ")
    text = text.replace("SNIPER WINDOW", "окно входа")
    text = text.replace("PRE MARKET", "раннее наблюдение")
    return text


def _scenario_center_line(snapshot: Dict[str, Any]) -> Optional[str]:
    base = _to_float(_first_present(snapshot, "projected_tmax", "forecast_max_c", "predicted_max"))
    consensus = _to_float(snapshot.get("parallel_consensus_max_c"))
    mc_p50 = _to_float(_first_present(snapshot, "monte_carlo_p50_tmax_c", "mc_p50_tmax_c"))
    candidates = [value for value in (consensus, mc_p50) if value is not None]
    if base is None or not candidates:
        return None
    center = max(candidates)
    if center - base < 0.5:
        return None
    delta = center - base
    sources = []
    if consensus is not None and consensus - base >= 0.5:
        sources.append(f"consensus {_fmt_card_temp_bold(consensus)}")
    if mc_p50 is not None and mc_p50 - base >= 0.5:
        sources.append(f"MC P50 {_fmt_card_temp_bold(mc_p50)}")
    source_text = ", ".join(sources) if sources else "сценарные слои выше базы"
    delta_text = f"+{delta:.1f}°C к базе"
    return f"• Сценарный центр: ~{_fmt_card_temp_bold(center)} ({delta_text}; {source_text})"


def _regime_memory_line(snapshot: Dict[str, Any]) -> Optional[str]:
    state = str(_first_present(snapshot, "day_state", "day_state_state") or "").strip().upper()
    phase = str(snapshot.get("temperature_phase") or "").strip().lower()
    boundary_status = str(snapshot.get("boundary_risk_status") or "").strip().lower()
    boundary_margin = _to_float(snapshot.get("boundary_margin_c"))
    remaining_gain = _to_float(_first_present(snapshot, "day_state_remaining_gain_c", "base_upside_c", "growth_potential_c"))
    summary = str(
        _first_present(
            snapshot,
            "day_state_summary",
            "weather_regime_summary",
            "trajectory_line",
        )
        or ""
    ).strip()

    if boundary_status == "high" or (
        boundary_status == "medium"
        and boundary_margin is not None
        and boundary_margin <= 0.25
    ):
        label = "boundary trap"
        meaning = "рядом граница бакета, соседний исход легко оживает одним апдейтом"
    elif state == "PEAK_LOCKED" or phase in {"past_peak", "closing_day"}:
        label = "past peak"
        meaning = "основной пик уже выбран, верхний сосед теперь только хвост риска"
    elif state in {"ACCELERATING", "BUILDING"} or (
        remaining_gain is not None
        and remaining_gain >= 0.8
        and phase not in {"past_peak", "closing_day", "near_peak"}
    ):
        label = "растущий день"
        meaning = "прогрев ещё жив, следующий METAR/WU важнее старого ориентира"
    elif state in {"STALLING", "UNSTABLE"} or phase == "near_peak" or (
        remaining_gain is not None
        and remaining_gain <= 0.4
    ):
        label = "capped"
        meaning = "запас вверх маленький или день тормозится, верхний бакет читаем осторожно"
    elif not state and not phase and not summary:
        return None
    else:
        label = "смешанный день"
        meaning = "нет чистого ускорения или закрытия, ждём подтверждающий апдейт"

    temp_context = _bucket_temperature_context(snapshot, include_boundary=(label == "boundary trap"))
    return f"• Режим-память: <b>{_as_text(label)}</b>{temp_context} — {_as_text(meaning)}"


def _exact_bucket_reliability_line(snapshot: Dict[str, Any]) -> Optional[str]:
    info = snapshot.get("exact_bucket_reliability") or {}
    if not isinstance(info, dict):
        return None
    sample_size = _to_float(info.get("n"))
    if sample_size is None or sample_size <= 0:
        return None

    hit_rate = _to_float(info.get("hit_rate"))
    trap_rate = _to_float(info.get("tradable_upper_neighbor_trap_rate"))
    forecast_above = _to_float(info.get("forecast_above_truth_rate"))
    model_above = _to_float(info.get("model_above_truth_rate"))

    if sample_size < 20:
        label = "мало истории"
        meaning = "городская память ещё тонкая, не делаем сильный вывод"
    elif trap_rate is not None and trap_rate >= 0.12:
        label = "верхний сосед опасен"
        meaning = "история часто показывала ложный добор на следующий градус"
    elif (
        (forecast_above is not None and forecast_above >= 0.60)
        or (model_above is not None and model_above >= 0.60)
    ):
        label = "модель склонна завышать"
        meaning = "сценарный верх читаем как риск, а не как основной финал"
    elif hit_rate is not None and hit_rate >= 0.62 and (trap_rate is None or trap_rate <= 0.06):
        label = "город читается ровнее"
        meaning = "по прошлым точным бакетам шум ниже, но подтверждение всё равно важно"
    elif hit_rate is not None and hit_rate < 0.45:
        label = "город шумный"
        meaning = "точный бакет часто менялся, без свежего WU/METAR лучше не спешить"
    else:
        label = "нейтральная память"
        meaning = "особого перекоса по точным бакетам пока не видно"

    stats = [f"n={int(round(sample_size))}"]
    if trap_rate is not None:
        stats.append(f"ловушки {_fmt_card_prob(trap_rate)}")
    temp_context = _bucket_temperature_context(snapshot, include_boundary=False)
    return f"• Память бакетов: <b>{_as_text(label)}</b>{temp_context} ({', '.join(stats)})"
