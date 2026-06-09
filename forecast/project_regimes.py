from typing import Dict, Optional


def compute_weather_regime(
    *,
    icao=None,
    predicted_max,
    current_temp,
    confidence,
    hours_to_peak=None,
    factors: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    boundary_risk_info: Optional[Dict] = None,
) -> Dict[str, object]:
    factors = factors or {}
    consensus_info = consensus_info or {}
    nowcast_info = nowcast_info or {}
    boundary_risk_info = boundary_risk_info or {}
    station = str(icao or "").upper()

    rain_penalty = float(factors.get("rain_penalty") or 0.0)
    sea_breeze_penalty = float(factors.get("sea_breeze_penalty") or 0.0)
    cloud_penalty = float(factors.get("cloud_penalty") or 0.0)
    peak_locked = bool(factors.get("peak_locked"))
    past_peak = bool(factors.get("past_peak"))
    nowcast_status = str(nowcast_info.get("status") or "low")
    consensus_status = str(consensus_info.get("status") or "")
    boundary_status = str(boundary_risk_info.get("status") or "low")

    regime = "stable_heating"
    title = "устойчивый прогрев"
    summary = "день движется по базовому сценарию без сильных помех"
    trading_note = "такие дни проще читать по рынку и по станции"
    score = 0.8
    remaining = None

    if predicted_max is not None and current_temp is not None:
        try:
            remaining = max(0.0, float(predicted_max) - float(current_temp))
        except (TypeError, ValueError):
            remaining = None

    if peak_locked or past_peak:
        regime = "post_peak_lock"
        title = "день после пика"
        summary = "основной пик, похоже, уже сформирован и новый сильный добор маловероятен"
        trading_note = "после пика важнее не ждать лишний рост без нового сигнала"
        score = 0.9
    elif station in {"UUWW", "EPWA", "EFHK"} and boundary_status in {"medium", "high"} and hours_to_peak is not None and hours_to_peak <= 3.0:
        regime = "continental_boundary_day"
        title = "континентальный пограничный день"
        summary = "в таких городах поздний сдвиг на 1-2°C ещё может перевернуть исход рядом с границей"
        trading_note = "для Москвы и похожих станций особенно важен запас по бакету, если день ещё не закрыт"
        score = 0.54
    elif station in {"ZSPD", "ZSQD"} and (
        rain_penalty <= -0.5
        or cloud_penalty <= -0.8
        or nowcast_status in {"medium", "high"}
    ):
        regime = "china_coastal_regime_switch"
        title = "china coast: влажный переходный режим"
        summary = "облачность, влага и смена фона могут быстро сломать прямолинейный сценарий прогрева"
        trading_note = "по Шанхаю особенно важно не брать сигнал без свежего подтверждения nowcast"
        score = 0.56
    elif station in {"LLBG", "EGLC"} and (sea_breeze_penalty <= -0.8 or consensus_status in {"mixed", "local_hotspot", "local_cool_bias"}):
        regime = "coastal_station_trap"
        title = "прибрежная station-ловушка"
        summary = "бриз и локальный station-эффект могут сделать главную станцию заметно коварнее соседей"
        trading_note = "для прибрежных городов nearby важнее обычного, особенно перед пиком"
        score = 0.6
    elif station in {"LEMD", "LTAC"} and remaining is not None and remaining >= 2.0 and sea_breeze_penalty == 0.0 and rain_penalty > -0.5 and cloud_penalty > -0.8:
        regime = "dry_heat_extension"
        title = "сухой дневной добор"
        summary = "сухой континентальный фон оставляет больше пространства для позднего добора температуры"
        trading_note = "в таких городах рост часто умирает позже, чем кажется рынку"
        score = 0.82
    elif rain_penalty <= -1.0:
        regime = "rain_limited"
        title = "осадки режут максимум"
        summary = "осадки и мокрая поверхность ограничивают прогрев сильнее обычного"
        trading_note = "в таких днях рынок часто переоценивает дальнейший рост"
        score = 0.7
    elif sea_breeze_penalty <= -1.0:
        regime = "sea_breeze"
        title = "морской бриз"
        summary = "прибрежный приток прохладного воздуха может быстро затормозить нагрев"
        trading_note = "для прибрежных городов это один из самых коварных режимов"
        score = 0.72
    elif boundary_status == "high" or (boundary_status == "medium" and hours_to_peak is not None and hours_to_peak <= 2.0):
        regime = "boundary_day"
        title = "пограничный день"
        summary = "сценарий сидит рядом с границей бакета, и один апдейт ещё может всё перевернуть"
        trading_note = "здесь особенно важен запас по контракту"
        score = 0.58
    elif consensus_status in ("mixed", "local_hotspot", "local_cool_bias"):
        regime = "local_bias"
        title = "локальный station-эффект"
        summary = "основная станция живёт немного по-своему и хуже отражает общий фон вокруг"
        trading_note = "такие дни лучше читать через nearby и осторожнее переносить на рынок"
        score = 0.6
    elif nowcast_status == "high":
        regime = "fast_change_risk"
        title = "риск резкой смены"
        summary = "краткосрочные сигналы говорят, что сценарий может быстро уйти в другую сторону"
        trading_note = "до ставки лучше дождаться ещё одного подтверждения"
        score = 0.45
    elif cloud_penalty <= -1.0:
        regime = "cloud_limited"
        title = "облачность режет прогрев"
        summary = "облака держат нагрев ниже того, что был бы в ясный день"
        trading_note = "в таких режимах движение к следующему бакету часто идёт медленнее рынка"
        score = 0.68

    if station == "RJTT" and nowcast_status in {"medium", "high"} and hours_to_peak is not None and hours_to_peak <= 3.0:
        regime = "tokyo_transition_day"
        title = "tokyo: переходный день"
        summary = "в Токио сценарий ещё жив, но переходный режим может быстро увести день в другую ветку"
        trading_note = "по Токио лучше ждать подтверждение, если nowcast уже нервный"
        score = min(score, 0.58)

    if confidence is not None and float(confidence) < 70:
        score = min(score, 0.58)
        trading_note = "уверенность уже не высокая, поэтому режим лучше читать осторожно"

    if remaining is not None and remaining <= 0.4 and hours_to_peak is not None and hours_to_peak <= 2.0 and regime == "stable_heating":
        regime = "late_small_upside"
        title = "небольшой остаточный рост"
        summary = "основной сценарий ещё жив, но апсайд до конца дня уже не очень большой"
        trading_note = "в таком режиме рынок реже даёт крупный перевес"
        score = 0.74

    return {
        "regime": regime,
        "title": title,
        "summary": summary,
        "trading_note": trading_note,
        "score": round(score, 2),
    }
