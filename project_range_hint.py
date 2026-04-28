"""ARCH_TAG: canonical-analysis
ARCH_ROLE: shadow-only laddering/range-hint layer for audits and supporting diagnostics; never overrides settlement truth.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _confidence_band(confidence: Any) -> str:
    score = _safe_float(confidence)
    if score is None:
        return "unknown"
    if score >= 75:
        return "high"
    if score >= 60:
        return "medium"
    return "low"


def build_range_hint(
    *,
    proxy_max_c: Any,
    forecast_max_c: Any,
    market_reference_max_c: Any = None,
    next_level_c: Any = None,
    truth_status: Any = None,
    alert_status: Any = None,
    decision_ladder: Any = None,
    confidence: Any = None,
    temperature_phase: Any = None,
) -> Dict[str, Any]:
    proxy_max = _safe_float(proxy_max_c)
    forecast_max = _safe_float(forecast_max_c)
    market_reference = _safe_float(market_reference_max_c)
    next_level = _safe_float(next_level_c)
    truth = str(truth_status or "").strip()
    alert = str(alert_status or "").strip()
    ladder = str(decision_ladder or "").strip()
    phase = str(temperature_phase or "").strip()
    confidence_band = _confidence_band(confidence)

    if next_level is None:
        anchor_for_level = market_reference if market_reference is not None else proxy_max
        if anchor_for_level is not None:
            next_level = float(math.floor(anchor_for_level) + 1)

    anchor_max = market_reference if truth in {"market_confirmed", "pending_confirmation", "blocked_by_source_mismatch"} and market_reference is not None else proxy_max
    range_ceiling = forecast_max if forecast_max is not None else anchor_max
    if anchor_max is not None and range_ceiling is not None and range_ceiling < anchor_max:
        range_ceiling = anchor_max

    upside = None
    if anchor_max is not None and range_ceiling is not None:
        upside = round(range_ceiling - anchor_max, 1)

    if anchor_max is None and range_ceiling is None:
        state = "neutral"
        summary = "Диапазон: данных пока мало, сценарий нейтральный."
        execution_hint = "Наблюдать без продвижения сценария."
    elif truth == "blocked_by_source_mismatch" or ladder == "blocked_by_source_mismatch":
        state = "neutral"
        summary = "Диапазон: ⚠️ источники спорят, сценарий пока нейтральный."
        execution_hint = "Не продвигать максимум без source match."
    elif phase in {"past_peak", "closing_day"}:
        state = "flat"
        summary = "Диапазон: сценарий тянет к удержанию, а не к ускорению."
        execution_hint = "Считать день closeout, не ждать нового разгона."
    elif truth in {"display_only", "pending_confirmation"}:
        if confidence_band == "high" and upside is not None and 0.3 < upside <= 1.0:
            state = "weak_lift"
            summary = "Диапазон: без подтверждения возможен только слабый добор."
            execution_hint = "Ждать следующий апдейт и source support."
        else:
            state = "neutral"
            summary = "Диапазон: без подтверждения лучше считать день нейтральным."
            execution_hint = "Ждать следующий апдейт и source support."
    elif upside is None:
        state = "neutral"
        summary = "Диапазон: данных пока мало, сценарий нейтральный."
        execution_hint = "Собирать следующий апдейт."
    elif upside <= 0.3:
        state = "flat"
        summary = "Диапазон: сценарий тянет к удержанию, а не к ускорению."
        execution_hint = "Не ждать заметного добора."
    elif upside <= 1.0:
        state = "weak_lift"
        summary = "Диапазон: скорее боковик, слабый добор возможен."
        execution_hint = "Смотреть только аккуратный добор без ожидания ускорения."
    else:
        state = "soft_rise"
        if next_level is not None and anchor_max is not None and (next_level - anchor_max) <= 0.6:
            summary = "Диапазон: рост ограничен, ближайший уровень уже рядом."
        else:
            summary = "Диапазон: рост ограничен, верхний диапазон ещё выше."
        execution_hint = "Следить за следующим уровнем, но не считать его гарантированным."

    return {
        "current_max_c": anchor_max,
        "next_level_c": next_level,
        "range_ceiling_c": range_ceiling,
        "upside_c": upside,
        "range_state": state,
        "range_hint": summary,
        "execution_hint": execution_hint,
        "confidence_band": confidence_band,
        "truth_status": truth,
        "alert_status": alert,
        "decision_ladder": ladder,
    }


def build_range_hint_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        hint = build_range_hint(
            proxy_max_c=city_row.get("day_max"),
            forecast_max_c=city_row.get("predicted_max"),
            market_reference_max_c=city_row.get("market_reference_max_c"),
            next_level_c=city_row.get("next_level_target_c"),
            truth_status=city_row.get("temperature_truth_contract_status"),
            alert_status=city_row.get("temperature_alert_status"),
            decision_ladder=city_row.get("temperature_decision_ladder"),
            confidence=city_row.get("confidence"),
            temperature_phase=city_row.get("temperature_phase"),
        )
        rows.append(
            {
                "icao": city_row.get("icao"),
                "city": city_row.get("name") or city_row.get("city"),
                "current_max_c": hint.get("current_max_c"),
                "next_level_c": hint.get("next_level_c"),
                "range_ceiling_c": hint.get("range_ceiling_c"),
                "upside_c": hint.get("upside_c"),
                "range_state": hint.get("range_state"),
                "range_hint": hint.get("range_hint"),
                "execution_hint": hint.get("execution_hint"),
                "truth_status": city_row.get("temperature_truth_contract_status") or city_row.get("temperature_truth_status"),
                "confidence": city_row.get("confidence"),
            }
        )

    rank = {"soft_rise": 0, "weak_lift": 1, "flat": 2, "neutral": 3}
    rows.sort(key=lambda row: (rank.get(str(row.get("range_state") or ""), 9), str(row.get("icao") or "")))
    return rows


def render_range_hint_layer_report(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("range_state") or "unknown")
        counts[key] = counts.get(key, 0) + 1

    lines = [
        "# Range Hint Layer",
        "",
        "- Это supporting diagnostic слой: он описывает диапазон дня, но не меняет settlement truth.",
        f"- Городов: {len(rows)}",
        f"- Soft rise: {counts.get('soft_rise', 0)}",
        f"- Weak lift: {counts.get('weak_lift', 0)}",
        f"- Flat: {counts.get('flat', 0)}",
        f"- Neutral: {counts.get('neutral', 0)}",
        "",
        "| ICAO | City | Current max | Next | Ceiling | Range hint | Truth |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for row in rows:
        def _fmt(value: Any) -> str:
            number = _safe_float(value)
            return "—" if number is None else f"{number:.1f}°C"

        lines.append(
            "| {icao} | {city} | {current_max} | {next_level} | {ceiling} | {hint} | {truth} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                current_max=_fmt(row.get("current_max_c")),
                next_level=_fmt(row.get("next_level_c")),
                ceiling=_fmt(row.get("range_ceiling_c")),
                hint=row.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный.",
                truth=row.get("truth_status") or "—",
            )
        )
    return "\n".join(lines) + "\n"


def render_laddering_cases(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    lines = [
        "# Laddering Cases",
        "",
        "- Лестница `current max -> next level -> range ceiling` используется только как execution hint.",
        "- Если truth status конфликтует с диапазоном, truth status всегда главнее.",
        "",
    ]

    for title, state in (
        ("Мягкий рост ещё возможен", "soft_rise"),
        ("Слабый добор / боковик", "weak_lift"),
        ("Удержание", "flat"),
        ("Нейтральный режим", "neutral"),
    ):
        lines.append(f"## {title}")
        lines.append("")
        subset = [row for row in rows if row.get("range_state") == state]
        if not subset:
            lines.append("- Нет городов в этой группе.")
            lines.append("")
            continue
        for row in subset:
            lines.append(
                "- {icao} {city}: {hint} Execution hint: {exec_hint} Truth `{truth}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    hint=row.get("range_hint") or "Диапазон: данных пока мало, сценарий нейтральный.",
                    exec_hint=row.get("execution_hint") or "наблюдать следующий апдейт",
                    truth=row.get("truth_status") or "—",
                )
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
