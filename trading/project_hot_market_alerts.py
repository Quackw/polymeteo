"""ARCH_TAG: live
ARCH_ROLE: hot-market sentinel and pre-confirmation alert layer that speeds up detection without overriding settlement truth.
"""

from __future__ import annotations

import math
import time
from typing import Any, Dict, Iterable, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _confidence_band(confidence: Any) -> str:
    score = _safe_float(confidence)
    if score is None:
        return "unknown"
    if score >= 75:
        return "high"
    if score >= 60:
        return "medium"
    return "low"


def _fmt_temp(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "—"
    return f"{number:.1f}°C"


def _threshold_pressure_band(score: float) -> str:
    if score >= 70:
        return "imminent"
    if score >= 50:
        return "high"
    if score >= 30:
        return "medium"
    return "low"


def _compute_threshold_pressure_score(
    *,
    next_gap: Optional[float],
    upside: Optional[float],
    short_temp_rate: Optional[float],
    boundary: Optional[float],
    edge: Optional[float],
    confidence_band: str,
    near_close_window: bool,
    phase: str,
    odds: str,
) -> float:
    score = 0.0

    if next_gap is not None:
        if next_gap <= 0.15:
            score += 34.0
        elif next_gap <= 0.35:
            score += 28.0
        elif next_gap <= 0.55:
            score += 20.0
        elif next_gap <= 0.80:
            score += 12.0

    if upside is not None:
        if upside >= 0.8:
            score += 16.0
        elif upside >= 0.5:
            score += 12.0
        elif upside >= 0.3:
            score += 8.0

    if short_temp_rate is not None:
        if short_temp_rate >= 1.2:
            score += 18.0
        elif short_temp_rate >= 0.7:
            score += 14.0
        elif short_temp_rate >= 0.35:
            score += 8.0
        elif short_temp_rate > 0.0:
            score += 4.0

    if boundary is not None:
        boundary_abs = abs(boundary)
        if boundary_abs <= 0.15:
            score += 8.0
        elif boundary_abs <= 0.30:
            score += 4.0

    if edge is not None and odds == "live_quotes":
        if edge >= 0.12:
            score += 12.0
        elif edge >= 0.08:
            score += 8.0
        elif edge >= 0.05:
            score += 4.0

    if near_close_window:
        score += 6.0

    if confidence_band == "high":
        score += 6.0
    elif confidence_band == "medium":
        score += 2.0
    elif confidence_band == "low":
        score -= 10.0

    if phase in {"past_peak", "closing_day"}:
        score -= 18.0
    elif phase == "near_peak":
        score -= 4.0

    return max(0.0, min(100.0, round(score, 1)))


def build_hot_market_signal(
    *,
    current_temp_c: Any,
    day_max_c: Any,
    forecast_max_c: Any,
    market_reference_max_c: Any = None,
    next_level_c: Any = None,
    boundary_margin: Any = None,
    edge_pct: Any = None,
    market_prob: Any = None,
    confidence: Any = None,
    truth_status: Any = None,
    alert_status: Any = None,
    decision_ladder: Any = None,
    temperature_phase: Any = None,
    hours_to_peak: Any = None,
    resolution_guard_blocked: Any = None,
    resolution_guard_reason: Any = None,
    odds_status: Any = None,
    local_hour: Any = None,
    temp_history: Any = None,
    short_temp_rate_c_per_h: Any = None,
) -> Dict[str, Any]:
    current_temp = _safe_float(current_temp_c)
    day_max = _safe_float(day_max_c)
    forecast_max = _safe_float(forecast_max_c)
    market_reference = _safe_float(market_reference_max_c)
    next_level = _safe_float(next_level_c)
    boundary = _safe_float(boundary_margin)
    edge = _safe_float(edge_pct)
    market_price = _safe_float(market_prob)
    confidence_band = _confidence_band(confidence)
    phase = str(temperature_phase or "").strip()
    truth = str(truth_status or "").strip()
    alert = str(alert_status or "").strip()
    ladder = str(decision_ladder or "").strip()
    odds = str(odds_status or "").strip() or "unknown"
    blocked = bool(resolution_guard_blocked) or ladder == "blocked_by_source_mismatch" or truth == "blocked_by_source_mismatch"
    blocked_reason = str(resolution_guard_reason or "").strip() or "blocked by source mismatch"
    hours_left = _safe_float(hours_to_peak)
    local_hour_value = _safe_float(local_hour)
    short_temp_rate = _safe_float(short_temp_rate_c_per_h)
    if short_temp_rate is None and temp_history:
        try:
            short_temp_rate = _safe_float(compute_recent_temp_trend(temp_history, window_points=6))
        except Exception:
            short_temp_rate = None

    if next_level is None:
        anchor = market_reference if market_reference is not None else day_max
        if anchor is not None:
            next_level = float(math.floor(anchor) + 1)

    anchor_max = day_max
    if truth in {"pending_confirmation", "market_confirmed", "blocked_by_source_mismatch"} and market_reference is not None:
        anchor_max = market_reference
    if anchor_max is None:
        anchor_max = current_temp

    reference_temp = current_temp
    if reference_temp is None or (day_max is not None and day_max > reference_temp):
        reference_temp = day_max

    next_gap = None
    if next_level is not None and reference_temp is not None:
        next_gap = round(next_level - reference_temp, 1)

    upside = None
    if forecast_max is not None and anchor_max is not None:
        upside = round(forecast_max - anchor_max, 1)

    market_reference_gap = None
    if market_reference is not None and day_max is not None:
        market_reference_gap = round(market_reference - day_max, 1)

    near_threshold = bool(
        next_gap is not None
        and -0.2 <= next_gap <= 0.4
        and forecast_max is not None
        and next_level is not None
        and forecast_max >= next_level - 0.1
    )
    near_close_window = bool(
        phase in {"near_peak", "closing_day", "past_peak"}
        or (hours_left is not None and 0.0 <= hours_left <= 2.0)
    )
    market_pressure = bool(
        edge is not None
        and edge >= 0.08
        and boundary is not None
        and abs(boundary) <= 0.25
        and odds == "live_quotes"
    )
    temp_rate_trigger = bool(short_temp_rate is not None and short_temp_rate >= 0.45)
    candidate_growth = bool(
        day_max is not None
        and current_temp is not None
        and current_temp >= day_max - 0.1
        and upside is not None
        and upside >= 0.4
        and phase not in {"past_peak", "closing_day"}
        and (short_temp_rate is None or short_temp_rate >= 0.1)
    )

    threshold_pressure_score = _compute_threshold_pressure_score(
        next_gap=next_gap,
        upside=upside,
        short_temp_rate=short_temp_rate,
        boundary=boundary,
        edge=edge,
        confidence_band=confidence_band,
        near_close_window=near_close_window,
        phase=phase,
        odds=odds,
    )
    threshold_pressure_band = _threshold_pressure_band(threshold_pressure_score)

    watch_window_active = bool(
        not blocked
        and phase not in {"past_peak", "closing_day"}
        and (
            near_threshold
            or threshold_pressure_band in {"high", "imminent"}
            or (
                threshold_pressure_band == "medium"
                and next_gap is not None
                and next_gap <= 0.8
                and upside is not None
                and upside >= 0.3
            )
            or (near_close_window and threshold_pressure_band != "low")
        )
    )
    if near_threshold and temp_rate_trigger:
        watch_window_reason = "near_threshold_fast_rate"
    elif near_threshold:
        watch_window_reason = "near_threshold"
    elif market_pressure and threshold_pressure_band in {"high", "imminent"}:
        watch_window_reason = "market_pressure_watch"
    elif temp_rate_trigger and threshold_pressure_band in {"high", "imminent"}:
        watch_window_reason = "pressure_and_temp_rate"
    elif near_close_window and threshold_pressure_band != "low":
        watch_window_reason = "near_close_watch"
    elif watch_window_active:
        watch_window_reason = "threshold_pressure_watch"
    else:
        watch_window_reason = ""

    pre_alert_state = "none"
    pre_alert_line = ""
    pre_alert_reason = ""

    medium_plus_confidence = confidence_band in {"medium", "high"}

    if blocked:
        routing_state = "stale/blocked"
    elif alert == "market_confirmed_max" or ladder == "market_confirmed":
        routing_state = "market_confirmed_max"
    elif alert == "pending_settlement_confirmation" or ladder == "confirmed":
        routing_state = "pending_confirmation"
    else:
        if (
            near_threshold
            and medium_plus_confidence
            and phase not in {"past_peak", "closing_day"}
            and (temp_rate_trigger or threshold_pressure_band in {"high", "imminent"} or market_pressure)
        ):
            pre_alert_state = "likely_flip_soon"
            pre_alert_line = "Предварительный сигнал: следующий уровень уже рядом."
            pre_alert_reason = "day is near the next bucket and forecast still leans upward"
        elif candidate_growth and medium_plus_confidence and threshold_pressure_band in {"high", "imminent"}:
            pre_alert_state = "candidate_max"
            pre_alert_line = "Предварительный сигнал: новый дневной MAX может прийти на следующем апдейте."
            pre_alert_reason = "current temperature is already pressing the observed max"
        elif market_pressure and watch_window_active and medium_plus_confidence:
            pre_alert_state = "market_pressure_rising"
            pre_alert_line = "Предварительный сигнал: рынок горячий, near-threshold давление растёт."
            pre_alert_reason = "edge and boundary margin suggest the market may flip quickly"
        elif watch_window_active and medium_plus_confidence and threshold_pressure_band in {"medium", "high", "imminent"}:
            pre_alert_state = "approaching_max"
            pre_alert_line = "Предварительный сигнал: город подходит к следующему уровню."
            pre_alert_reason = "watch-window is active before the immediate flip distance"

        if pre_alert_state != "none":
            routing_state = "pre-alert"
        elif watch_window_active:
            routing_state = "watch"
        else:
            routing_state = "idle"

    if blocked:
        hot_market_tier = "warm"
        poll_interval_sec = 30
        summary = "Рынок горячий, но truth path сейчас заблокирован."
    else:
        forecast_gap_watch = bool(
            truth in {"display_only", "candidate"}
            and not blocked
            and next_gap is not None
            and next_gap <= 1.0
            and upside is not None
            and upside >= 1.0
            and confidence_band in {"medium", "high"}
            and phase not in {"past_peak", "closing_day"}
        )
        if routing_state == "idle" and forecast_gap_watch:
            routing_state = "watch"
        if (
            routing_state == "pending_confirmation"
            or pre_alert_state in {"likely_flip_soon", "candidate_max"}
            or threshold_pressure_band == "imminent"
        ):
            hot_market_tier = "hot"
            poll_interval_sec = 15 if watch_window_active else 20
        elif (
            routing_state == "market_confirmed_max"
            or pre_alert_state in {"approaching_max", "market_pressure_rising"}
            or watch_window_active
            or forecast_gap_watch
            or near_close_window
            or (boundary is not None and abs(boundary) <= 0.35)
        ):
            hot_market_tier = "warm"
            poll_interval_sec = 25 if watch_window_active else 30
        else:
            hot_market_tier = "normal"
            poll_interval_sec = 60
        if routing_state == "market_confirmed_max":
            summary = "Рынок уже перешёл в подтверждённый MAX path."
        elif routing_state == "pending_confirmation":
            summary = "Settlement-aware ориентир уже сдвинулся, но день ещё открыт."
        elif pre_alert_line:
            summary = pre_alert_line
        elif forecast_gap_watch:
            summary = "Forecast-gap watch: следующий уровень ещё не рядом, но запас вверх заметный."
        elif watch_window_active:
            summary = "Watch-window активен: город уже тянется к следующему уровню."
        elif near_close_window:
            summary = "Город входит в near-close окно: лишняя задержка сейчас особенно дорогая."
        else:
            summary = "Обычный polling режим."

    if local_hour_value is not None and not (6 <= local_hour_value <= 18.5):
        watch_window_active = False
        watch_window_reason = ""
        hot_market_tier = "normal"
        poll_interval_sec = 60
        if routing_state == "pre-alert":
            routing_state = "idle"
            pre_alert_state = "none"
            pre_alert_line = ""
            pre_alert_reason = ""
        if routing_state == "watch":
            routing_state = "idle"

    reasons: List[str] = []
    if near_threshold:
        reasons.append("near_threshold")
    if candidate_growth:
        reasons.append("candidate_growth")
    if market_pressure:
        reasons.append("market_pressure")
    if temp_rate_trigger:
        reasons.append("temp_rate_trigger")
    if near_close_window:
        reasons.append("near_close_window")
    if watch_window_active:
        reasons.append("watch_window")
    if 'forecast_gap_watch' in locals() and forecast_gap_watch:
        reasons.append("forecast_gap_watch")
    reasons.append(f"pressure_{threshold_pressure_band}")
    if truth == "pending_confirmation":
        reasons.append("settlement_open_day")
    if blocked:
        reasons.append("blocked_by_truth")
    if odds in {"cached_context_only", "fetch_failed"}:
        reasons.append(f"odds_{odds}")

    priority_score = {"hot": 3, "warm": 2, "normal": 1}.get(hot_market_tier, 1)
    priority_score += int(threshold_pressure_score // 20)
    if blocked:
        priority_score += 1
    if confidence_band == "high" and hot_market_tier != "normal":
        priority_score += 1

    return {
        "hot_market_tier": hot_market_tier,
        "hot_market_active": hot_market_tier in {"hot", "warm"},
        "poll_interval_sec": poll_interval_sec,
        "priority_score": priority_score,
        "summary_line": summary,
        "routing_state": routing_state,
        "pre_alert_state": pre_alert_state,
        "pre_alert_line": pre_alert_line,
        "pre_alert_reason": pre_alert_reason,
        "pre_alert_signature": (
            f"{pre_alert_state}|{next_level if next_level is not None else 'na'}|"
            f"{day_max if day_max is not None else 'na'}|{market_reference if market_reference is not None else 'na'}|"
            f"{truth}|{alert}|{threshold_pressure_band}|{watch_window_active}"
        ),
        "near_threshold": near_threshold,
        "near_close_window": near_close_window,
        "candidate_growth": candidate_growth,
        "market_pressure": market_pressure,
        "threshold_pressure_score": threshold_pressure_score,
        "threshold_pressure_band": threshold_pressure_band,
        "watch_window_active": watch_window_active,
        "watch_window_reason": watch_window_reason,
        "short_temp_rate_c_per_h": short_temp_rate,
        "temp_rate_trigger": temp_rate_trigger,
        "reasons": reasons,
        "blocked_reason": blocked_reason if blocked else "",
        "confidence_band": confidence_band,
        "truth_status": truth,
        "alert_status": alert,
        "decision_ladder": ladder,
        "next_gap_c": next_gap,
        "forecast_upside_c": upside,
        "market_reference_gap_c": market_reference_gap,
        "reference_temp_c": reference_temp,
        "next_level_c": next_level,
        "current_temp_c": current_temp,
        "day_max_c": day_max,
        "market_reference_max_c": market_reference,
        "forecast_max_c": forecast_max,
        "boundary_margin": boundary,
        "edge_pct": edge,
        "market_prob": market_price,
        "odds_status": odds,
    }


def should_emit_preconfirmation_alert(
    previous_signature: Optional[str],
    previous_state: Optional[str],
    current_signal: Optional[Dict[str, Any]],
    *,
    last_alert_ts: Optional[float] = None,
    now_ts: Optional[float] = None,
    cooldown_sec: int = 900,
) -> bool:
    if not current_signal:
        return False
    current_state = str(current_signal.get("pre_alert_state") or "none")
    if current_state == "none":
        return False
    current_signature = str(current_signal.get("pre_alert_signature") or "")
    prev_state = str(previous_state or "")
    prev_signature = str(previous_signature or "")

    if not prev_state and not prev_signature:
        return False
    if current_state != prev_state or current_signature != prev_signature:
        return True

    now_value = now_ts if now_ts is not None else time.time()
    last_sent = float(last_alert_ts or 0.0)
    return bool(last_sent and now_value - last_sent >= cooldown_sec and current_signal.get("hot_market_tier") == "hot")


def build_preconfirmation_alert_payload(
    *,
    city: str,
    signal: Dict[str, Any],
) -> Optional[Dict[str, str]]:
    if not signal or str(signal.get("pre_alert_state") or "none") == "none":
        return None

    current_temp = _fmt_temp(signal.get("current_temp_c"))
    day_max = _fmt_temp(signal.get("day_max_c"))
    next_level = _fmt_temp(signal.get("next_level_c"))
    truth = str(signal.get("truth_status") or "")
    truth_note = (
        "Settlement source ещё не подтвердил новый MAX."
        if truth in {"display_only", "pending_confirmation"}
        else "Это ранний сигнал, не финальное подтверждение."
    )
    return {
        "title": f"🔥 <b>{city} | PRE-ALERT</b>",
        "line": str(signal.get("pre_alert_line") or "Предварительный сигнал по рынку."),
        "detail": f"Сейчас {current_temp} | MAX {day_max} | следующий уровень {next_level}.",
        "truth_note": truth_note,
    }


def build_hot_market_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        signal = build_hot_market_signal(
            current_temp_c=city_row.get("current_temp"),
            day_max_c=city_row.get("day_max"),
            forecast_max_c=city_row.get("predicted_max"),
            market_reference_max_c=city_row.get("market_reference_max_c"),
            next_level_c=city_row.get("next_level_target_c"),
            boundary_margin=city_row.get("boundary_margin"),
            edge_pct=city_row.get("edge_pct"),
            market_prob=city_row.get("market_prob"),
            confidence=city_row.get("confidence"),
            truth_status=city_row.get("temperature_truth_contract_status"),
            alert_status=city_row.get("temperature_alert_status"),
            decision_ladder=city_row.get("temperature_decision_ladder"),
            temperature_phase=city_row.get("temperature_phase"),
            resolution_guard_blocked=city_row.get("resolution_guard_blocked"),
            resolution_guard_reason=city_row.get("resolution_guard_reason"),
            odds_status=city_row.get("odds_status"),
            short_temp_rate_c_per_h=city_row.get("hot_market_short_temp_rate_c_per_h"),
        )
        rows.append(
            {
                "icao": city_row.get("icao"),
                "city": city_row.get("name") or city_row.get("city"),
                "hot_market_tier": signal.get("hot_market_tier"),
                "poll_interval_sec": signal.get("poll_interval_sec"),
                "routing_state": signal.get("routing_state"),
                "pre_alert_state": signal.get("pre_alert_state"),
                "summary_line": signal.get("summary_line"),
                "truth_status": city_row.get("temperature_truth_contract_status"),
                "temperature_alert_status": city_row.get("temperature_alert_status"),
                "current_temp_c": signal.get("current_temp_c"),
                "day_max_c": signal.get("day_max_c"),
                "market_reference_max_c": signal.get("market_reference_max_c"),
                "next_level_c": signal.get("next_level_c"),
                "next_gap_c": signal.get("next_gap_c"),
                "forecast_upside_c": signal.get("forecast_upside_c"),
                "boundary_margin": signal.get("boundary_margin"),
                "edge_pct": signal.get("edge_pct"),
                "priority_score": signal.get("priority_score"),
                "threshold_pressure_score": signal.get("threshold_pressure_score"),
                "threshold_pressure_band": signal.get("threshold_pressure_band"),
                "watch_window_active": signal.get("watch_window_active"),
                "watch_window_reason": signal.get("watch_window_reason"),
                "short_temp_rate_c_per_h": signal.get("short_temp_rate_c_per_h"),
                "confidence_band": signal.get("confidence_band"),
                "reasons": ", ".join(signal.get("reasons") or []),
            }
        )

    rank = {"hot": 0, "warm": 1, "normal": 2}
    rows.sort(
        key=lambda row: (
            rank.get(str(row.get("hot_market_tier") or ""), 9),
            -(int(row.get("priority_score") or 0)),
            str(row.get("icao") or ""),
        )
    )
    return rows


def render_hot_market_alert_design(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    hot = sum(1 for row in rows if row.get("hot_market_tier") == "hot")
    warm = sum(1 for row in rows if row.get("hot_market_tier") == "warm")
    lines = [
        "# Hot Market Alert Design",
        "",
        "- Слой ускоряет detection и delivery только для горячих рынков, но не меняет settlement truth.",
        f"- Hot cities now: **{hot}**",
        f"- Warm cities now: **{warm}**",
        "",
        "| ICAO | City | Tier | Poll | Pressure | Watch | Routing | Summary |",
        "| --- | --- | --- | ---: | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {tier} | {poll} | {pressure} | {watch} | {routing} | {summary} |".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                tier=row.get("hot_market_tier") or "normal",
                poll=row.get("poll_interval_sec") or 60,
                pressure=row.get("threshold_pressure_band") or "low",
                watch="yes" if row.get("watch_window_active") else "—",
                routing=row.get("routing_state") or "idle",
                summary=row.get("summary_line") or "Обычный polling режим.",
            )
        )
    return "\n".join(lines) + "\n"


def render_preconfirmation_rules(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("pre_alert_state") or "none")
        counts[key] = counts.get(key, 0) + 1

    lines = [
        "# Preconfirmation Rules",
        "",
        "- `pre-alert` never upgrades settlement truth on its own.",
        "- `pending_confirmation` remains the open-day settlement-aware state.",
        "- `market_confirmed_max` remains the only hard confirmed max state.",
        "- `stale/blocked` means source mismatch or a resolution guard blocks promotion.",
        "",
        f"- candidate_max: **{counts.get('candidate_max', 0)}**",
        f"- approaching_max: **{counts.get('approaching_max', 0)}**",
        f"- likely_flip_soon: **{counts.get('likely_flip_soon', 0)}**",
        f"- market_pressure_rising: **{counts.get('market_pressure_rising', 0)}**",
        "",
    ]
    for row in rows:
        if row.get("pre_alert_state") in {None, "", "none"}:
            continue
        lines.append(
            "- {icao} {city}: `{state}` -> {summary} Truth `{truth}`. Pressure `{pressure}`, watch `{watch}`.".format(
                icao=row.get("icao") or "—",
                city=row.get("city") or "—",
                state=row.get("pre_alert_state"),
                summary=row.get("summary_line") or "Предварительный сигнал по рынку.",
                truth=row.get("truth_status") or "—",
                pressure=row.get("threshold_pressure_band") or "low",
                watch="on" if row.get("watch_window_active") else "off",
            )
        )
    if lines[-1] == "":
        lines.append("- Сейчас активных pre-alert кейсов нет.")
    return "\n".join(lines).rstrip() + "\n"


def render_alert_latency_audit(rows: Iterable[Dict[str, object]]) -> str:
    rows = list(rows)
    hot_rows = [row for row in rows if row.get("hot_market_tier") == "hot"]
    blocked_rows = [row for row in rows if row.get("routing_state") == "stale/blocked"]
    lines = [
        "# Alert Latency Audit",
        "",
        "- Этот аудит показывает, где система уже должна работать быстрее, а где truth guard намеренно тормозит promotion.",
        f"- Hot paths: **{len(hot_rows)}**",
        f"- Blocked paths: **{len(blocked_rows)}**",
        "",
        "## Hot paths",
        "",
    ]
    if not hot_rows:
        lines.append("- Сейчас нет hot markets.")
    else:
        for row in hot_rows:
            lines.append(
                "- {icao} {city}: poll `{poll}s`, routing `{routing}`, pressure `{pressure}`, next gap `{gap}`, short rate `{rate}`, reasons `{reasons}`.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    poll=row.get("poll_interval_sec") or 60,
                    routing=row.get("routing_state") or "idle",
                    pressure=row.get("threshold_pressure_band") or "low",
                    gap=f"{float(row.get('next_gap_c')):.1f}°C" if _safe_float(row.get("next_gap_c")) is not None else "—",
                    rate=f"{float(row.get('short_temp_rate_c_per_h')):+.1f}°C/ч" if _safe_float(row.get("short_temp_rate_c_per_h")) is not None else "—",
                    reasons=row.get("reasons") or "—",
                )
            )
    lines.extend(
        [
            "",
            "## Blocked / protected paths",
            "",
        ]
    )
    if not blocked_rows:
        lines.append("- Сейчас нет blocked hot-market paths.")
    else:
        for row in blocked_rows:
            lines.append(
                "- {icao} {city}: blocked while tier `{tier}`. Truth `{truth}` keeps this out of confirmed alerts.".format(
                    icao=row.get("icao") or "—",
                    city=row.get("city") or "—",
                    tier=row.get("hot_market_tier") or "normal",
                    truth=row.get("truth_status") or "—",
                )
            )
    return "\n".join(lines) + "\n"
