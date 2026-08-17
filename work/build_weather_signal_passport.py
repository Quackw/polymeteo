from __future__ import annotations

import csv
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import sys

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from weather_market_bucket import resolution_bucket
from temperature_units import canonical_temperature, market_unit_for_station, to_market_unit


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
POLYMETEO_ROOT = Path(os.environ.get("POLYMETEO_ROOT", "/opt/polymeteo_executor"))
CAL = Path(
    os.environ.get(
        "WEATHER_CALIBRATION_ROOT",
        "/Users/mac/Documents/Codex/2026-06-19/conformal-tail-calibrator",
    )
)

FRESH_PAIR_CSV = CAL / "outputs/fresh_pair_candidates.csv"
SOURCE_REFRESH_MD = CAL / "outputs/source_refresh_status.md"
SCREENSHOT_REGISTER_CSV = ROOT / "outputs/weather_screenshot_intake_register_2026-07-01.csv"
SOURCE_CONFLICTS_MD = ROOT / "outputs/weather_source_conflicts_2026-07-01.md"
DAY_STATE_JSON = Path(os.environ.get("WEATHER_DAY_STATE", POLYMETEO_ROOT / "data/day_state.json"))
DAY_STATE_SHADOW_JSON = ROOT / "outputs/weather_day_state_full_shadow.json"
QUOTE_CACHE_JSON = Path(
    os.environ.get(
        "WEATHER_QUOTE_CACHE",
        POLYMETEO_ROOT / "data/polymarket_connection_quote_cache.json",
    )
)
ADJACENT_SWITCH_CSV = ROOT / "outputs/weather_adjacent_receiver_switch_board.csv"
ADJACENT_SWITCH_MD = ROOT / "outputs/weather_adjacent_receiver_switch_board.md"
SOURCE_LAG_WU_CSV = ROOT / "outputs/weather_source_lag_suspects_wu_web_2026-07-02.csv"
HKO_OFFICIAL_JSON = ROOT / "outputs/hko_official_temperature_latest.json"

RUN_DATE = datetime.now().astimezone().date().isoformat()
OFFICIAL_SOURCE_CACHE_JSON = ROOT / f"outputs/polymarket_official_source_cache_{RUN_DATE}.json"
OFFICIAL_SOURCE_AUDIT_CSV = ROOT / f"outputs/polymarket_official_source_check_{RUN_DATE}.csv"
WEATHER_ENTRY_SHORTLIST_CSV = ROOT / f"outputs/weather_core_entry_shortlist_{RUN_DATE}.csv"
WEATHER_ENTRY_BRIEF_MD = ROOT / f"outputs/weather_core_entry_shortlist_{RUN_DATE}.md"
WEATHER_OPERATOR_PRINCIPLE_MD = ROOT / f"outputs/weather_operator_principle_{RUN_DATE}.md"
OUT_CSV = ROOT / f"outputs/weather_signal_passport_{RUN_DATE}.csv"
OUT_MD = ROOT / f"outputs/weather_signal_passport_{RUN_DATE}.md"


def latest_output_file(pattern: str) -> Path | None:
    out = ROOT / "outputs"
    files = sorted(out.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def live_wu_support(qc: dict) -> tuple[bool, str]:
    if not isinstance(qc, dict) or qc.get("wu_present") is not True:
        return (False, "")
    wu_age = num(str(qc.get("wu_age_min", "")))
    if wu_age is None or wu_age > 35:
        return (False, "")
    return (True, str(qc.get("wu_observation_key", "")))


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def global_source_status() -> dict[str, str]:
    text = read_text(SOURCE_REFRESH_MD)
    status = {
        "forecast_status": "unknown",
        "quote_status": "unknown",
        "topology_status": "unknown",
    }
    if "forecast_history | ok" in text:
        status["forecast_status"] = "fresh"
    if "quote_cache | ok" in text:
        status["quote_status"] = "fresh"
    if "quote_topology | ok" in text:
        status["topology_status"] = "fresh"
    return status


def screenshot_lookup() -> dict[tuple[str, str], dict[str, str]]:
    rows = read_csv(SCREENSHOT_REGISTER_CSV)
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        station = row.get("station", "")
        date = row.get("date", "")
        if station and date:
            out[(station, date)] = row
    return out


def day_state_lookup() -> dict[str, dict]:
    current = read_json(DAY_STATE_JSON)
    shadow = read_json(DAY_STATE_SHADOW_JSON)
    if not isinstance(current, dict):
        current = {}
    if not isinstance(shadow, dict):
        shadow = {}
    if len(shadow) >= 40 and len(current) < len(shadow):
        merged = dict(shadow)
        merged.update({str(station).upper(): row for station, row in current.items() if isinstance(row, dict)})
        return merged
    return current


def quote_lookup() -> dict[tuple[str, str], dict[str, str]]:
    data = read_json(QUOTE_CACHE_JSON)
    rows = data.get("rows", []) if isinstance(data, dict) else []
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        station = row.get("icao", "")
        date = row.get("local_date", "")
        if station and date:
            out.setdefault((station, date), row)
    return out


def source_lag_override_lookup() -> dict[tuple[str, str], dict[str, str]]:
    rows = read_csv(latest_output_file("weather_source_lag_suspects_wu_web_*.csv") or SOURCE_LAG_WU_CSV)
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        if row.get("official_verdict") != "source_lag_confirmed":
            continue
        station = row.get("station", "")
        date = row.get("date", "")
        if station and date:
            out[(station, date)] = row
    return out


def event_slug_from_url(url: str) -> str:
    if not url:
        return ""
    return url.rstrip("/").split("/")[-1]


def official_provider(url: str) -> str:
    host = urllib.parse.urlparse(url).netloc.lower()
    if "wunderground.com" in host:
        return "Wunderground"
    if host == "www.weather.gov" or host.endswith(".weather.gov"):
        return "NOAA"
    if "weather.gov.hk" in host:
        return "Hong Kong Observatory"
    return host or "unknown"


def official_station_from_url(url: str, description: str = "") -> str:
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    if query.get("site"):
        return str(query["site"][0]).upper()
    if "weather.gov.hk" in parsed.netloc.lower() and "hong kong observatory" in description.lower():
        return "HKO"
    path = parsed.path.strip("/")
    if not path:
        return ""
    return path.split("/")[-1].upper()


def resolution_url_from_description(description: str) -> str:
    urls = re.findall(r"https?://[^\s)]+", description)
    if not urls:
        return ""
    return urls[0].rstrip(".,")


def source_rule_from_description(description: str) -> str:
    text = " ".join(description.lower().split())
    checks = {
        "highest_temperature": "highest temperature recorded" in text
        or "highest reading under" in text
        or "absolute daily max" in text,
        "all_times_on_day": "all times on this day" in text
        or "the specified date" in text
        or "on this day" in text,
        "precision": "whole degrees" in text or "one decimal place" in text,
        "next_day_datapoint": "first data point for the following date" in text
        or "first datapoint for the following date" in text
        or "data for this date has been published" in text,
    }
    if all(checks.values()):
        if "one decimal place" in text:
            return "highest_temp_one_decimal_after_publication"
        return "highest_temp_whole_degree_after_next_day_datapoint"
    missing = [name for name, ok in checks.items() if not ok]
    return "incomplete_rule:" + ",".join(missing)


def fetch_official_event(slug: str) -> dict[str, str]:
    if not slug:
        return {"fetch_status": "missing_slug"}
    url = "https://gamma-api.polymarket.com/events?" + urllib.parse.urlencode({"slug": slug})
    request = urllib.request.Request(url, headers={"User-Agent": "weather-signal-passport/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"fetch_status": "fetch_failed", "fetch_error": str(exc)}

    if not data:
        return {"fetch_status": "event_not_found"}

    event = data[0]
    markets = event.get("markets") or []
    first_market = markets[0] if markets and isinstance(markets[0], dict) else {}
    description = event.get("description") or first_market.get("description") or ""
    resolution_source = (
        event.get("resolutionSource")
        or first_market.get("resolutionSource")
        or resolution_url_from_description(description)
        or ""
    )
    provider = official_provider(resolution_source)
    station = official_station_from_url(resolution_source, description)
    rule = source_rule_from_description(description)
    source_present_in_description = resolution_source in description if resolution_source else False

    return {
        "fetch_status": "ok",
        "checked_at_utc": now_utc(),
        "event_slug": slug,
        "event_title": str(event.get("title", "")),
        "resolution_source": resolution_source,
        "provider": provider,
        "official_station": station,
        "resolution_rule": rule,
        "source_present_in_description": "yes" if source_present_in_description else "no",
        "event_end_utc": str(event.get("endDate", "")),
    }


def official_source_lookup(quotes: dict[tuple[str, str], dict[str, str]]) -> dict[str, dict[str, str]]:
    cache_path = OFFICIAL_SOURCE_CACHE_JSON
    if not cache_path.exists():
        cache_path = latest_output_file("polymarket_official_source_cache_*.json") or OFFICIAL_SOURCE_CACHE_JSON
    cache = read_json(cache_path)
    if not isinstance(cache, dict):
        cache = {}

    slugs = sorted({event_slug_from_url(row.get("event_url", "")) for row in quotes.values() if row.get("event_url")})
    changed = False
    for slug in slugs:
        cached = cache.get(slug)
        if (
            isinstance(cached, dict)
            and cached.get("fetch_status") == "ok"
            and cached.get("provider") != "unknown"
        ):
            continue
        cache[slug] = fetch_official_event(slug)
        changed = True

    if changed or not OFFICIAL_SOURCE_CACHE_JSON.exists():
        OFFICIAL_SOURCE_CACHE_JSON.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
    return cache


def official_source_status(station: str, source: dict[str, str]) -> tuple[str, str]:
    if not source:
        return ("missing_official_source", "нет данных правил Polymarket")
    if source.get("fetch_status") != "ok":
        return ("official_source_fetch_failed", source.get("fetch_error", "не удалось получить правила"))
    if source.get("provider") not in {"Wunderground", "NOAA", "Hong Kong Observatory"}:
        return ("official_source_unknown_provider", "источник не распознан")
    if not source.get("resolution_source"):
        return ("missing_resolution_source", "нет ссылки resolution source")
    if source.get("resolution_rule", "").startswith("incomplete_rule"):
        return ("official_rule_incomplete", "текст правил неполный")

    official_station = source.get("official_station", "")
    if official_station and station and official_station != station:
        return ("official_station_mismatch", f"Polymarket={official_station}, наша станция={station}")
    return ("confirmed", "источник и правило исхода подтверждены")


def conflict_lookup() -> set[tuple[str, str]]:
    conflicts: set[tuple[str, str]] = set()
    text = read_text(SOURCE_CONFLICTS_MD)
    for station in re.findall(r"/ ([A-Z0-9]{3,4}) / July 1", text):
        conflicts.add((station, "2026-07-01"))
    for station in re.findall(r"`([A-Z0-9]{3,4})`", text):
        if "July 1" in text:
            conflicts.add((station, "2026-07-01"))
    return conflicts


def contract_sort_key(contract: str) -> tuple[int, float | str]:
    match = re.search(r"-?\d+(?:\.\d+)?", contract or "")
    if match:
        return (0, float(match.group(0)))
    return (1, contract or "")


def contract_bucket_value(contract: str) -> float | None:
    match = re.search(r"-?\d+(?:\.\d+)?", contract or "")
    if not match:
        return None
    return float(match.group(0))


def contract_shape(contract: str) -> str:
    text = contract or ""
    if "≤" in text or "below" in text.lower():
        return "lower_tail"
    if "≥" in text or "higher" in text.lower():
        return "upper_tail"
    return "exact_bucket"


def alignment_status(forecast: float | None, observed: float | None) -> tuple[str, str]:
    if forecast is None or observed is None:
        return ("unknown", "нет полной пары forecast/observed")
    gap = abs(forecast - observed)
    if gap <= 0.5:
        return ("strong", "прогноз и факт почти совпадают")
    if gap <= 1.0:
        return ("aligned", "прогноз и факт рядом")
    if gap <= 2.0:
        return ("watch", "есть расхождение, нужна осторожность")
    return ("conflict", "прогноз и факт далеко друг от друга")


def pick_representative(rows: list[dict[str, str]]) -> dict[str, str]:
    return sorted(
        rows,
        key=lambda r: (
            r.get("market_timing_status") != "open_window",
            r.get("action") == "block",
            num(r.get("edge")) is None,
            -(num(r.get("edge")) or -999.0),
            contract_sort_key(r.get("contract", "")),
        ),
    )[0]


def day_core_snapshot(state: dict) -> dict[str, str]:
    info = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), dict) else {}
    qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
    reliability = (
        state.get("last_source_reliability_info")
        if isinstance(state.get("last_source_reliability_info"), dict)
        else {}
    )
    return {
        "weather_core_state": str(info.get("state", "")),
        "temperature_phase": str(info.get("temperature_phase", "")),
        "time_of_day_phase": str(info.get("time_of_day_phase", "")),
        "remaining_gain_c": str(info.get("remaining_gain", "")),
        "hours_to_peak": str(info.get("hours_to_peak", "")),
        "heating_bias": str(info.get("trading_bias", "")),
        "weather_core_confidence": str(info.get("confidence", "")),
        "source_quality_grade": str(qc.get("source_quality_grade", "")),
        "source_quality_reason": str(qc.get("source_quality_reason", "")),
        "observation_trust_score": str(qc.get("observation_trust_score", "")),
        "reliability_bucket": str(reliability.get("reliability_bucket", "")),
        "reliability_score": str(reliability.get("reliability_score", "")),
    }


def weather_core_direction(core: dict[str, str]) -> tuple[str, str]:
    state = core.get("weather_core_state", "")
    phase = core.get("temperature_phase", "")
    bias = core.get("heating_bias", "")
    remaining = num(core.get("remaining_gain_c")) or 0.0

    if state == "PEAK_LOCKED" or phase == "closing_day":
        return ("peak_locked", "день почти выбрал максимум")
    if state == "STALLING" or bias == "avoid_upper_tail":
        if remaining <= 0.8:
            return ("stalling_avoid_upper", "прогрев слабый, верхние хвосты опасны")
        return ("stalling_watch", "день замедляется, нужен осторожный добор")
    if state == "BUILDING":
        if remaining >= 1.0:
            return ("heating_active", "день ещё строится, прогрев возможен")
        return ("building_small_gain", "день строится, но запас прогрева небольшой")
    return ("unknown", "ядро дня не дало ясного состояния")


def price_has_room(sample: dict[str, str]) -> tuple[str, str]:
    market_p = num(sample.get("market_p"))
    calibrated_low = num(sample.get("calibrated_low"))
    edge = num(sample.get("edge"))
    risk_notes = sample.get("risk_notes", "")
    action = sample.get("action", "")
    status = sample.get("status", "")

    if market_p is None or calibrated_low is None or edge is None:
        return ("unknown", "нет полной пары цена/модель")
    if status == "degraded":
        return ("watch", "модельная строка degraded")
    if action == "block":
        return ("blocked", risk_notes or "строка заблокирована upstream")
    if risk_notes in {"late_local_day", "after_market_end"}:
        return ("blocked", risk_notes)
    if risk_notes == "dust_price" and market_p <= 0.001:
        if calibrated_low >= 0.08 and edge >= 0.08:
            return ("yes", "пыльная цена годится только для paper/book-check")
        return ("watch", "цена пыльная, но модельного запаса мало")
    if risk_notes in {"observed_max_already_kills_contract", "calibration_blocked"}:
        return ("blocked", risk_notes)
    if market_p > 0.35:
        return ("caught_up", "рынок уже дорогой")
    if edge < 0.08:
        return ("thin", "запас против рынка маленький")
    if market_p <= 0.02 and calibrated_low >= 0.08:
        return ("yes", "дешёвый рынок, модель даёт запас")
    if market_p <= calibrated_low * 0.65:
        return ("yes", "рынок ещё не догнал модельный нижний край")
    if edge >= 0.12 and market_p <= 0.08:
        return ("yes", "запас есть, цена ещё не догнала")
    return ("watch", "запас есть, но цена уже не подарочная")


def weather_entry_lane(
    sample: dict[str, str],
    core_direction: str,
    forecast: float | None,
    observed: float | None,
) -> tuple[str, str]:
    shape = contract_shape(sample.get("contract", ""))
    bucket = contract_bucket_value(sample.get("contract", ""))
    observed_guard = sample.get("observed_guard", "")
    near_weather = False
    if bucket is not None:
        near_forecast = forecast is not None and abs(bucket - forecast) <= 1.0
        near_observed = observed is not None and abs(bucket - observed) <= 1.0
        ceiling_above_weather = shape == "lower_tail" and forecast is not None and bucket >= forecast + 1.0
        near_weather = near_forecast or near_observed or ceiling_above_weather

    if core_direction == "peak_locked":
        if observed_guard in {"observed_inside_bucket_so_far", "observed_compatible"} or near_weather:
            return ("receiver_yes_or_hold", "пик почти выбран, интересен текущий bucket")
        return ("dying_level_no", "пик почти выбран, дальний уровень умирает")
    if core_direction == "stalling_avoid_upper":
        if shape == "upper_tail":
            return ("avoid_upper_yes", "верхний хвост против замедления")
        if observed_guard in {"observed_inside_bucket_so_far", "observed_compatible"} or near_weather:
            return ("catchup_yes", "рынок может догонять фактический bucket")
        return ("dying_level_no", "прогрев слабый, дальний уровень под NO")
    if core_direction in {"heating_active", "building_small_gain"}:
        if shape == "lower_tail" and not near_weather:
            return ("avoid_low_tail_yes", "день ещё греется, низкий хвост опасен")
        return ("catchup_yes", "день ещё живой, можно искать догоняющий YES")
    return ("watch", "нет ясного погодного режима")


def row_for_exact_bucket(rows: list[dict[str, str]], bucket: int) -> dict[str, str]:
    for row in rows:
        if contract_shape(row.get("contract", "")) != "exact_bucket":
            continue
        value = contract_bucket_value(row.get("contract", ""))
        if value is not None and int(round(value)) == bucket:
            return row
    return {}


def price_text(value: float | None) -> str:
    if value is None:
        return ""
    return f"{value:.4f}".rstrip("0").rstrip(".")


def adjacent_switch_signal(
    station_rows: list[dict[str, str]],
    station: str,
    resolution_rule: str,
    forecast: float | None,
    observed: float | None,
    observed_freshness: str,
    official_status: str,
    conflict: bool,
    alignment: str,
    core_direction: str,
    core: dict[str, str],
    market_timing_status: str,
) -> dict[str, str]:
    if observed is None:
        return {"adjacent_switch_status": "none", "adjacent_switch_reason": "нет observed"}

    remaining_gain = num(core.get("remaining_gain_c"))
    weather_locked = core_direction == "peak_locked" or (
        core_direction == "stalling_avoid_upper" and remaining_gain is not None and remaining_gain <= 1.0
    ) or (
        market_timing_status == "near_market_end" and alignment in {"strong", "aligned"}
    )
    if not weather_locked:
        return {
            "adjacent_switch_status": "not_ready",
            "adjacent_switch_reason": "день ещё не закрыл прогрев",
        }

    receiver_bucket = resolution_bucket(observed, station=station, resolution_rule=resolution_rule)
    if receiver_bucket is None:
        return {"adjacent_switch_status": "none", "adjacent_switch_reason": "нет settlement bucket"}
    if forecast is not None and forecast >= observed + 1.25:
        return {
            "adjacent_switch_status": "not_ready",
            "receiver_bucket": str(receiver_bucket),
            "adjacent_switch_reason": "прогноз ещё допускает переход выше",
        }

    dying_bucket = receiver_bucket - 1
    receiver_row = row_for_exact_bucket(station_rows, receiver_bucket)
    dying_row = row_for_exact_bucket(station_rows, dying_bucket)
    receiver_yes = num(receiver_row.get("market_p"))
    dying_yes = num(dying_row.get("market_p"))
    dying_no = None if dying_yes is None else 1.0 - dying_yes

    base = {
        "receiver_bucket": str(receiver_bucket),
        "receiver_yes_price": price_text(receiver_yes),
        "dying_neighbor_bucket": str(dying_bucket),
        "dying_neighbor_yes_price": price_text(dying_yes),
        "dying_neighbor_no_price": price_text(dying_no),
        "adjacent_switch_side": "YES_receiver_AND_NO_lower_neighbor",
    }

    if not receiver_row or not dying_row:
        return {
            **base,
            "adjacent_switch_status": "no_price_pair",
            "adjacent_switch_reason": "нет цен соседней пары",
        }

    if receiver_yes is None or dying_yes is None or dying_no is None:
        return {
            **base,
            "adjacent_switch_status": "no_price_pair",
            "adjacent_switch_reason": "неполная цена receiver/dying neighbor",
        }

    if receiver_yes >= 0.90 and dying_yes <= 0.03:
        return {
            **base,
            "adjacent_switch_status": "missed_locked",
            "adjacent_switch_reason": "рынок уже догнал погоду",
        }

    if (
        conflict
        or official_status != "confirmed"
        or observed_freshness not in {"fresh", "source_lag_override"}
        or alignment not in {"strong", "aligned"}
    ):
        return {
            **base,
            "adjacent_switch_status": "weather_blocked",
            "adjacent_switch_reason": "сначала нужен чистый погодный допуск",
        }

    if market_timing_status == "after_market_end":
        return {
            **base,
            "adjacent_switch_status": "closed_watch",
            "adjacent_switch_reason": "паттерн виден, но рынок уже после окна",
        }

    if receiver_yes <= 0.85 and dying_yes >= 0.08:
        return {
            **base,
            "adjacent_switch_status": "paper_candidate",
            "adjacent_switch_reason": "погода ведёт к receiver, соседний нижний bucket ещё живёт",
        }

    if receiver_yes <= 0.85:
        return {
            **base,
            "adjacent_switch_status": "receiver_yes_watch",
            "adjacent_switch_reason": "receiver ещё не 90%, но нижний сосед уже почти умер",
        }

    if dying_yes >= 0.08:
        return {
            **base,
            "adjacent_switch_status": "dying_neighbor_no_watch",
            "adjacent_switch_reason": "нижний сосед ещё живёт, но receiver уже дорогой",
        }

    return {
        **base,
        "adjacent_switch_status": "watch_price",
        "adjacent_switch_reason": "погода понятна, но цена уже почти без подарка",
    }


def full_entry_decision(
    sample: dict[str, str],
    base_entry_status: str,
    alignment: str,
    observed_freshness: str,
    official_status: str,
    conflict: bool,
    core_direction: str,
) -> tuple[str, str, str, str]:
    price_status, price_reason = price_has_room(sample)
    lane, lane_reason = weather_entry_lane(
        sample,
        core_direction,
        num(sample.get("forecast_c")),
        num(sample.get("observed_max_c")),
    )

    if base_entry_status.startswith("blocked") or base_entry_status.startswith("paper_only"):
        return ("not_allowed", lane, price_status, "сначала чинится базовый погодный допуск")
    if conflict or official_status != "confirmed" or observed_freshness not in {"fresh", "source_lag_override"}:
        return ("not_allowed", lane, price_status, "нет полного погодного допуска")
    if alignment not in {"strong", "aligned"}:
        return ("watch_only", lane, price_status, "forecast/fact ещё не дают чистого направления")
    if lane.startswith("avoid_"):
        return ("watch_only", lane, price_status, lane_reason)
    if price_status != "yes":
        return ("watch_only", lane, price_status, price_reason)
    return ("paper_entry_candidate", lane, price_status, f"{lane_reason}; {price_reason}")


def build_passport() -> list[dict[str, str]]:
    source_status = global_source_status()
    screenshots = screenshot_lookup()
    conflicts = conflict_lookup()
    day_states = day_state_lookup()
    quotes = quote_lookup()
    source_lag_overrides = source_lag_override_lookup()
    official_sources = official_source_lookup(quotes)
    hko_official = read_json(HKO_OFFICIAL_JSON)
    rows = read_csv(FRESH_PAIR_CSV)

    grouped: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        station = row.get("station", "")
        date = row.get("date", "")
        if station and date:
            grouped[(station, date)].append(row)

    passports: list[dict[str, str]] = []
    for (station, date), station_rows in sorted(grouped.items()):
        sample = pick_representative(station_rows)
        effective_sample = dict(sample)
        forecast = num(sample.get("forecast_c"))
        observed = num(sample.get("observed_max_c"))
        screenshot = screenshots.get((station, date), {})
        state = day_states.get(station, {})
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
        quote = quotes.get((station, date), {})
        core = day_core_snapshot(state)
        wu_support, wu_observation_key = live_wu_support(qc)
        if wu_support and core.get("source_quality_grade") == "D":
            core["source_quality_grade"] = "C"
            core["source_quality_reason"] = "WU live support is fresh; METAR stale guard downgraded to manual watch"
        core_direction, core_reason = weather_core_direction(core)
        source_lag_override = source_lag_overrides.get((station, date), {})
        source_lag_status = "none"
        source_lag_reason = ""
        source_lag_original_observed = sample.get("observed_max_c", "")
        source_lag_official_max = ""
        source_lag_official_bucket = ""
        source_lag_first_max_utc = ""
        market_temperature_unit = market_unit_for_station(station)
        source_lag_official_native_value = ""
        source_lag_official_native_unit = ""
        hko_official_override = False
        hko_context: dict[str, Any] = {}
        if source_lag_override:
            typed_official = canonical_temperature(
                source_lag_override.get("wu_max", ""),
                station=station,
                source_unit=source_lag_override.get("wu_unit") or market_temperature_unit,
                market_unit=market_temperature_unit,
            )
            source_lag_official_native_value = typed_official["native_value"] if typed_official["native_value"] is not None else ""
            source_lag_official_native_unit = typed_official["native_unit"]
            source_lag_official_max = typed_official["value_c"] if typed_official["value_c"] is not None else ""
            source_lag_official_bucket = source_lag_override.get("wu_bucket", "")
            source_lag_first_max_utc = source_lag_override.get("wu_first_max_utc", "")
            official_observed = num(source_lag_official_max)
            if official_observed is not None:
                observed = official_observed
                effective_sample["observed_max_c"] = source_lag_official_max
                source_lag_status = "source_lag_override"
                source_lag_reason = source_lag_override.get(
                    "official_reason",
                    "официальный WU historical обновил максимум раньше live-базы",
                )
                core["weather_core_state"] = "PEAK_LOCKED"
                core["temperature_phase"] = "closing_day"
                core["remaining_gain_c"] = "0"
                core["heating_bias"] = "settlement_source_override"
                core_direction = "peak_locked"
                core_reason = "официальный WU historical уже подтвердил итоговый bucket"

        if (
            station == "HKO"
            and hko_official.get("date") == date
            and hko_official.get("settlement_source_status") in {"verified_live_provisional", "verified_final"}
        ):
            official_observed = num(str(hko_official.get("daily_max_c", "")))
            official_age = num(str(hko_official.get("age_minutes", "")))
            if official_observed is not None and (
                hko_official.get("settlement_source_status") == "verified_final"
                or (official_age is not None and official_age <= 35)
            ):
                observed = official_observed
                effective_sample["observed_max_c"] = str(official_observed)
                hko_official_override = True
                source_lag_status = "hko_official_live_override"
                source_lag_reason = "оперативный максимум официальной станции HKO заменил аэропортовый VHHH proxy"
                source_lag_original_observed = sample.get("observed_max_c", "")
                source_lag_official_max = str(official_observed)
                source_lag_official_bucket = str(hko_official.get("market_bucket", ""))
                source_lag_first_max_utc = str(hko_official.get("observed_at_utc", ""))
                core["source_quality_grade"] = "A"
                core["source_quality_reason"] = "official Hong Kong Observatory live maximum"

        if station == "HKO" and hko_official.get("date") == date:
            aviation = hko_official.get("aviation_context")
            rainfall = hko_official.get("official_rainfall")
            current_weather = hko_official.get("official_current_weather")
            aviation = aviation if isinstance(aviation, dict) else {}
            rainfall = rainfall if isinstance(rainfall, dict) else {}
            current_weather = current_weather if isinstance(current_weather, dict) else {}
            hko_current = num(str(hko_official.get("current_temp_c", "")))
            vhhh_current = num(str(aviation.get("temp_c", "")))
            hko_context = {
                "hko_official_current_temp_c": hko_current if hko_current is not None else "",
                "hko_official_max_c": hko_official.get("daily_max_c", ""),
                "hko_official_humidity_pct": hko_official.get("relative_humidity_pct", ""),
                "hko_official_rain_last_hour_mm": rainfall.get("rainfall_last_hour_mm", ""),
                "hko_thunderstorm_warning": current_weather.get("thunderstorm_warning", ""),
                "vhhh_context_temp_c": vhhh_current if vhhh_current is not None else "",
                "vhhh_context_visibility": aviation.get("visibility", ""),
                "vhhh_context_phenomena": aviation.get("phenomena", ""),
                "hko_vhhh_temp_delta_c": (
                    round(hko_current - vhhh_current, 2)
                    if hko_current is not None and vhhh_current is not None else ""
                ),
                "hko_context_role": aviation.get("role", ""),
            }

        alignment, alignment_reason = alignment_status(forecast, observed)

        conflict = (station, date) in conflicts or screenshot.get("weather_check_status") == "source_conflict"
        state_date = state.get("date", "")
        metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
        observed_source = str(metar.get("source", ""))
        observed_time_utc = str(metar.get("obs_dt", ""))
        day_max_time_local = str(state.get("day_max_time_local", ""))

        if source_lag_status == "source_lag_override":
            observed_age = "official_wu_historical"
            observed_freshness = "source_lag_override"
            observed_source = "WU historical override"
            observed_time_utc = source_lag_first_max_utc
            day_max_time_local = source_lag_first_max_utc
        elif hko_official_override:
            observed_age = str(hko_official.get("age_minutes", ""))
            observed_freshness = "fresh"
            observed_source = "Hong Kong Observatory Regional Weather official live"
            observed_time_utc = str(hko_official.get("observed_at_utc", ""))
            day_max_time_local = observed_time_utc
        elif state_date == date and metar.get("obs_age_min") is not None and (
            (num(str(metar.get("obs_age_min"))) or 999) <= 35 or not wu_support
        ):
            observed_age = str(metar.get("obs_age_min"))
            observed_freshness = "fresh" if (num(observed_age) or 999) <= 35 else "stale"
        elif state_date == date and wu_support:
            observed_age = str(qc.get("wu_age_min", ""))
            observed_freshness = "fresh"
            observed_source = "WU live support"
            observed_time_utc = wu_observation_key
        elif state_date == date:
            observed_age = "missing_for_current_day"
            observed_freshness = "missing"
        else:
            observed_age = "not_live_day"
            observed_freshness = "historical_or_closed"

        official_source_url = quote.get("event_url", sample.get("event_url", ""))
        official_event_slug = event_slug_from_url(official_source_url)
        official_source = official_sources.get(official_event_slug, {})
        official_status, official_status_reason = official_source_status(station, official_source)

        if conflict:
            entry_status = "blocked_source_conflict"
            entry_reason = "источники спорят"
        elif official_status == "official_station_mismatch":
            entry_status = "blocked_official_station_mismatch"
            entry_reason = official_status_reason
        elif observed_freshness in {"missing", "historical_or_closed"} and sample.get("market_timing_status") == "open_window":
            entry_status = "paper_only_missing_live_observed"
            entry_reason = "нет свежего live-факта для открытого рынка"
        elif observed_freshness == "stale":
            entry_status = "paper_only_stale_observed"
            entry_reason = "факт температуры старше допустимого окна"
        elif observed_freshness == "source_lag_override" and official_status == "confirmed":
            entry_status = "paper_candidate"
            entry_reason = "официальный WU historical заменил отставший live-факт"
        elif official_status != "confirmed":
            entry_status = "paper_only_official_source_needed"
            entry_reason = official_status_reason
        elif sample.get("market_timing_status") == "after_market_end":
            entry_status = "blocked_after_market_end"
            entry_reason = "рынок уже после дедлайна"
        elif alignment in {"strong", "aligned"} and sample.get("market_timing_status") == "open_window":
            entry_status = "paper_candidate"
            entry_reason = "погода рядом, но сначала paper"
        else:
            entry_status = "watch_only"
            entry_reason = alignment_reason

        full_entry_status, strategy_lane, price_status, full_entry_reason = full_entry_decision(
            sample=effective_sample,
            base_entry_status=entry_status,
            alignment=alignment,
            observed_freshness=observed_freshness,
            official_status=official_status,
            conflict=conflict,
            core_direction=core_direction,
        )
        adjacent_switch = adjacent_switch_signal(
            station_rows=station_rows,
            station=station,
            resolution_rule=official_source.get("resolution_rule", ""),
            forecast=forecast,
            observed=observed,
            observed_freshness=observed_freshness,
            official_status=official_status,
            conflict=conflict,
            alignment=alignment,
            core_direction=core_direction,
            core=core,
            market_timing_status=sample.get("market_timing_status", ""),
        )

        passports.append(
            {
                "station": station,
                "city": sample.get("city", ""),
                "date": date,
                "forecast_c": sample.get("forecast_c", ""),
                "observed_max_c": effective_sample.get("observed_max_c", ""),
                "market_temperature_unit": market_temperature_unit,
                "observed_max_market_unit": to_market_unit(effective_sample.get("observed_max_c"), market_temperature_unit),
                "source_lag_override_status": source_lag_status,
                "source_lag_override_reason": source_lag_reason,
                "source_lag_original_observed_max_c": source_lag_original_observed,
                "source_lag_official_max_c": source_lag_official_max,
                "source_lag_official_native_value": source_lag_official_native_value,
                "source_lag_official_native_unit": source_lag_official_native_unit,
                "source_lag_official_bucket": source_lag_official_bucket,
                "source_lag_official_first_max_utc": source_lag_first_max_utc,
                **hko_context,
                "observed_age_minutes": observed_age,
                "observed_freshness": observed_freshness,
                "observed_source": observed_source,
                "observed_time_utc": observed_time_utc,
                "day_max_time_local": day_max_time_local,
                "weather_core_state": core["weather_core_state"],
                "temperature_phase": core["temperature_phase"],
                "time_of_day_phase": core["time_of_day_phase"],
                "remaining_gain_c": core["remaining_gain_c"],
                "hours_to_peak": core["hours_to_peak"],
                "heating_bias": core["heating_bias"],
                "weather_core_confidence": core["weather_core_confidence"],
                "weather_core_direction": core_direction,
                "weather_core_reason": core_reason,
                "source_quality_grade": core["source_quality_grade"],
                "observation_trust_score": core["observation_trust_score"],
                "reliability_bucket": core["reliability_bucket"],
                "forecast_status": source_status["forecast_status"],
                "quote_status": source_status["quote_status"],
                "official_source_status": official_status,
                "official_source_reason": official_status_reason,
                "official_provider": official_source.get("provider", ""),
                "official_resolution_station": official_source.get("official_station", ""),
                "official_resolution_source": official_source.get("resolution_source", ""),
                "official_resolution_rule": official_source.get("resolution_rule", ""),
                "official_source_checked_at_utc": official_source.get("checked_at_utc", ""),
                "official_source_url": official_source_url,
                "source_conflict": "yes" if conflict else "no",
                "weather_alignment": alignment,
                "weather_alignment_reason": alignment_reason,
                "market_timing_status": sample.get("market_timing_status", ""),
                "minutes_to_market_end": sample.get("minutes_to_market_end", ""),
                "best_contract_seen": sample.get("contract", ""),
                "best_market_p_seen": sample.get("market_p", ""),
                "best_calibrated_low_seen": sample.get("calibrated_low", ""),
                "best_edge_seen": sample.get("edge", ""),
                "observed_guard": sample.get("observed_guard", ""),
                "upstream_risk_notes": sample.get("risk_notes", ""),
                "market_price_status": price_status,
                "strategy_lane": strategy_lane,
                "adjacent_switch_status": adjacent_switch.get("adjacent_switch_status", ""),
                "adjacent_switch_side": adjacent_switch.get("adjacent_switch_side", ""),
                "receiver_bucket": adjacent_switch.get("receiver_bucket", ""),
                "receiver_yes_price": adjacent_switch.get("receiver_yes_price", ""),
                "dying_neighbor_bucket": adjacent_switch.get("dying_neighbor_bucket", ""),
                "dying_neighbor_yes_price": adjacent_switch.get("dying_neighbor_yes_price", ""),
                "dying_neighbor_no_price": adjacent_switch.get("dying_neighbor_no_price", ""),
                "adjacent_switch_reason": adjacent_switch.get("adjacent_switch_reason", ""),
                "full_entry_status": full_entry_status,
                "full_entry_reason": full_entry_reason,
                "best_action_seen": sample.get("action", ""),
                "screenshot_status": screenshot.get("lesson_status", ""),
                "strategy_bucket": screenshot.get("strategy_bucket", ""),
                "entry_status": entry_status,
                "entry_reason": entry_reason,
            }
        )
    return passports


def write_csv(rows: list[dict[str, str]]) -> None:
    fields = [
        "station",
        "city",
        "date",
        "forecast_c",
        "observed_max_c",
        "market_temperature_unit",
        "observed_max_market_unit",
        "source_lag_override_status",
        "source_lag_override_reason",
        "source_lag_original_observed_max_c",
        "source_lag_official_max_c",
        "source_lag_official_native_value",
        "source_lag_official_native_unit",
        "source_lag_official_bucket",
        "source_lag_official_first_max_utc",
        "hko_official_current_temp_c",
        "hko_official_max_c",
        "hko_official_humidity_pct",
        "hko_official_rain_last_hour_mm",
        "hko_thunderstorm_warning",
        "vhhh_context_temp_c",
        "vhhh_context_visibility",
        "vhhh_context_phenomena",
        "hko_vhhh_temp_delta_c",
        "hko_context_role",
        "observed_age_minutes",
        "observed_freshness",
        "observed_source",
        "observed_time_utc",
        "day_max_time_local",
        "weather_core_state",
        "temperature_phase",
        "time_of_day_phase",
        "remaining_gain_c",
        "hours_to_peak",
        "heating_bias",
        "weather_core_confidence",
        "weather_core_direction",
        "weather_core_reason",
        "source_quality_grade",
        "observation_trust_score",
        "reliability_bucket",
        "forecast_status",
        "quote_status",
        "official_source_status",
        "official_source_reason",
        "official_provider",
        "official_resolution_station",
        "official_resolution_source",
        "official_resolution_rule",
        "official_source_checked_at_utc",
        "official_source_url",
        "source_conflict",
        "weather_alignment",
        "weather_alignment_reason",
        "market_timing_status",
        "minutes_to_market_end",
        "best_contract_seen",
        "best_market_p_seen",
        "best_calibrated_low_seen",
        "best_edge_seen",
        "observed_guard",
        "upstream_risk_notes",
        "market_price_status",
        "strategy_lane",
        "adjacent_switch_status",
        "adjacent_switch_side",
        "receiver_bucket",
        "receiver_yes_price",
        "dying_neighbor_bucket",
        "dying_neighbor_yes_price",
        "dying_neighbor_no_price",
        "adjacent_switch_reason",
        "full_entry_status",
        "full_entry_reason",
        "best_action_seen",
        "screenshot_status",
        "strategy_bucket",
        "entry_status",
        "entry_reason",
    ]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_official_source_audit(rows: list[dict[str, str]]) -> None:
    fields = [
        "station",
        "city",
        "date",
        "official_source_status",
        "official_source_reason",
        "official_provider",
        "official_resolution_station",
        "official_resolution_source",
        "official_resolution_rule",
        "official_source_checked_at_utc",
        "official_source_url",
    ]
    with OFFICIAL_SOURCE_AUDIT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        seen: set[tuple[str, str]] = set()
        for row in rows:
            key = (row["station"], row["date"])
            if key in seen:
                continue
            seen.add(key)
            writer.writerow({field: row.get(field, "") for field in fields})


def write_operator_principle() -> None:
    lines = [
        f"# Weather Operator Principle - {RUN_DATE}",
        "",
        "Главное правило:",
        "",
        "**Погода ведёт решение. Рынок только даёт цену входа.**",
        "",
        "Это не фильтр ради ужесточения. Это порядок мышления:",
        "",
        "1. Сначала official source: по какой станции Polymarket решит исход.",
        "2. Потом live observed: свежий факт температуры и возраст факта.",
        "3. Потом weather core: день строится, замедляется или пик почти выбран.",
        "4. Потом время дня: утро, середина дня, поздний день, closeout.",
        "5. Потом прогрев: есть ли ещё реальный запас роста температуры.",
        "6. Потом рынок: цена ещё отстаёт от погоды или уже всё догнала.",
        "",
        "Если погода не ведёт, входа нет. Если рынок дешёвый, но прогрева нет, это не edge. "
        "Если прогрев есть, но цена уже всё учла, это тоже не edge.",
        "",
        "Режимы:",
        "",
        "- `heating_active`: день ещё живой, ищем догоняющий YES, не берём мёртвый нижний хвост.",
        "- `stalling_avoid_upper`: день замедляется, верхние YES опасны; интересны текущий bucket или NO против умирающего уровня.",
        "- `peak_locked`: максимум почти выбран, верхний добор не трогаем.",
        "- `unknown`: только наблюдение.",
        "",
        "Деньги:",
        "",
        "Даже `paper_entry_candidate` не означает реальный вход. Это только разрешение на бумажную проверку.",
        "",
    ]
    WEATHER_OPERATOR_PRINCIPLE_MD.write_text("\n".join(lines), encoding="utf-8")


def write_entry_shortlist(rows: list[dict[str, str]]) -> None:
    fields = [
        "station",
        "city",
        "date",
        "strategy_lane",
        "full_entry_status",
        "best_contract_seen",
        "best_market_p_seen",
        "best_calibrated_low_seen",
        "best_edge_seen",
        "forecast_c",
        "observed_max_c",
        "source_lag_override_status",
        "source_lag_original_observed_max_c",
        "source_lag_official_max_c",
        "source_lag_official_bucket",
        "observed_age_minutes",
        "weather_core_direction",
        "weather_core_state",
        "temperature_phase",
        "time_of_day_phase",
        "remaining_gain_c",
        "heating_bias",
        "market_price_status",
        "adjacent_switch_status",
        "receiver_bucket",
        "receiver_yes_price",
        "dying_neighbor_bucket",
        "dying_neighbor_yes_price",
        "dying_neighbor_no_price",
        "adjacent_switch_reason",
        "full_entry_reason",
        "official_provider",
        "official_resolution_station",
        "official_source_url",
    ]
    ranked = sorted(
        rows,
        key=lambda r: (
            r["full_entry_status"] != "paper_entry_candidate",
            -(num(r.get("best_edge_seen")) or 0.0),
            num(r.get("best_market_p_seen")) or 999.0,
        ),
    )
    with WEATHER_ENTRY_SHORTLIST_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in ranked:
            writer.writerow({field: row.get(field, "") for field in fields})

    candidates = [r for r in ranked if r["full_entry_status"] == "paper_entry_candidate"]
    watch = [r for r in ranked if r["full_entry_status"] == "watch_only"]
    lines = [
        f"# Weather Core Entry Shortlist - {RUN_DATE}",
        "",
        "## Смысл",
        "",
        "Это список не по рынку, а по погоде: official source, свежий факт, ядро дня, прогрев, потом цена.",
        "",
        f"- paper entry candidates: `{len(candidates)}`",
        f"- watch only после погодного ядра/цены: `{len(watch)}`",
        "",
        "## Paper-кандидаты",
        "",
    ]
    if candidates:
        lines.append("| Город | Bucket | Цена | Low model | Edge | Ядро | Прогрев | Lane | Почему |")
        lines.append("|---|---:|---:|---:|---:|---|---:|---|---|")
        for r in candidates[:20]:
            lines.append(
                "| {city} | {bucket} | {price} | {low} | {edge} | {core} | {gain} | {lane} | {why} |".format(
                    city=r["city"],
                    bucket=r["best_contract_seen"],
                    price=r["best_market_p_seen"],
                    low=r["best_calibrated_low_seen"],
                    edge=r["best_edge_seen"],
                    core=r["weather_core_direction"],
                    gain=r["remaining_gain_c"],
                    lane=r["strategy_lane"],
                    why=r["full_entry_reason"],
                )
            )
    else:
        lines.append("Сейчас чистых paper-кандидатов нет.")

    lines.extend(
        [
            "",
            "## Важные watch-only",
            "",
        ]
    )
    if watch:
        lines.append("| Город | Bucket | Цена | Ядро | Lane | Почему не вход |")
        lines.append("|---|---:|---:|---|---|---|")
        for r in watch[:20]:
            lines.append(
                "| {city} | {bucket} | {price} | {core} | {lane} | {why} |".format(
                    city=r["city"],
                    bucket=r["best_contract_seen"],
                    price=r["best_market_p_seen"],
                    core=r["weather_core_direction"],
                    lane=r["strategy_lane"],
                    why=r["full_entry_reason"],
                )
            )
    else:
        lines.append("Watch-only строк нет.")

    lines.extend(
        [
            "",
            "## Файлы",
            "",
            f"- `{WEATHER_ENTRY_BRIEF_MD}`",
            f"- `{WEATHER_ENTRY_SHORTLIST_CSV}`",
            f"- `{WEATHER_OPERATOR_PRINCIPLE_MD}`",
            "",
        ]
    )
    WEATHER_ENTRY_BRIEF_MD.write_text("\n".join(lines), encoding="utf-8")


def write_md(rows: list[dict[str, str]]) -> None:
    total = len(rows)
    conflicts = sum(1 for r in rows if r["source_conflict"] == "yes")
    missing_age = sum(1 for r in rows if r["observed_age_minutes"] == "not_tracked")
    live_age = sum(1 for r in rows if r["observed_age_minutes"].replace(".", "", 1).isdigit())
    stale_age = sum(1 for r in rows if r["observed_freshness"] == "stale")
    official_confirmed = sum(1 for r in rows if r["official_source_status"] == "confirmed")
    official_mismatch = sum(1 for r in rows if r["official_source_status"] == "official_station_mismatch")
    official_failed = sum(1 for r in rows if r["official_source_status"] not in {"confirmed", "official_station_mismatch"})
    paper_candidates = sum(1 for r in rows if r["entry_status"] == "paper_candidate")
    full_candidates = sum(1 for r in rows if r["full_entry_status"] == "paper_entry_candidate")
    heating_active = sum(1 for r in rows if r["weather_core_direction"] == "heating_active")
    stalling = sum(1 for r in rows if r["weather_core_direction"].startswith("stalling"))
    peak_locked = sum(1 for r in rows if r["weather_core_direction"] == "peak_locked")
    adjacent_candidates = sum(1 for r in rows if r["adjacent_switch_status"] == "paper_candidate")
    adjacent_missed = sum(1 for r in rows if r["adjacent_switch_status"] == "missed_locked")
    open_rows = [r for r in rows if r["market_timing_status"] == "open_window"]
    strong_lessons = [r for r in rows if r["screenshot_status"] in {"strong_lesson", "lesson", "source_conflict"}]

    lines = [
        f"# Weather Signal Passport - {RUN_DATE}",
        "",
        "## Короткий вывод",
        "",
        "Паспорт создан. Он показывает не рынок, а доверие к погодной основе сигнала.",
        "",
        f"- городов/дней в паспорте: `{total}`",
        f"- source conflict: `{conflicts}`",
        f"- с реальным возрастом факта: `{live_age}`",
        f"- stale observed: `{stale_age}`",
        f"- без live-возраста факта: `{missing_age}`",
        f"- official source confirmed: `{official_confirmed}`",
        f"- official station mismatch: `{official_mismatch}`",
        f"- official source failed/unknown: `{official_failed}`",
        f"- погодный paper gate без цены: `{paper_candidates}`",
        f"- paper entry candidates после ядра/прогрева/цены: `{full_candidates}`",
        f"- heating active: `{heating_active}`",
        f"- stalling/watch: `{stalling}`",
        f"- peak locked: `{peak_locked}`",
        f"- adjacent switch paper candidates: `{adjacent_candidates}`",
        f"- adjacent switch уже догнал рынок: `{adjacent_missed}`",
        "",
        "Главный вывод:",
        "",
        "**Зафиксировано: погода ведёт решение, рынок только даёт цену. Новый слой смотрит ядро дня, время, прогрев и только потом проверяет, не догнал ли рынок.**",
        "",
        "## Что уже видно",
        "",
        "- `forecast_status` в паспорте свежий.",
        "- `quote_status` в паспорте свежий.",
        "- `official_source_status` теперь проверяет текст правил Polymarket и resolution source.",
        "- `official_resolution_station` показывает станцию, по которой Polymarket будет решать рынок.",
        "- `observed_age_minutes` теперь подтягивается из `day_state.json`, когда дата совпадает с текущим live-днём.",
        "- `weather_core_direction` показывает: день греется, замедляется или пик почти выбран.",
        "- `adjacent_switch_status` ловит соседний паттерн: правильный receiver + умирающий нижний bucket.",
        "- `full_entry_status` показывает короткий paper-допуск после погоды, ядра, прогрева и цены.",
        "- Если есть `source_conflict=yes` или station mismatch, вход запрещён даже на paper-кандидате.",
        "",
        "## Сильные учебные скрины",
        "",
    ]

    if strong_lessons:
        lines.append("| Город | Станция | Дата | Статус | Стратегия | Вход | Причина |")
        lines.append("|---|---|---|---|---|---|---|")
        for r in strong_lessons:
            lines.append(
                "| {city} | {station} | {date} | {shot} | {strategy} | {entry} | {reason} |".format(
                    city=r["city"],
                    station=r["station"],
                    date=r["date"],
                    shot=r["screenshot_status"] or "-",
                    strategy=r["strategy_bucket"] or "-",
                    entry=r["entry_status"],
                    reason=r["entry_reason"],
                )
            )
    else:
        lines.append("Пока нет связанных скринов.")

    lines.extend(
        [
            "",
            "## Открытые рынки / ближайший фокус",
            "",
        ]
    )

    if open_rows:
        lines.append("| Город | Станция | Forecast | Observed | Core | Gain | Цена | Lane | Итог |")
        lines.append("|---|---|---:|---:|---|---:|---:|---|---|")
        for r in open_rows[:20]:
            lines.append(
                "| {city} | {station} | {forecast} | {observed} | {core} | {gain} | {price} | {lane} | {entry} |".format(
                    city=r["city"],
                    station=r["station"],
                    forecast=r["forecast_c"],
                    observed=r["observed_max_c"],
                    core=r["weather_core_direction"],
                    gain=r["remaining_gain_c"],
                    price=r["best_market_p_seen"],
                    lane=r["strategy_lane"],
                    entry=r["full_entry_status"],
                )
            )
    else:
        lines.append("Открытых строк нет.")

    lines.extend(
        [
            "",
            "## Соседнее переключение",
            "",
        ]
    )
    switch_rows = [
        r for r in rows
        if r["adjacent_switch_status"] not in {"", "none", "not_ready"}
    ]
    if switch_rows:
        lines.append("| Город | Receiver | YES | Умирающий сосед | YES соседа | NO соседа | Статус | Почему |")
        lines.append("|---|---:|---:|---:|---:|---:|---|---|")
        for r in switch_rows[:20]:
            lines.append(
                "| {city} | {rb} | {ry} | {db} | {dy} | {dn} | {status} | {why} |".format(
                    city=r["city"],
                    rb=r["receiver_bucket"],
                    ry=r["receiver_yes_price"],
                    db=r["dying_neighbor_bucket"],
                    dy=r["dying_neighbor_yes_price"],
                    dn=r["dying_neighbor_no_price"],
                    status=r["adjacent_switch_status"],
                    why=r["adjacent_switch_reason"],
                )
            )
    else:
        lines.append("Соседних переключений пока нет.")

    lines.extend(
        [
            "",
            "## Денежное правило",
            "",
            "Вход не допускается, пока в паспорте не будет одновременно:",
            "",
            "- forecast fresh;",
            "- observed age tracked и свежий;",
            "- official source confirmed;",
            "- source_conflict = no;",
            "- weather core понятен: heating/stalling/peak;",
            "- прогрев подтверждает сторону сделки;",
            "- цена ещё не догнала погодную картину.",
            "",
            "## Файлы",
            "",
            f"- `{OUT_MD}`",
            f"- `{OUT_CSV}`",
            f"- `{OFFICIAL_SOURCE_AUDIT_CSV}`",
            f"- `{OFFICIAL_SOURCE_CACHE_JSON}`",
            f"- `{WEATHER_ENTRY_BRIEF_MD}`",
            f"- `{WEATHER_ENTRY_SHORTLIST_CSV}`",
            f"- `{ADJACENT_SWITCH_MD}`",
            f"- `{ADJACENT_SWITCH_CSV}`",
            f"- `{WEATHER_OPERATOR_PRINCIPLE_MD}`",
            "",
        ]
    )

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def write_adjacent_switch_board(rows: list[dict[str, str]]) -> None:
    fields = [
        "station",
        "city",
        "date",
        "adjacent_switch_status",
        "receiver_bucket",
        "receiver_yes_price",
        "dying_neighbor_bucket",
        "dying_neighbor_yes_price",
        "dying_neighbor_no_price",
        "forecast_c",
        "observed_max_c",
        "observed_age_minutes",
        "weather_core_direction",
        "remaining_gain_c",
        "weather_alignment",
        "official_provider",
        "official_resolution_station",
        "adjacent_switch_reason",
        "official_source_url",
    ]
    board = [
        r for r in rows
        if r.get("adjacent_switch_status") not in {"", "none", "not_ready"}
    ]
    order = {
        "paper_candidate": 0,
        "receiver_yes_watch": 1,
        "dying_neighbor_no_watch": 2,
        "watch_price": 3,
        "missed_locked": 4,
        "closed_watch": 5,
        "weather_blocked": 6,
        "no_price_pair": 7,
    }
    board.sort(key=lambda r: (order.get(r.get("adjacent_switch_status", ""), 9), r.get("station", "")))

    with ADJACENT_SWITCH_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in board:
            writer.writerow({field: row.get(field, "") for field in fields})

    candidates = [r for r in board if r.get("adjacent_switch_status") == "paper_candidate"]
    watch = [r for r in board if r.get("adjacent_switch_status") in {"receiver_yes_watch", "dying_neighbor_no_watch", "watch_price"}]
    missed = [r for r in board if r.get("adjacent_switch_status") == "missed_locked"]
    lines = [
        "# Weather Adjacent Receiver Switch Board",
        "",
        "Эта доска ловит паттерн Singapore: погода уже показывает правильный bucket, а соседний нижний bucket ещё живёт в цене.",
        "",
        "Это paper/watch слой. Не реальные деньги.",
        "",
        f"- paper candidates: `{len(candidates)}`",
        f"- watch: `{len(watch)}`",
        f"- уже догнал рынок / уроки: `{len(missed)}`",
        "",
        "## Таблица",
        "",
        "| Статус | Город | Receiver | YES | Нижний сосед | YES соседа | NO соседа | Погода | Почему |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in board[:30]:
        lines.append(
            "| {status} | {city} | {rb} | {ry} | {db} | {dy} | {dn} | {weather} | {why} |".format(
                status=r.get("adjacent_switch_status", ""),
                city=r.get("city", ""),
                rb=r.get("receiver_bucket", ""),
                ry=r.get("receiver_yes_price", ""),
                db=r.get("dying_neighbor_bucket", ""),
                dy=r.get("dying_neighbor_yes_price", ""),
                dn=r.get("dying_neighbor_no_price", ""),
                weather=f"{r.get('observed_max_c', '')}/{r.get('forecast_c', '')}, {r.get('weather_core_direction', '')}",
                why=r.get("adjacent_switch_reason", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило входа",
            "",
            "- сначала свежий официальный факт;",
            "- потом ядро дня: пик почти выбран или прогрев умирает;",
            "- receiver bucket должен соответствовать факту;",
            "- нижний сосед должен ещё иметь цену;",
            "- вход только paper, пока не накопим отдельную статистику.",
            "",
        ]
    )
    ADJACENT_SWITCH_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    rows = build_passport()
    write_csv(rows)
    write_official_source_audit(rows)
    write_operator_principle()
    write_entry_shortlist(rows)
    write_adjacent_switch_board(rows)
    write_md(rows)
    print(f"wrote {OUT_CSV}")
    print(f"wrote {OFFICIAL_SOURCE_AUDIT_CSV}")
    print(f"wrote {ADJACENT_SWITCH_CSV}")
    print(f"wrote {WEATHER_ENTRY_SHORTLIST_CSV}")
    print(f"wrote {WEATHER_ENTRY_BRIEF_MD}")
    print(f"wrote {WEATHER_OPERATOR_PRINCIPLE_MD}")
    print(f"wrote {OUT_MD}")


if __name__ == "__main__":
    main()
