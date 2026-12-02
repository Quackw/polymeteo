import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


_PHYSICS_PARAMS_PATH = Path(__file__).resolve().parents[1] / "config" / "physics_params.json"

_DEFAULT_SEA_CITIES: Dict[str, Dict[str, Any]] = {
    "EGLC": {"sea_dir_range": (180, 280), "sea_name": "Ла-Манш", "hot_threshold": 22.0},
    "LLBG": {"sea_dir_range": (240, 310), "sea_name": "Средиземное море", "hot_threshold": 24.0},
}


@lru_cache(maxsize=1)
def load_physics_params() -> Dict[str, Any]:
    """Load tunable physics parameters from config/physics_params.json with safe defaults."""
    if _PHYSICS_PARAMS_PATH.is_file():
        try:
            data = json.loads(_PHYSICS_PARAMS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {"sea_breeze_cities": _DEFAULT_SEA_CITIES}


def compute_wind_adjustment(
    wind_dir,
    wind_kt,
    south_range: Tuple[int, int],
    west_range: Tuple[int, int],
    cold_wind: bool,
    t850_peak: Optional[float] = None,
):
    wind_bonus = 0.0
    wind_label = "нет данных о ветре"

    if not wind_dir or wind_dir == "VRB":
        return wind_bonus, wind_label

    wd = int(wind_dir)
    s1, s2 = south_range
    w1, w2 = west_range

    if cold_wind:
        cold_penalty = -min(1.5, (wind_kt or 0) / 10 * 0.8)
        return cold_penalty, f"❄️ Холодный ветер {cold_penalty:.1f}°C"

    if s1 <= wd <= s2:
        warm_factor = 0.3
        if t850_peak is not None:
            if t850_peak > 20:
                warm_factor = 1.0
            elif t850_peak > 15:
                warm_factor = 0.6
        wind_bonus = min(2.5, (wind_kt or 0) / 10 * 1.5 * warm_factor)
        return wind_bonus, f"🔥 Горячий ветер +{wind_bonus:.1f}°C"

    if w1 <= wd <= w2:
        wind_bonus = -min(1.2, (wind_kt or 0) / 15 * 1.2)
        return wind_bonus, f"🌊 Морской бриз {wind_bonus:.1f}°C"

    return wind_bonus, f"Ветер {wd}° нейтральный"


def describe_precip_penalty(
    phenomena_present: bool,
    precip_prob: int,
    precip_start,
    hrs_left: float,
    now_utc: Optional[datetime] = None,
):
    if phenomena_present:
        return -2.0, "осадки есть сейчас"

    now_utc = now_utc or datetime.now(timezone.utc)
    now_hour = now_utc.hour + now_utc.minute / 60
    now_day = now_utc.day

    if precip_prob == 40:
        rain_penalty = -1.5
        default_label = "осадки PROB40 в TAF"
    elif precip_prob == 30:
        rain_penalty = -0.8
        default_label = "осадки PROB30 в TAF"
    else:
        return 0.0, None

    if not precip_start:
        return rain_penalty, default_label

    precip_day, precip_hour = precip_start
    if precip_day == now_day:
        hours_until = precip_hour - now_hour
    else:
        hours_until = precip_hour - now_hour + 24

    if hours_until < 0:
        hours_until += 24

    if hours_until > hrs_left:
        return 0.0, None

    if hours_until < 1:
        mins = int(hours_until * 60)
        return rain_penalty, f"осадки PROB{precip_prob} через {mins}м ({precip_day:02d}:{precip_hour:02d}Z)"

    return rain_penalty, f"осадки PROB{precip_prob} через {hours_until:.1f}ч ({precip_day:02d}:{precip_hour:02d}Z)"


def compute_cloud_adjustment(
    cloud_cover: Optional[float],
    cloud_low: Optional[float] = None,
    cloud_mid: Optional[float] = None,
    cloud_high: Optional[float] = None,
    shortwave_radiation: Optional[float] = None,
) -> Tuple[float, Optional[str]]:
    cloud_cover = 0.0 if cloud_cover is None else float(cloud_cover)
    cloud_low = None if cloud_low is None else float(cloud_low)
    cloud_mid = None if cloud_mid is None else float(cloud_mid)
    cloud_high = None if cloud_high is None else float(cloud_high)
    shortwave_radiation = None if shortwave_radiation is None else float(shortwave_radiation)

    if cloud_low is not None and cloud_low >= 70:
        return -2.2, "низкая облачность режет прогрев"
    if cloud_low is not None and cloud_low >= 40:
        return -1.2, "частичная низкая облачность ослабляет инсоляцию"
    if cloud_mid is not None and cloud_mid >= 70:
        return -0.9, "средняя облачность снижает дневной прогрев"
    if cloud_cover >= 85 and shortwave_radiation is not None and shortwave_radiation < 350:
        return -1.4, "плотная облачность держит низкую радиацию"
    if cloud_high is not None and cloud_high >= 75:
        return -0.2, "высокая облачность влияет слабо"
    if cloud_cover <= 15 and shortwave_radiation is not None and shortwave_radiation >= 650:
        return 0.3, "ясное небо усиливает прогрев"
    return 0.0, None


def compute_sea_breeze_adjustment(
    icao: str,
    temp: Optional[float],
    wind_dir,
    wind_kt: Optional[float],
    local_hour: float,
    fh,
) -> Tuple[Optional[str], float, Optional[str]]:
    params = load_physics_params()
    sea_cities = params.get("sea_breeze_cities") or _DEFAULT_SEA_CITIES
    breeze_penalties = params.get("sea_breeze_penalties") or {}
    if icao not in sea_cities or temp is None:
        return None, 0.0, None

    city = sea_cities[icao]
    s1, s2 = city["sea_dir_range"]
    sea_name = city["sea_name"]
    hot_threshold = float(city["hot_threshold"])

    try:
        wd = None if wind_dir in (None, "VRB", "") else int(float(wind_dir)) % 360
    except (TypeError, ValueError):
        wd = None

    humidity = fh.get("humidity")
    cloud_cover = fh.get("cloud_cover")
    shortwave = fh.get("shortwave")
    if shortwave is None:
        shortwave = fh.get("radiation")
    cloud_low = fh.get("cloud_low")

    hot_day = float(temp) >= hot_threshold
    afternoon = 12 <= local_hour <= 18
    weak_wind = wind_kt is not None and float(wind_kt) <= 8
    moderate_wind = wind_kt is not None and float(wind_kt) <= 14
    from_sea = wd is not None and s1 <= wd <= s2
    clear_enough = cloud_cover is None or float(cloud_cover) <= 65
    humid = humidity is not None and float(humidity) >= 55
    strong_heating = shortwave is None or float(shortwave) >= 500
    low_cloud_block = cloud_low is not None and float(cloud_low) >= 70

    if not afternoon or not hot_day or low_cloud_block:
        return None, 0.0, None

    if from_sea and moderate_wind and clear_enough:
        penalty = float(breeze_penalties.get("high_strong_heating", -2.6)) if strong_heating else float(breeze_penalties.get("high_normal", -2.1))
        risk = "🔴 ВЫСОКИЙ"
        desc = (
            f"Береговой поток {wd}°/{float(wind_kt or 0):.0f} уз при T={float(temp):.1f}°C "
            f"и хорошей инсоляции запускает морской бриз с {sea_name}. "
            f"Охлаждение порядка {abs(penalty):.1f}°C к дневному MAX."
        )
        return risk, penalty, desc

    if weak_wind and clear_enough and (strong_heating or humid):
        penalty = float(breeze_penalties.get("moderate_humid", -1.4)) if humid else float(breeze_penalties.get("moderate_normal", -1.0))
        risk = "🟡 УМЕРЕННЫЙ"
        desc = (
            f"Слабый фоновой ветер ({float(wind_kt or 0):.0f} уз), прогретая суша и "
            f"{'влажный приземный слой' if humid else 'ясное небо'} создают окно для бриза с {sea_name}. "
            f"Во второй половине дня возможен штраф {abs(penalty):.1f}°C."
        )
        return risk, penalty, desc

    return None, 0.0, None


def cap_temperature_growth(temp: float, temp_growth_sine: float, hrs_left: float) -> float:
    max_growth_limits = [
        (0.5, 0.5),
        (1.0, 1.0),
        (2.0, 1.5),
        (3.0, 2.0),
        (999, 3.0),
    ]

    max_allowed_growth = 3.0
    for hrs_threshold, growth_limit in max_growth_limits:
        if hrs_left <= hrs_threshold:
            max_allowed_growth = growth_limit
            break

    sine_growth = temp_growth_sine - temp
    if sine_growth > max_allowed_growth:
        return temp + max_allowed_growth
    return temp_growth_sine


def compute_clear_morning_upside(
    current_temp: Optional[float],
    day_max: Optional[float],
    model_avg: Optional[float],
    hours_to_peak: Optional[float],
    cloud_cover: Optional[float] = None,
    cloud_low: Optional[float] = None,
    shortwave_radiation: Optional[float] = None,
    precip: Optional[float] = None,
    has_phenomena: bool = False,
    wind_kt: Optional[float] = None,
) -> dict:
    """Estimate extra airport heating when live METAR has already caught models early."""
    if current_temp is None or model_avg is None or hours_to_peak is None:
        return {"candidate": None, "bonus": 0.0, "label": None}

    hours_to_peak = max(0.0, float(hours_to_peak))
    if hours_to_peak < 2.0:
        return {"candidate": None, "bonus": 0.0, "label": None}

    current_temp = float(current_temp)
    day_max = current_temp if day_max is None else max(float(day_max), current_temp)
    model_avg = float(model_avg)

    # Trigger only when the airport observation is already near the model ceiling.
    if day_max < model_avg - 0.9:
        return {"candidate": None, "bonus": 0.0, "label": None}

    cloud_cover = None if cloud_cover is None else float(cloud_cover)
    cloud_low = None if cloud_low is None else float(cloud_low)
    shortwave_radiation = None if shortwave_radiation is None else float(shortwave_radiation)
    precip = 0.0 if precip is None else float(precip)
    wind_kt = None if wind_kt is None else float(wind_kt)

    if has_phenomena or precip >= 0.2:
        return {"candidate": None, "bonus": 0.0, "label": None}
    if cloud_low is not None and cloud_low >= 55:
        return {"candidate": None, "bonus": 0.0, "label": None}

    clear_by_cloud = cloud_cover is not None and cloud_cover <= 35
    clear_by_radiation = shortwave_radiation is not None and shortwave_radiation >= 420
    if not (clear_by_cloud or clear_by_radiation):
        return {"candidate": None, "bonus": 0.0, "label": None}

    rate = 0.65
    if shortwave_radiation is not None:
        if shortwave_radiation >= 650:
            rate += 0.30
        elif shortwave_radiation >= 500:
            rate += 0.18
    if cloud_cover is not None and cloud_cover <= 15:
        rate += 0.15
    if current_temp < 10 and hours_to_peak >= 2.5:
        rate += 0.20
    if wind_kt is not None and wind_kt >= 18:
        rate -= 0.20

    rate = max(0.45, rate)
    bonus = min(hours_to_peak * rate, 3.8)
    if current_temp < 10 and hours_to_peak >= 3.0:
        bonus = max(bonus, min(3.5, hours_to_peak * 0.85))

    candidate = day_max + bonus
    label = (
        f"аэропорт уже у модельного потолка, до пика ещё {hours_to_peak:.1f}ч; "
        f"ясное/радиационное окно даёт потенциал добора ~+{bonus:.1f}°C"
    )
    return {"candidate": round(candidate, 1), "bonus": round(bonus, 1), "label": label}


def _parse_history_clock_minutes(value) -> Optional[int]:
    if value is None:
        return None

    if isinstance(value, (int, float)):
        total_minutes = int(round(float(value)))
        if total_minutes >= 24 * 60:
            total_minutes %= 24 * 60
        return total_minutes

    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    parts = raw.split(":")
    if len(parts) < 2:
        return None

    try:
        hour = int(parts[0]) % 24
        minute = int(parts[1]) % 60
    except ValueError:
        return None

    return hour * 60 + minute


def _history_elapsed_hours(start_mark, end_mark, points_count: int) -> float:
    start_min = _parse_history_clock_minutes(start_mark)
    end_min = _parse_history_clock_minutes(end_mark)

    if start_min is None or end_min is None:
        return max((points_count - 1) / 60.0, 1.0 / 60.0)

    elapsed_minutes = end_min - start_min
    if elapsed_minutes <= 0:
        elapsed_minutes += 24 * 60

    if elapsed_minutes <= 0:
        return max((points_count - 1) / 60.0, 1.0 / 60.0)

    return max(elapsed_minutes / 60.0, 1.0 / 60.0)


def compute_recent_temp_trend(temp_history, window_points: int = 15) -> Optional[float]:
    if not temp_history:
        return None

    recent = [entry for entry in temp_history[-window_points:] if len(entry) >= 2 and entry[1] is not None]
    if len(recent) < 2:
        return None

    delta = float(recent[-1][1]) - float(recent[0][1])
    hours = _history_elapsed_hours(recent[0][0], recent[-1][0], len(recent))
    return delta / hours


def compute_intraday_growth_bias(
    temp_history,
    hours_to_peak: Optional[float],
    current_temp: Optional[float] = None,
    day_max: Optional[float] = None,
) -> dict:
    trend_rate = compute_recent_temp_trend(temp_history, window_points=12)
    if trend_rate is None:
        return {
            "bias": 0.0,
            "trend_rate": None,
            "label": None,
        }

    hours_to_peak = 999.0 if hours_to_peak is None else max(0.0, float(hours_to_peak))
    current_temp = None if current_temp is None else float(current_temp)
    day_max = None if day_max is None else float(day_max)

    gap_to_day_max = None
    if current_temp is not None and day_max is not None:
        gap_to_day_max = max(0.0, day_max - current_temp)

    bias = 0.0
    label = None

    if hours_to_peak <= 0:
        label = "пик уже позади, добор сверху почти не ждём"
    elif trend_rate <= -0.6:
        bias = -0.9 if hours_to_peak <= 1.5 else -0.6
        label = f"температура уже падает ({trend_rate:+.1f}°C/ч), запас на добор быстро сгорает"
    elif trend_rate <= -0.2:
        bias = -0.5 if hours_to_peak <= 2.0 else -0.3
        label = f"рост затухает, сейчас уже видно охлаждение ({trend_rate:+.1f}°C/ч)"
    elif trend_rate < 0.2:
        if hours_to_peak <= 2.0:
            bias = -0.3
            label = f"прогрев почти остановился ({trend_rate:+.1f}°C/ч), сильный добор маловероятен"
        else:
            label = f"рост пока вялый ({trend_rate:+.1f}°C/ч), день идёт осторожно"
    elif trend_rate >= 1.2:
        bias = 0.6 if hours_to_peak >= 1.0 else 0.3
        label = f"прогрев очень быстрый ({trend_rate:+.1f}°C/ч), день может добрать выше базовой модели"
    elif trend_rate >= 0.6:
        bias = 0.3 if hours_to_peak >= 1.0 else 0.1
        label = f"прогрев идёт уверенно ({trend_rate:+.1f}°C/ч), запас на добор ещё есть"
    else:
        label = f"прогрев умеренный ({trend_rate:+.1f}°C/ч), идём близко к базовому сценарию"

    if gap_to_day_max is not None and gap_to_day_max < 0.3 and bias > 0:
        bias = min(bias, 0.1)
        label = f"текущая температура уже почти у дневного максимума, крупный добор сверху вряд ли появится"

    return {
        "bias": round(bias, 2),
        "trend_rate": trend_rate,
        "label": label,
    }


def assess_peak_lock(
    day_max: Optional[float],
    current_temp: Optional[float],
    hours_to_peak: Optional[float],
    past_peak: bool,
    temp_history,
) -> Tuple[bool, Optional[str], Optional[float]]:
    if day_max is None or current_temp is None:
        return False, None, compute_recent_temp_trend(temp_history)

    trend_rate = compute_recent_temp_trend(temp_history)
    drop_from_max = float(day_max) - float(current_temp)
    hours_to_peak = 999.0 if hours_to_peak is None else float(hours_to_peak)

    cooling_now = trend_rate is not None and trend_rate <= -0.2
    clear_drop = drop_from_max >= 0.5
    strong_drop = drop_from_max >= 0.8

    if past_peak and (clear_drop and cooling_now or strong_drop):
        reason = (
            f"после расчётного пика T уже ниже дневного MAX на {drop_from_max:.1f}°C"
            f"{'' if trend_rate is None else f', тренд {trend_rate:+.1f}°C/ч'}"
        )
        return True, reason, trend_rate

    if hours_to_peak <= 0.75 and clear_drop and cooling_now:
        reason = (
            f"до расчётного пика < 45 мин, но T уже ниже дневного MAX на {drop_from_max:.1f}°C"
            f" и охлаждается ({trend_rate:+.1f}°C/ч)"
        )
        return True, reason, trend_rate

    if hours_to_peak <= 0.25 and strong_drop:
        reason = f"до пика считанные минуты, а текущая T ниже day_max на {drop_from_max:.1f}°C"
        return True, reason, trend_rate

    return False, None, trend_rate


def choose_predicted_max(
    temp: float,
    day_max,
    taf_tx,
    use_taf_tx: bool,
    total_weather_penalty: float,
    wind_bonus: float,
    past_peak: bool,
    base_max: float,
    temp_growth_sine: Optional[float] = None,
    growth_bias: float = 0.0,
):
    if use_taf_tx:
        return max(temp, taf_tx + total_weather_penalty + wind_bonus)

    if past_peak:
        # После пика уже достигнутый MAX нельзя снижать поздними штрафами.
        return max(temp, day_max if day_max is not None else temp)

    total_adjustment = wind_bonus + total_weather_penalty + float(growth_bias or 0.0)
    candidate_values = [base_max + total_adjustment]
    if temp_growth_sine is not None:
        candidate_values.append(temp_growth_sine + total_adjustment)

    candidate = max(candidate_values)
    floor_values = [temp, candidate]
    if day_max is not None:
        floor_values.append(day_max)
    return max(floor_values)
