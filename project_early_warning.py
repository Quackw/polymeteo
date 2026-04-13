from typing import Dict, Optional


def compute_early_warning(
    *,
    hours_to_peak: Optional[float],
    past_peak: bool,
    factors: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    airport_live_info: Optional[Dict] = None,
    upstream_info: Optional[Dict] = None,
) -> Dict[str, object]:
    factors = factors or {}
    nowcast_info = nowcast_info or {}
    consensus_info = consensus_info or {}
    airport_live_info = airport_live_info or {}
    upstream_info = upstream_info or {}

    hours_to_peak = None if hours_to_peak is None else max(0.0, float(hours_to_peak))
    trend_rate = factors.get("growth_trend_rate")
    growth_bias = float(factors.get("growth_bias") or 0.0)
    nowcast_status = str(nowcast_info.get("status") or "low")
    nowcast_signal = str(nowcast_info.get("signal") or "")
    consensus_status = str(consensus_info.get("status") or "")
    airport_quality = float(airport_live_info.get("quality_score") or 0.5)
    upstream_status = str(upstream_info.get("status") or "")
    upstream_signal = str(upstream_info.get("signal") or "")
    peak_locked = bool(factors.get("peak_locked"))

    status = "stable"
    title = "сценарий стабилен"
    summary = "пока нет сильных сигналов, что airport-сценарий меняется раньше ожиданий"
    lead_minutes = 30
    score = 0.55

    if past_peak or peak_locked:
        status = "closed"
        title = "день почти закрыт"
        summary = "новый сильный добор уже маловероятен, теперь важнее не ждать лишний рост"
        score = 0.9
    elif nowcast_signal in {"reversal", "convective_break", "wind_shift_break", "marine_turn"} or nowcast_status == "high":
        status = "break_risk"
        title = "ранний риск поломки"
        if nowcast_signal == "marine_turn":
            summary = "есть ранние признаки, что охлаждающий поток уже ломает airport-сценарий"
        elif nowcast_signal == "wind_shift_break":
            summary = "ветер на станции уже разворачивается, и прогрев может сломаться раньше, чем это видно рынку"
        elif nowcast_signal == "reversal":
            summary = "температура на аэропорту уже разворачивается вниз, сценарий начинает ломаться"
        elif nowcast_signal == "convective_break":
            summary = "облачность или осадки уже мешают сценарию, поздний добор под угрозой"
        else:
            summary = "краткосрочные airport-сигналы говорят, что сценарий может быстро уйти в другую сторону"
        lead_minutes = 20
        score = 0.85
    elif upstream_status == "risk" or upstream_signal in {"cooler_upstream", "weather_upstream"}:
        status = "upstream_risk"
        title = "риск подходит к аэропорту"
        if upstream_signal == "cooler_upstream":
            summary = "наветренные METAR-станции уже холоднее, поэтому добор на аэропорту может ослабнуть заранее"
        elif upstream_signal == "weather_upstream":
            summary = "в наветренном секторе уже есть облачность или осадки, сценарий может испортиться до следующего airport print"
        else:
            summary = "upstream METAR показывает риск, который ещё не полностью проявился на аэропорту"
        lead_minutes = int(upstream_info.get("lead_minutes") or 35)
        score = 0.8
    elif upstream_status == "supportive" and trend_rate is not None and trend_rate >= 0.2 and nowcast_status == "low":
        status = "strengthening"
        title = "сценарий усиливается"
        summary = "наветренный сектор поддерживает дальнейший прогрев аэропорта"
        lead_minutes = int(upstream_info.get("lead_minutes") or 45)
        score = 0.76
    elif consensus_status in {"local_hotspot", "local_cool_bias", "mixed"} and airport_quality < 0.7:
        status = "fragile"
        title = "сигнал хрупкий"
        summary = "аэропортовая станция сейчас живёт не так, как окружение, поэтому сценарий стоит перепроверять раньше рынка"
        lead_minutes = 40
        score = 0.72
    elif trend_rate is not None and growth_bias >= 0.3 and nowcast_status == "low" and airport_quality >= 0.8:
        status = "strengthening"
        title = "сценарий усиливается"
        summary = "airport-прогрев идёт лучше базового ожидания, и рынок может недооценивать ещё живой добор"
        lead_minutes = 45
        score = 0.78
    elif trend_rate is not None and trend_rate <= 0.1 and hours_to_peak is not None and hours_to_peak <= 2.0:
        status = "stalling"
        title = "прогрев затухает"
        summary = "до пика ещё есть время, но airport-рост уже тухнет и апсайд становится уже, чем кажется"
        lead_minutes = 35
        score = 0.7

    if status == "stable" and hours_to_peak is not None and hours_to_peak <= 1.0:
        summary = "до пика уже недалеко, поэтому теперь любой новый airport update особенно важен"
        lead_minutes = 15
        score = 0.62

    return {
        "status": status,
        "title": title,
        "summary": summary,
        "lead_minutes": lead_minutes,
        "score": round(score, 2),
    }
