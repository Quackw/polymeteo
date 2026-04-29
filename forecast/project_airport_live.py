from typing import Dict, List, Optional

from forecast.project_forecast_engine import compute_recent_temp_trend


def compute_observation_trust_score(
    *,
    metar_age_min: Optional[int],
    consensus_info: Optional[Dict] = None,
    wu_temp: Optional[float] = None,
    metar_temp: Optional[float] = None,
    metar_has_temp: bool = True,
    metar_has_dewpoint: bool = True,
    metar_has_wind: bool = True,
) -> float:
    consensus = consensus_info or {}
    score = 1.0

    if not metar_has_temp:
        score -= 0.45
    if not metar_has_dewpoint:
        score -= 0.15
    if not metar_has_wind:
        score -= 0.10

    if metar_age_min is None:
        score -= 0.30
    elif metar_age_min <= 10:
        pass
    elif metar_age_min <= 20:
        score -= 0.12
    elif metar_age_min <= 35:
        score -= 0.28
    else:
        score -= 0.45

    status = consensus.get("status")
    if status == "confirmed":
        pass
    elif status == "soft_confirmed":
        score -= 0.05
    elif status == "mixed":
        score -= 0.20
    elif status in {"local_hotspot", "local_cool_bias"}:
        score -= 0.30
    elif status == "insufficient_data":
        score -= 0.12

    try:
        if wu_temp is not None and metar_temp is not None:
            delta = abs(float(wu_temp) - float(metar_temp))
            if delta >= 2.0:
                score -= 0.25
            elif delta >= 1.0:
                score -= 0.12
    except (TypeError, ValueError):
        score -= 0.05

    return max(0.0, min(1.0, round(score, 3)))


def summarize_airport_live_status(
    metar_age_min: Optional[int],
    temp_history: Optional[List],
    consensus_info: Optional[Dict] = None,
    wu_temp: Optional[float] = None,
    metar_temp: Optional[float] = None,
) -> Dict:
    trend_rate = compute_recent_temp_trend(temp_history or [], window_points=12)

    quality_score = compute_observation_trust_score(
        metar_age_min=metar_age_min,
        consensus_info=consensus_info,
        wu_temp=wu_temp,
        metar_temp=metar_temp,
        metar_has_temp=metar_temp is not None,
    )

    if metar_age_min is None:
        freshness = "unknown"
        freshness_line = "📡 Свежесть станции: время последнего airport update не определено."
    elif metar_age_min <= 10:
        freshness = "live"
        freshness_line = f"📡 Свежесть станции: данные аэропорта свежие, {int(metar_age_min)} мин назад."
    elif metar_age_min <= 20:
        freshness = "recent"
        freshness_line = f"📡 Свежесть станции: данные ещё рабочие, {int(metar_age_min)} мин назад."
    else:
        freshness = "stale"
        freshness_line = f"📡 Свежесть станции: airport METAR уже старый, {int(metar_age_min)} мин без обновления."

    if trend_rate is None:
        trend_line = "📈 Темп аэропорта: пока мало live-истории, чтобы уверенно оценить разгон."
    elif trend_rate >= 1.2:
        trend_line = f"📈 Темп аэропорта: быстрый рост ({trend_rate:+.1f}°C/ч) — станция реально добирает."
    elif trend_rate >= 0.4:
        trend_line = f"📈 Темп аэропорта: умеренный рост ({trend_rate:+.1f}°C/ч) — прогрев ещё идёт."
    elif trend_rate > -0.2:
        trend_line = f"📈 Темп аэропорта: почти без движения ({trend_rate:+.1f}°C/ч) — сильный добор пока не виден."
    elif trend_rate > -0.8:
        trend_line = f"📉 Темп аэропорта: рост уже затухает ({trend_rate:+.1f}°C/ч)."
    else:
        trend_line = f"📉 Темп аэропорта: станция уже охлаждается ({trend_rate:+.1f}°C/ч)."

    consensus = consensus_info or {}
    status = consensus.get("status")
    if status == "confirmed":
        consensus_line = "🛰 Airport-check: соседние станции поддерживают аэропортовый сценарий."
    elif status == "soft_confirmed":
        consensus_line = "🛰 Airport-check: вокруг в целом похоже на тот же сценарий."
    elif status == "local_hotspot":
        consensus_line = "🛰 Airport-check: аэропорт сейчас теплее окружения, возможен локальный перегрев станции."
    elif status == "local_cool_bias":
        consensus_line = "🛰 Airport-check: аэропорт холоднее соседей, станция может недобирать относительно окружения."
    elif status == "mixed":
        consensus_line = "🛰 Airport-check: соседние станции спорят между собой, сценарий вокруг аэропорта хрупкий."
    else:
        consensus_line = "🛰 Airport-check: рядом мало данных, поэтому опираемся в основном на сам аэропорт."

    resolution_line = None
    if wu_temp is not None and metar_temp is not None:
        delta = float(wu_temp) - float(metar_temp)
        if abs(delta) >= 1.0:
            resolution_line = (
                f"🎯 Резолюция: WU расходится с METAR на {delta:+.1f}°C — стоит внимательнее следить за следующим airport update."
            )
        elif abs(delta) >= 0.4:
            resolution_line = (
                f"🎯 Резолюция: WU близок к METAR ({delta:+.1f}°C), сильного конфликта нет."
            )

    quality_score = max(0.0, min(1.0, quality_score))
    if quality_score >= 0.8:
        verdict = "✅ Airport signal выглядит надёжно."
    elif quality_score >= 0.55:
        verdict = "🟡 Airport signal в целом рабочий, но без запаса по качеству."
    else:
        verdict = "⚠️ Airport signal хрупкий: лучше ждать следующего подтверждения."

    return {
        "freshness": freshness,
        "trend_rate": trend_rate,
        "quality_score": round(quality_score, 2),
        "lines": [line for line in [freshness_line, trend_line, consensus_line, resolution_line, verdict] if line],
    }
