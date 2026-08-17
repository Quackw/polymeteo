#!/usr/bin/env python3
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from weather_csv_io import read_csv_snapshot, write_csv_atomic


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

HOT_CSV = OUT / f"weather_hot_city_watchlist_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
SIGNAL_CSV = OUT / f"weather_signal_passport_{RUN_DATE}.csv"
EARLY_CSV = OUT / f"weather_early_price_gap_watch_{RUN_DATE}.csv"
EDGE_CSV = OUT / f"weather_edge_acceleration_watch_{RUN_DATE}.csv"
SOURCE_REVIEW_CSV = OUT / "weather_source_review_paper_candidates.csv"
WU_WATCH_CSV = OUT / f"weather_peak_shift_wu_watch_{RUN_DATE}.csv"
SOURCE_LAG_RADAR_CSV = OUT / f"weather_all_city_source_lag_radar_{RUN_DATE}.csv"
SAFETY_JSON = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.json"
REPORT_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_money_hunt_board_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_money_hunt_board_{RUN_DATE}.md"


FIELDS = [
    "rank",
    "hunt_type",
    "hunt_status",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price",
    "price_cents",
    "current_bucket",
    "forecast",
    "fact_age_min",
    "quote_age_min",
    "weather_core",
    "weather_alignment",
    "blockers",
    "reason",
    "action",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((datetime.now(timezone.utc) - parsed).total_seconds() / 60.0, 1)


def read_csv(path: Path) -> list[dict[str, str]]:
    return read_csv_snapshot(path)


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    write_csv_atomic(path, rows, fieldnames=FIELDS)


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.3f}".rstrip("0").rstrip(".") + "c"


def overshoot_stop(row: dict[str, str], pult: dict[str, str]) -> str:
    forecast_gap = fnum(row.get("forecast_above_current") or pult.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market") or pult.get("remaining_gain_market"))
    receiver = fnum(row.get("market_receiver_bucket") or pult.get("market_receiver_bucket"))
    next_bucket = fnum(row.get("next_bucket") or row.get("bucket") or pult.get("next_bucket"))
    if receiver is not None and next_bucket is not None and receiver - next_bucket >= 2:
        return "рынок уже смотрит намного выше этого bucket"
    if remaining is not None and remaining >= 1.8:
        return "прогрев может перескочить выше ближайшего bucket"
    if forecast_gap is not None and forecast_gap >= 2.0:
        return "прогноз ведёт выше ближайшего bucket"
    return ""


def exact_bucket_number(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text or text.startswith(("≤", "<=", "≥", ">=")) or "-" in text:
        return None
    return fnum(text)


def pult_official_bucket(pult: dict[str, str]) -> float | None:
    for field in ("source_lag_official_bucket", "current_bucket", "observed_market"):
        value = fnum(pult.get(field))
        if value is not None:
            return value
    return None


def exact_yes_finality_stop(side: str, bucket: Any, pult: dict[str, str]) -> str:
    if "BUY YES" not in str(side or "").upper():
        return ""
    target = exact_bucket_number(bucket)
    if target is None:
        return ""

    latest = pult_official_bucket(pult)
    if latest is not None and latest > target:
        return f"OVERSHOT_GUARD: официальный bucket уже {latest:g}, выше цели {target:g}"

    timing = pult.get("market_timing_status", "")
    core = pult.get("weather_core_direction", "")
    remaining = fnum(pult.get("remaining_gain_market"))
    forecast_gap = fnum(pult.get("forecast_above_current"))
    receiver = fnum(pult.get("market_receiver_bucket"))
    if receiver is not None and receiver > target:
        return f"OVERSHOT_GUARD: рынок/receiver уже смотрит выше цели {target:g} -> {receiver:g}"
    if latest is not None and latest >= target and timing == "open_window":
        still_heating = core == "heating_active" or (remaining is not None and remaining > 0.3) or (
            forecast_gap is not None and forecast_gap > 0.3
        )
        if still_heating:
            return f"FINALITY_GUARD: {target:g} уже напечатан, но день ещё может уйти выше"
    return ""


def upper_chase_after_lock_stop(side: str, bucket: Any, row: dict[str, str], pult: dict[str, str]) -> str:
    if "BUY YES" not in str(side or "").upper():
        return ""
    target = exact_bucket_number(bucket)
    if target is None:
        return ""

    latest = pult_official_bucket(pult)
    receiver = fnum(pult.get("market_receiver_bucket"))
    receiver_yes = fnum(pult.get("market_receiver_yes"))
    core = row.get("weather_core_direction") or pult.get("weather_core_direction", "")
    forecast_gap = fnum(row.get("forecast_above_current") or pult.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market") or pult.get("remaining_gain_market"))

    anchor = receiver if receiver is not None else latest
    if anchor is None or receiver_yes is None:
        return ""
    if target <= anchor or receiver_yes < 0.95:
        return ""

    forecast_pressure_higher = forecast_gap is not None and forecast_gap >= 0.5
    remaining_pressure_higher = remaining is not None and remaining >= 0.5
    strong_pressure_higher = forecast_pressure_higher or (core == "heating_active" and remaining_pressure_higher)
    if core == "heating_active" and strong_pressure_higher:
        return ""
    if core in {"stalling_avoid_upper", "peak_locked", "unknown", ""} and not strong_pressure_higher:
        return (
            f"UPPER_CHASE_LOCK_GUARD: рынок уже держит {anchor:g} на {receiver_yes * 100:.1f}%, "
            f"а цель {target:g} выше без сильного погодного давления"
        )
    return ""


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(PULT_CSV):
        station = row.get("station", "").strip()
        date = row.get("date", "").strip()
        if station and date:
            out[(station, date)] = row
    return out


def safety_state() -> tuple[bool, str]:
    payload = read_json(SAFETY_JSON)
    summary = payload.get("summary", {}) if isinstance(payload.get("summary", {}), dict) else {}
    status = summary.get("status", "missing")
    critical = summary.get("critical_count", "missing")
    age = age_minutes(summary.get("generated_at_utc") or payload.get("generated_at_utc"))
    ok = status == "pass" and age is not None and age <= 5
    reason = f"safety={status}, critical={critical}, age={age if age is not None else 'missing'}m"
    return ok, reason


def apply_safety_gate(status: str, reason: str, action: str, safety_ok: bool, safety_reason: str) -> tuple[str, str, str]:
    if status != "MANUAL_$1_REVIEW" or safety_ok:
        return status, reason, action
    return (
        "WATCH_FAST",
        f"{reason}; safety gate blocked manual review: {safety_reason}",
        "держать в стороже, но не показывать как $1 review до свежего safety pass",
    )


def classify_peak_lock_range(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    price = fnum(row.get("price"))
    price_age = age_minutes(row.get("generated_at_utc"))
    contract = row.get("contract", "")
    side = row.get("side", "")
    status = row.get("status", "")
    weather_core = row.get("weather_core", "")
    alignment = row.get("weather_alignment", "")
    official = pult.get("official_source_status", "")
    freshness = pult.get("observed_freshness_corrected", "")
    fact_age = fnum(pult.get("observed_age_minutes_corrected"))
    source_lag = pult.get("source_lag_override_status", "")
    blockers = pult.get("weather_blockers", "")
    audit = pult.get("audit_status", "")

    red_reasons: list[str] = []
    if status != "early_price_gap_paper":
        red_reasons.append("не paper-ready")
    if side != "BUY YES" or not contract.startswith("≤"):
        red_reasons.append("это не дешевый ≤ YES")
    if "peak_locked" not in weather_core:
        red_reasons.append("пик ещё не locked")
    if alignment not in {"strong", "aligned"}:
        red_reasons.append("нет сильного погодного согласия")
    if official != "confirmed":
        red_reasons.append("официальный источник не подтверждён")
    if freshness != "fresh":
        red_reasons.append("факт не fresh")
    if fact_age is None or fact_age > 10:
        red_reasons.append("погодный факт старше 10 минут")
    if source_lag not in {"", "none"}:
        red_reasons.append("source-lag/override, нужен review")
    if audit == "red":
        red_reasons.append("красный audit")
    if blockers:
        red_reasons.append("есть погодные оговорки")
    if price_age is None or price_age > 5:
        red_reasons.append("цена не свежая")
    if price is None:
        red_reasons.append("нет цены")
    elif price > 0.02:
        red_reasons.append("цена уже выше 2c")

    if not red_reasons:
        return (
            "MANUAL_$1_REVIEW",
            "cheap ≤ after peak-lock: похож на London/Paris-паттерн",
            "проверить экран, официальный источник и стакан; максимум $1, без автоматики",
        )
    return (
        "WATCH_FAST",
        "cheap ≤ candidate, но есть стопы: " + "; ".join(red_reasons),
        "держать в стороже, но деньги не включать",
    )


def classify(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    timing = row.get("market_timing_status", "")
    preprint = row.get("preprint_status", "")
    alignment = row.get("weather_alignment", "")
    audit = row.get("audit_status", "")
    blockers = row.get("weather_blockers", "")
    core = row.get("weather_core_direction", "")
    price = fnum(row.get("next_yes_price"))
    fact_age = fnum(row.get("observed_age_minutes_corrected"))
    quote_age = fnum(row.get("quote_age_minutes"))
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    official = pult.get("official_source_status", "")
    freshness = pult.get("observed_freshness_corrected", "")
    permission = pult.get("permission", "")
    source_lag = pult.get("source_lag_override_status", "")
    jump_stop = overshoot_stop(row, pult)
    finality_stop = exact_yes_finality_stop("BUY YES", row.get("next_bucket"), pult)
    upper_lock_stop = upper_chase_after_lock_stop("BUY YES", row.get("next_bucket"), row, pult)

    red_reasons: list[str] = []
    if timing != "open_window":
        red_reasons.append("рынок не live")
    if official != "confirmed":
        red_reasons.append("официальный источник не подтверждён")
    if freshness != "fresh":
        red_reasons.append("факт не fresh")
    if alignment == "conflict" or audit == "red":
        red_reasons.append("конфликт источников")
    if source_lag not in {"", "none"}:
        red_reasons.append("source-lag/override, нужен review")
    if blockers:
        red_reasons.append("есть погодные оговорки")
    if quote_age is None or quote_age > 1:
        red_reasons.append("цена не свежая")
    if price is None:
        red_reasons.append("нет цены")
    if preprint != "preprint_yes_strong":
        red_reasons.append("нет сильного pre-print")
    if jump_stop:
        red_reasons.append(jump_stop)
    if finality_stop:
        red_reasons.append(finality_stop)
    if upper_lock_stop:
        red_reasons.append(upper_lock_stop)

    # Money candidate means "show user for manual $1 review", not auto-trade.
    money_ok = (
        not red_reasons
        and permission in {"paper_only", "watch_only"}
        and core == "heating_active"
        and fact_age is not None
        and fact_age <= 10
        and forecast_gap is not None
        and forecast_gap >= 0.6
        and remaining is not None
        and 0.3 <= remaining <= 1.4
        and price is not None
        and price <= 0.02
    )
    if money_ok:
        return (
            "MANUAL_$1_REVIEW",
            "все охотничьи фильтры прошли, можно показать тебе на ручной go/no-go",
            "проверить глазами Polymarket и погоду; максимум $1, без автоматики",
        )

    watch_reasons: list[str] = []
    if timing == "open_window" and price is not None and price <= 0.06 and quote_age is not None and quote_age <= 1:
        watch_reasons.append("цена ещё интересная")
    if preprint.startswith("preprint_"):
        watch_reasons.append("есть pre-print")
    if core in {"heating_active", "stalling_avoid_upper"}:
        watch_reasons.append("погодное ядро рабочее")
    if forecast_gap is not None and forecast_gap >= 0.4:
        watch_reasons.append("прогноз давит")

    if watch_reasons and not jump_stop and not finality_stop and not upper_lock_stop:
        reason = "; ".join(watch_reasons + red_reasons)
        return ("WATCH_FAST", reason, "держать в 20-секундном стороже, деньги не включать")

    reason = "; ".join(red_reasons) if red_reasons else "сигнал слабый"
    return ("NO_TRADE", reason, "не трогать")


def classify_edge(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    signal = row.get("signal_status", "")
    price = fnum(row.get("price"))
    fact_age = fnum(row.get("observed_age_minutes_corrected"))
    quote_age = fnum(row.get("quote_age_minutes"))
    pair_cost = fnum(row.get("pair_cost"))
    audit = row.get("audit_status", "")
    alignment = row.get("weather_alignment", "")
    blockers = row.get("weather_blockers", "")
    freshness = pult.get("observed_freshness_corrected", "")
    official = pult.get("official_source_status", "")
    source_lag = pult.get("source_lag_override_status", "")
    jump_stop = overshoot_stop(row, pult)
    finality_stop = exact_yes_finality_stop("BUY YES", row.get("bucket"), pult)
    upper_lock_stop = upper_chase_after_lock_stop("BUY YES", row.get("bucket"), row, pult)

    hard_reasons: list[str] = []
    soft_reasons: list[str] = []
    if official != "confirmed":
        hard_reasons.append("официальный источник не подтверждён")
    if freshness != "fresh" and fact_age is None:
        hard_reasons.append("факт не fresh")
    elif freshness != "fresh":
        soft_reasons.append("факт требует source-check")
    if fact_age is None:
        hard_reasons.append("нет возраста погодного факта")
    elif fact_age > 20:
        hard_reasons.append("погодный факт старше 20 минут")
    elif fact_age > 10:
        soft_reasons.append("погодный факт старше 10 минут")
    if quote_age is None or quote_age > 2:
        hard_reasons.append("цена не свежая")
    if audit == "red" or alignment == "conflict":
        hard_reasons.append("конфликт источников")
    if source_lag not in {"", "none"}:
        soft_reasons.append("source-lag/override, нужен review")
    if blockers:
        soft_reasons.append("есть погодные оговорки")
    if price is None:
        hard_reasons.append("нет цены")
    if jump_stop:
        hard_reasons.append(jump_stop)
    if finality_stop:
        hard_reasons.append(finality_stop)
    if upper_lock_stop:
        hard_reasons.append(upper_lock_stop)

    if signal == "HEATING_SPEED_MARKET_ASLEEP" and not hard_reasons and not soft_reasons and price is not None and price <= 0.02:
        return (
            "MANUAL_$1_REVIEW",
            "edge radar: погода ускоряется, рынок спит, цена дешёвая",
            "проверить экран, официальный источник и стакан; максимум $1, без автоматики",
        )
    if (
        signal in {"PAIR_SWITCH_WATCH", "ALMOST_BUCKET_CHEAP", "SOURCE_LAG_SCOUT"}
        and not hard_reasons
        and price is not None
        and price <= 0.01
        and (pair_cost is None or pair_cost <= 0.03)
    ):
        reason = row.get("reason", "")
        if soft_reasons:
            reason = f"{reason}; ручной source-check: " + "; ".join(soft_reasons)
        return (
            "MANUAL_$1_REVIEW",
            reason or "edge radar: дешёвый соседний bucket, рынок ещё не догнал",
            "срочно проверить экран, источник и стакан; если всё сходится, ручной go/no-go до $1",
        )
    if signal in {
        "HEATING_SPEED_MARKET_ASLEEP",
        "ALMOST_BUCKET_CHEAP",
        "PAIR_SWITCH_WATCH",
        "SOURCE_LAG_SCOUT",
        "EDGE_WATCH",
    }:
        if jump_stop or upper_lock_stop:
            stop = jump_stop or upper_lock_stop
            return ("NO_TRADE", f"{row.get('reason', '')}; стоп: {stop}", "не трогать")
        reason = row.get("reason", "")
        red_reasons = hard_reasons + soft_reasons
        if red_reasons:
            reason = f"{reason}; стопы: " + "; ".join(red_reasons)
        return ("WATCH_FAST", reason, "держать в быстром стороже, деньги не включать")
    return ("NO_TRADE", row.get("reason", "слабый edge-radar сигнал"), "не трогать")


def classify_source_review(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    decision = row.get("paper_decision", "")
    review = row.get("review_status", "")
    next_yes = fnum(row.get("next_yes_price"))
    quote_age = fnum(row.get("quote_age_minutes"))
    alignment = row.get("weather_alignment", "")
    official = pult.get("official_source_status", "")
    freshness = row.get("observed_freshness_corrected") or pult.get("observed_freshness_corrected", "")
    source_lag = row.get("source_lag_override_status", "")
    blockers = row.get("weather_blockers", "")
    finality_stop = exact_yes_finality_stop("BUY YES", row.get("next_bucket"), pult)

    if decision not in {"paper_trade_candidate_after_review", "review_then_possible_paper"}:
        return ("NO_TRADE", "source-review пока только урок, не кандидат", "не трогать")
    if finality_stop:
        return ("NO_TRADE", finality_stop, "не брать нижний exact YES; смотреть следующий bucket/NO только после review")
    if official != "confirmed":
        return ("NO_TRADE", "официальный источник не подтверждён", "не трогать")
    if next_yes is None:
        return ("NO_TRADE", "нет цены source-review YES", "не трогать")
    if quote_age is not None and quote_age > 3:
        return ("WATCH_FAST", "source-review был интересный, но цена уже старая", "обновить цену и стакан")

    source_lag_explained = review == "source_lag_opportunity" or source_lag not in {"", "none"}
    very_cheap = next_yes <= 0.12
    cheap = next_yes <= 0.45
    manual_ready = source_lag_explained and very_cheap and alignment in {"strong", "aligned", ""}
    if manual_ready:
        reason = "source-review дешёвый: официальный источник мог дать задержку, рынок мог не догнать"
        if blockers:
            reason += "; проверить погодные оговорки: " + blockers
        if freshness not in {"fresh", "source_lag_override"}:
            reason += "; нужен быстрый WU/live check"
        return (
            "MANUAL_$1_REVIEW",
            reason,
            "срочно проверить экран, WU/source и стакан; без ручного подтверждения денег нет",
        )
    if cheap:
        reason = "source-review candidate: цена ещё живая, но нужен разбор источника"
        if blockers:
            reason += "; погодные оговорки: " + blockers
        return ("WATCH_FAST", reason, "держать в быстром стороже и снять стакан")
    return ("NO_TRADE", "source-review цена уже не даёт edge", "не трогать")


def classify_wu_receiver(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str]:
    timing = pult.get("market_timing_status", "")
    official = pult.get("official_source_status", "")
    wu_status = row.get("wu_status", "")
    date_match = row.get("official_date_match", "")
    receiver_yes = fnum(row.get("wu_receiver_yes_price"))
    market_receiver = str(row.get("market_receiver_bucket", ""))
    wu_bucket = str(row.get("wu_bucket", ""))
    quote_age = age_minutes(row.get("quote_timestamp_utc"))
    watch_status = row.get("wu_watch_status", "")
    finality_stop = exact_yes_finality_stop("BUY YES", wu_bucket, pult)

    if timing != "open_window":
        return ("NO_TRADE", "WU bucket уже есть, но рынок сейчас не live", "не трогать")
    if official != "confirmed" or wu_status != "OK" or date_match != "yes":
        return ("NO_TRADE", "официальный WU ещё не железный", "не трогать")
    if not wu_bucket or receiver_yes is None:
        return ("NO_TRADE", "нет цены официального winner-bucket", "не трогать")
    if finality_stop:
        return ("NO_TRADE", finality_stop, "не брать нижний exact YES; ждать финального receiver")
    if quote_age is None:
        return (
            "WATCH_FAST",
            "официальный WU winner-bucket есть, но возраст цены неизвестен",
            "срочно обновить цену и стакан; без свежего тика денег нет",
        )
    if quote_age > 2:
        return (
            "WATCH_FAST",
            f"официальный WU winner-bucket есть, но цена устарела: {quote_age:.1f}m",
            "держать на экране, срочно обновить цену и стакан; без свежего тика денег нет",
        )
    if receiver_yes > 0.20:
        return ("NO_TRADE", "официальный WU winner-bucket уже дороже 20c", "не трогать")
    if market_receiver != wu_bucket:
        return (
            "MANUAL_$1_REVIEW",
            f"WU уже напечатал официальный bucket {wu_bucket}, а рынок ещё спорит",
            "срочно проверить экран, WU и стакан; максимум $1 только после ручного go/no-go",
        )
    if receiver_yes <= 0.20:
        return (
            "MANUAL_$1_REVIEW",
            f"WU уже напечатал официальный bucket {wu_bucket}, а YES ещё дешёвый; статус {watch_status}",
            "срочно проверить экран, WU и стакан; максимум $1 только после ручного go/no-go",
        )
    if receiver_yes <= 0.45:
        return (
            "WATCH_FAST",
            f"WU уже напечатал официальный bucket {wu_bucket}, рынок ещё не полностью догнал; статус {watch_status}",
            "снять стакан и держать в быстром стороже",
        )
    return ("NO_TRADE", "официальный bucket уже слишком дорогой", "не трогать")


def classify_dying_receiver_no(pult: dict[str, str]) -> tuple[str, str, str, float | None]:
    timing = pult.get("market_timing_status", "")
    official = pult.get("official_source_status", "")
    freshness = pult.get("observed_freshness_corrected", "")
    fact_age = fnum(pult.get("observed_age_minutes_corrected"))
    quote_age = fnum(pult.get("quote_age_minutes"))
    alignment = pult.get("weather_alignment", "")
    audit = pult.get("audit_status", "")
    blockers = pult.get("weather_blockers", "")
    core = pult.get("weather_core_direction", "")
    source_lag = pult.get("source_lag_override_status", "")
    observed = fnum(pult.get("observed_market") or pult.get("observed_max_c"))
    observed_bucket = fnum(pult.get("current_bucket"))
    receiver = fnum(pult.get("market_receiver_bucket"))
    receiver_yes = fnum(pult.get("market_receiver_yes"))
    receiver_no = 1.0 - receiver_yes if receiver_yes is not None else None
    unit = str(pult.get("market_unit", "") or "").upper()

    if observed is None or observed_bucket is None or receiver is None or receiver_yes is None:
        return ("NO_TRADE", "нет пары факт/market receiver для Dying-Level NO", "не трогать", receiver_no)
    if (unit == "F" and (observed < -40 or observed > 130)) or (unit != "F" and (observed < -40 or observed > 60)):
        return ("NO_TRADE", f"санитарный стоп: невозможный факт {observed:g}{unit or 'C'}", "не трогать", receiver_no)
    if (unit == "F" and (receiver < -40 or receiver > 130)) or (unit != "F" and (receiver < -40 or receiver > 60)):
        return ("NO_TRADE", f"санитарный стоп: невозможный receiver {receiver:g}{unit or 'C'}", "не трогать", receiver_no)
    if observed_bucket <= receiver:
        return ("NO_TRADE", "рынок ещё не опровергнут погодой", "не трогать", receiver_no)
    if receiver_no is None:
        return ("NO_TRADE", "нет цены NO на умирающий receiver", "не трогать", receiver_no)
    if receiver_no > 0.45:
        return ("NO_TRADE", "NO на старый receiver уже слишком дорогой", "не трогать", receiver_no)

    hard: list[str] = []
    soft: list[str] = []
    if timing != "open_window":
        hard.append("рынок не live")
    if official != "confirmed":
        hard.append("официальный источник не подтверждён")
    if freshness != "fresh":
        hard.append("факт не fresh")
    if fact_age is None:
        hard.append("нет возраста погодного факта")
    elif fact_age > 20:
        hard.append("погодный факт старше 20 минут")
    elif fact_age > 10:
        soft.append("погодный факт старше 10 минут")
    if quote_age is None:
        hard.append("нет свежести цены")
    elif quote_age > 2:
        hard.append("цена не свежая")
    if audit == "red" or alignment == "conflict":
        hard.append("конфликт источников")
    elif alignment not in {"strong", "aligned"}:
        soft.append("погодное согласие не сильное")
    if source_lag not in {"", "none"}:
        soft.append("source-lag/override, нужен review")
    if blockers:
        soft.append("есть погодные оговорки")
    if core == "heating_active":
        soft.append("день ещё может двигаться, но старый receiver уже пробит")

    base_reason = (
        f"Dying-Level NO: settlement bucket {observed_bucket:g} уже выше market receiver {receiver:g}; "
        f"YES старого уровня {receiver_yes:.3f}, NO стоит {receiver_no * 100:.2f}c"
    )
    if not hard and not soft and receiver_no <= 0.20:
        return (
            "MANUAL_$1_REVIEW",
            base_reason,
            "срочно проверить экран, источник и стакан; это NO против уже пробитого уровня",
            receiver_no,
        )
    if not hard and receiver_no <= 0.35:
        reason = base_reason
        if soft:
            reason += "; ручной review: " + "; ".join(soft)
        return ("WATCH_FAST", reason, "держать в hot, снять стакан, вести как paper NO", receiver_no)
    if hard:
        return ("WATCH_FAST", base_reason + "; стопы: " + "; ".join(hard + soft), "держать как урок/paper, без денег", receiver_no)
    return ("WATCH_FAST", base_reason + "; " + "; ".join(soft), "держать в наблюдении, без денег", receiver_no)


def classify_adjacent_lower_no(row: dict[str, str], pult: dict[str, str]) -> tuple[str, str, str, float | None]:
    status = row.get("adjacent_switch_status", "")
    if status not in {"paper_candidate", "dying_neighbor_no_watch", "receiver_yes_watch", "watch_price", "closed_watch"}:
        return ("NO_TRADE", "adjacent switch не готов", "не трогать", None)

    no_price = fnum(row.get("dying_neighbor_no_price"))
    if no_price is None:
        return ("NO_TRADE", "нет цены NO нижнего соседа", "не трогать", None)
    if no_price > 0.85:
        return ("NO_TRADE", "NO нижнего соседа уже слишком дорогой", "не трогать", no_price)

    receiver = row.get("receiver_bucket", "")
    dying = row.get("dying_neighbor_bucket", "")
    receiver_yes = row.get("receiver_yes_price", "")
    dying_yes = row.get("dying_neighbor_yes_price", "")
    receiver_num = fnum(receiver)
    dying_num = fnum(dying)
    receiver_yes_num = fnum(receiver_yes)
    dying_yes_num = fnum(dying_yes)
    official_bucket = pult_official_bucket(pult)
    market_receiver = fnum(pult.get("market_receiver_bucket"))
    market_receiver_yes = fnum(pult.get("market_receiver_yes"))
    timing = pult.get("market_timing_status", "")
    official = pult.get("official_source_status", "")
    freshness = pult.get("observed_freshness_corrected", "")
    alignment = row.get("weather_alignment") or pult.get("weather_alignment", "")
    core = row.get("weather_core_direction") or pult.get("weather_core_direction", "")

    hard: list[str] = []
    soft: list[str] = []
    if dying_num is not None and official_bucket is not None and dying_num == official_bucket:
        hard.append(f"официальный/WU bucket всё ещё {dying_num:g}; нельзя брать NO против winner")
    if (
        dying_num is not None
        and market_receiver is not None
        and dying_num == market_receiver
        and market_receiver_yes is not None
        and market_receiver_yes >= 0.85
    ):
        hard.append(f"рынок сам держит {dying_num:g} как leader ({market_receiver_yes * 100:.1f}% YES)")
    if (
        dying_yes_num is not None
        and dying_yes_num >= 0.85
        and receiver_yes_num is not None
        and receiver_yes_num <= 0.15
    ):
        hard.append(
            f"инверсия adjacent: YES {dying}={dying_yes_num:.3f}, а YES {receiver}={receiver_yes_num:.3f}; "
            "нижний bucket не умирает, рынок считает его winner"
        )
    if official != "confirmed":
        hard.append("официальный источник не подтверждён")
    if freshness not in {"fresh", "source_lag_override", "historical_or_closed"}:
        hard.append("факт не fresh")
    if alignment not in {"strong", "aligned"}:
        soft.append("погодное согласие не сильное")
    if core == "heating_active":
        soft.append("день ещё может двигаться")

    base = (
        f"Adjacent NO: погода ведёт к receiver {receiver}, нижний bucket {dying} умирает; "
        f"YES {receiver}={receiver_yes or '?'}; YES {dying}={dying_yes or '?'}; NO {dying}={no_price * 100:.2f}c"
    )
    hard_no_stop = any(
        marker in "; ".join(hard)
        for marker in (
            "нельзя брать NO против winner",
            "рынок сам держит",
            "инверсия adjacent",
            "нижний bucket не умирает",
        )
    )
    if hard_no_stop:
        return (
            "NO_TRADE",
            base + "; стопы: " + "; ".join(hard + soft),
            "не трогать: adjacent NO заблокирован, market/WU держит этот bucket как winner",
            no_price,
        )
    if timing != "open_window":
        return (
            "WATCH_FAST",
            base + "; рынок не live, вести как paper/lesson",
            "снять/проверить стакан и закрыть как adjacent NO lesson",
            no_price,
        )
    if hard:
        return (
            "WATCH_FAST",
            base + "; стопы: " + "; ".join(hard + soft),
            "держать как source-review paper NO, денег нет",
            no_price,
        )
    if no_price <= 0.45 and not soft:
        return (
            "MANUAL_$1_REVIEW",
            base,
            "срочно проверить экран, источник и стакан; это NO против уже пробитого соседнего bucket",
            no_price,
        )
    reason = base
    if soft:
        reason += "; review: " + "; ".join(soft)
    return ("WATCH_FAST", reason, "вести как paper NO и смотреть исход", no_price)


def classify_market_refuses_upper(row: dict[str, str]) -> tuple[str, str, str, float | None]:
    status = row.get("source_lag_status", "")
    reason = row.get("reason", "")
    if status not in {"source_lag_suspect", "possible_source_noise"} or "market_below_live" not in reason:
        return ("NO_TRADE", "не market-refuses-upper кейс", "не трогать", None)

    leader_bucket = row.get("market_receiver_bucket", "")
    live_bucket = row.get("live_bucket", "")
    leader_yes = fnum(row.get("market_receiver_yes"))
    source_grade = row.get("source_quality_grade", "")
    live_freshness = row.get("live_freshness", "")
    if leader_yes is None or not leader_bucket or not live_bucket:
        return ("NO_TRADE", "нет цены/пары для market-refuses-upper", "не трогать", leader_yes)

    try:
        gap = int(float(live_bucket)) - int(float(leader_bucket))
    except (TypeError, ValueError):
        gap = 0
    if gap < 1:
        return ("NO_TRADE", "верхний bucket не выше рыночного лидера", "не трогать", leader_yes)

    base = (
        f"Market-refuses-upper lesson: рынок держит leader {leader_bucket}, "
        f"а слабый источник тянет выше к {live_bucket}; source={source_grade or '?'} / {live_freshness or '?'}"
    )
    if status == "possible_source_noise":
        base += "; фильтр: possible_source_noise, не считать рынок спящим"
    if leader_yes >= 0.90:
        return (
            "WATCH_FAST",
            base + "; лидер уже почти закрыт, фиксировать как поздний урок, не деньги",
            "вести lesson-only: leader YES survived; отдельно искать upper NO только если есть свежий стакан",
            leader_yes,
        )
    if leader_yes >= 0.25:
        return (
            "WATCH_FAST",
            base + "; рынок начинает отвергать верх, нужен быстрый execution snapshot по leader YES",
            "снять стакан leader YES и вести paper/lesson; деньги не включать",
            leader_yes,
        )
    return (
        "WATCH_FAST",
        base + "; лидер ещё дешёвый, но источник спорный",
        "снять стакан и записать как paper lesson; перед деньгами нужен source-review",
        leader_yes,
    )


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pults = pult_index()
    safety_ok, safety_reason = safety_state()
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()

    for early in read_csv(EARLY_CSV):
        contract = early.get("contract", "")
        if early.get("side") != "BUY YES" or not contract.startswith("≤"):
            continue
        if "peak_locked" not in early.get("weather_core", ""):
            continue
        key = (early.get("station", "").strip(), early.get("date", "").strip())
        pult = pults.get(key, {})
        status, reason, action = classify_peak_lock_range(early, pult)
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        dedupe_key = (key[0], key[1], "BUY YES", contract)
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": early.get("rank", ""),
                "hunt_type": "cheap_≤_after_peak_lock",
                "hunt_status": status,
                "city": early.get("city", ""),
                "station": early.get("station", ""),
                "date": early.get("date", ""),
                "side": "BUY YES",
                "bucket": contract,
                "price": early.get("price", ""),
                "price_cents": cents(early.get("price")),
                "current_bucket": early.get("observed_max_c", ""),
                "forecast": early.get("forecast_c", ""),
                "fact_age_min": pult.get("observed_age_minutes_corrected", ""),
                "quote_age_min": age_minutes(early.get("generated_at_utc")),
                "weather_core": early.get("weather_core", ""),
                "weather_alignment": early.get("weather_alignment", ""),
                "blockers": pult.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": early.get("event_url", ""),
            }
        )

    for hot in read_csv(HOT_CSV):
        key = (hot.get("station", "").strip(), hot.get("date", "").strip())
        pult = pults.get(key, {})
        dedupe_key = (key[0], key[1], "BUY YES", hot.get("next_bucket", ""))
        if dedupe_key in seen:
            continue
        status, reason, action = classify(hot, pult)
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": hot.get("hot_rank", ""),
                "hunt_type": "preprint_next_yes",
                "hunt_status": status,
                "city": hot.get("city", ""),
                "station": hot.get("station", ""),
                "date": hot.get("date", ""),
                "side": "BUY YES",
                "bucket": hot.get("next_bucket", ""),
                "price": hot.get("next_yes_price", ""),
                "price_cents": hot.get("next_yes_cents") or cents(hot.get("next_yes_price")),
                "current_bucket": hot.get("current_bucket", ""),
                "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": hot.get("observed_age_minutes_corrected", ""),
                "quote_age_min": hot.get("quote_age_minutes", ""),
                "weather_core": hot.get("weather_core_direction", ""),
                "weather_alignment": hot.get("weather_alignment", ""),
                "blockers": hot.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": hot.get("event_url", ""),
            }
        )

    for edge in read_csv(EDGE_CSV):
        key = (edge.get("station", "").strip(), edge.get("date", "").strip())
        pult = pults.get(key, {})
        dedupe_key = (key[0], key[1], "BUY YES", edge.get("bucket", ""))
        if dedupe_key in seen:
            continue
        status, reason, action = classify_edge(edge, pult)
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": edge.get("rank", ""),
                "hunt_type": "edge_acceleration",
                "hunt_status": status,
                "city": edge.get("city", ""),
                "station": edge.get("station", ""),
                "date": edge.get("date", ""),
                "side": "BUY YES",
                "bucket": edge.get("bucket", ""),
                "price": edge.get("price", ""),
                "price_cents": edge.get("price_cents") or cents(edge.get("price")),
                "current_bucket": edge.get("current_bucket", ""),
                "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": edge.get("observed_age_minutes_corrected", ""),
                "quote_age_min": edge.get("quote_age_minutes", ""),
                "weather_core": edge.get("weather_core_direction", ""),
                "weather_alignment": edge.get("weather_alignment", ""),
                "blockers": edge.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": edge.get("event_url", ""),
            }
        )

    for pult in pults.values():
        status, reason, action, no_price = classify_dying_receiver_no(pult)
        if status == "NO_TRADE":
            continue
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        station = pult.get("station", "").strip()
        date = pult.get("date", "").strip()
        bucket = str(pult.get("market_receiver_bucket", "")).strip()
        dedupe_key = (station, date, "BUY NO", bucket)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": 420 + len(rows),
                "hunt_type": "dying_receiver_no",
                "hunt_status": status,
                "city": pult.get("city", ""),
                "station": station,
                "date": date,
                "side": "BUY NO",
                "bucket": bucket,
                "price": f"{no_price:.6f}" if no_price is not None else "",
                "price_cents": cents(no_price),
                "current_bucket": pult.get("observed_market", ""),
                "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": pult.get("observed_age_minutes_corrected", ""),
                "quote_age_min": pult.get("quote_age_minutes", ""),
                "weather_core": pult.get("weather_core_direction", ""),
                "weather_alignment": pult.get("weather_alignment", ""),
                "blockers": pult.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": pult.get("event_url", ""),
            }
        )

    for signal in read_csv(SIGNAL_CSV):
        key = (signal.get("station", "").strip(), signal.get("date", "").strip())
        pult = pults.get(key, {})
        status, reason, action, no_price = classify_adjacent_lower_no(signal, pult)
        if status == "NO_TRADE":
            continue
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        station = key[0]
        date = key[1]
        bucket = signal.get("dying_neighbor_bucket", "").strip()
        dedupe_key = (station, date, "BUY NO", bucket)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": 460 + len(rows),
                "hunt_type": "adjacent_lower_no",
                "hunt_status": status,
                "city": signal.get("city", ""),
                "station": station,
                "date": date,
                "side": "BUY NO",
                "bucket": bucket,
                "price": f"{no_price:.6f}" if no_price is not None else "",
                "price_cents": cents(no_price),
                "current_bucket": signal.get("receiver_bucket", ""),
                "forecast": signal.get("forecast_c") or pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": signal.get("observed_age_minutes_corrected") or pult.get("observed_age_minutes_corrected", ""),
                "quote_age_min": pult.get("quote_age_minutes", ""),
                "weather_core": signal.get("weather_core_direction") or pult.get("weather_core_direction", ""),
                "weather_alignment": signal.get("weather_alignment") or pult.get("weather_alignment", ""),
                "blockers": signal.get("weather_blockers") or pult.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": signal.get("event_url", "") or pult.get("event_url", ""),
            }
        )

    for lag in read_csv(SOURCE_LAG_RADAR_CSV):
        key = (lag.get("station", "").strip(), lag.get("date", "").strip())
        pult = pults.get(key, {})
        status, reason, action, leader_yes = classify_market_refuses_upper(lag)
        if status == "NO_TRADE":
            continue
        station = key[0]
        date = key[1]
        bucket = str(lag.get("market_receiver_bucket", "")).strip()
        dedupe_key = (station, date, "LESSON BUY YES", bucket)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": 485 + len(rows),
                "hunt_type": "source_mismatch_leader_survives",
                "hunt_status": status,
                "city": lag.get("city", ""),
                "station": station,
                "date": date,
                "side": "BUY YES",
                "bucket": bucket,
                "price": f"{leader_yes:.6f}" if leader_yes is not None else "",
                "price_cents": cents(leader_yes),
                "current_bucket": lag.get("live_bucket", ""),
                "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": lag.get("live_age_minutes", "") or pult.get("observed_age_minutes_corrected", ""),
                "quote_age_min": "",
                "weather_core": lag.get("weather_core", "") or pult.get("weather_core_direction", ""),
                "weather_alignment": "source_mismatch",
                "blockers": lag.get("audit_issue", "") or pult.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": lag.get("event_url", ""),
            }
        )

    for src in read_csv(SOURCE_REVIEW_CSV):
        if src.get("outcome_status") != "open_source_review":
            continue
        key = (src.get("station", "").strip(), src.get("date", "").strip())
        pult = pults.get(key, {})
        status, reason, action = classify_source_review(src, pult)
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        if status == "NO_TRADE":
            continue
        dedupe_key = (key[0], key[1], "BUY YES", src.get("next_bucket", ""))
        if dedupe_key not in seen:
            seen.add(dedupe_key)
            rows.append(
                {
                    "rank": 500 + len(rows),
                    "hunt_type": "source_review_next_yes",
                    "hunt_status": status,
                    "city": src.get("city", ""),
                    "station": src.get("station", ""),
                    "date": src.get("date", ""),
                    "side": "BUY YES",
                    "bucket": src.get("next_bucket", ""),
                    "price": src.get("next_yes_price", ""),
                    "price_cents": src.get("next_yes_cents") or cents(src.get("next_yes_price")),
                    "current_bucket": src.get("current_bucket", ""),
                    "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                    "fact_age_min": pult.get("observed_age_minutes_corrected", ""),
                    "quote_age_min": src.get("quote_age_minutes", ""),
                    "weather_core": pult.get("weather_core_direction", ""),
                    "weather_alignment": src.get("weather_alignment", ""),
                    "blockers": src.get("weather_blockers", ""),
                    "reason": reason,
                    "action": action,
                    "event_url": src.get("event_url", ""),
                }
            )

        current_no = fnum(src.get("current_no_price"))
        pair_cost = fnum(src.get("paired_cost"))
        if current_no is not None and current_no <= 0.20 and pair_cost is not None and pair_cost <= 0.35:
            no_key = (key[0], key[1], "BUY NO", src.get("current_bucket", ""))
            if no_key not in seen:
                seen.add(no_key)
                rows.append(
                    {
                        "rank": 500 + len(rows),
                        "hunt_type": "source_review_current_no",
                        "hunt_status": "WATCH_FAST",
                        "city": src.get("city", ""),
                        "station": src.get("station", ""),
                        "date": src.get("date", ""),
                        "side": "BUY NO",
                        "bucket": src.get("current_bucket", ""),
                        "price": src.get("current_no_price", ""),
                        "price_cents": src.get("current_no_cents") or cents(src.get("current_no_price")),
                        "current_bucket": src.get("current_bucket", ""),
                        "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                        "fact_age_min": pult.get("observed_age_minutes_corrected", ""),
                        "quote_age_min": src.get("quote_age_minutes", ""),
                        "weather_core": pult.get("weather_core_direction", ""),
                        "weather_alignment": src.get("weather_alignment", ""),
                        "blockers": src.get("weather_blockers", ""),
                        "reason": "парный NO рядом с source-review; проверить, не умирает ли текущий bucket",
                        "action": "держать в быстром стороже и снять стакан",
                        "event_url": src.get("event_url", ""),
                    }
                )

    for wu in read_csv(WU_WATCH_CSV):
        key = (wu.get("station", "").strip(), wu.get("date", "").strip())
        pult = pults.get(key, {})
        status, reason, action = classify_wu_receiver(wu, pult)
        status, reason, action = apply_safety_gate(status, reason, action, safety_ok, safety_reason)
        if status == "NO_TRADE":
            continue
        dedupe_key = (key[0], key[1], "BUY YES", wu.get("wu_bucket", ""))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        rows.append(
            {
                "rank": 650 + len(rows),
                "hunt_type": "wu_official_receiver_yes",
                "hunt_status": status,
                "city": wu.get("city", ""),
                "station": wu.get("station", ""),
                "date": wu.get("date", ""),
                "side": "BUY YES",
                "bucket": wu.get("wu_bucket", ""),
                "price": wu.get("wu_receiver_yes_price", ""),
                "price_cents": cents(wu.get("wu_receiver_yes_price", "")),
                "current_bucket": wu.get("live_bucket", ""),
                "forecast": pult.get("forecast_market") or pult.get("forecast_c", ""),
                "fact_age_min": pult.get("observed_age_minutes_corrected", wu.get("live_age_minutes", "")),
                "quote_age_min": age_minutes(wu.get("quote_timestamp_utc")),
                "weather_core": pult.get("weather_core_direction", ""),
                "weather_alignment": pult.get("weather_alignment", ""),
                "blockers": pult.get("weather_blockers", ""),
                "reason": reason,
                "action": action,
                "event_url": wu.get("event_url", ""),
            }
        )

    order = {"MANUAL_$1_REVIEW": 0, "WATCH_FAST": 1, "NO_TRADE": 2}
    rows.sort(key=lambda item: (order.get(str(item.get("hunt_status")), 9), int(fnum(item.get("rank")) or 999)))
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "hot_rows": len(rows),
        "manual_review_count": sum(1 for row in rows if row["hunt_status"] == "MANUAL_$1_REVIEW"),
        "peak_lock_manual_review_count": sum(
            1
            for row in rows
            if row["hunt_status"] == "MANUAL_$1_REVIEW"
            and row.get("hunt_type") == "cheap_≤_after_peak_lock"
        ),
        "watch_fast_count": sum(1 for row in rows if row["hunt_status"] == "WATCH_FAST"),
        "no_trade_count": sum(1 for row in rows if row["hunt_status"] == "NO_TRADE"),
        "safety_ok": safety_ok,
        "safety_reason": safety_reason,
        "money_auto_allowed": False,
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Money Hunt Board - {RUN_DATE}",
        "",
        "Охотничья доска: не стратегия вообще, а что делать прямо сейчас.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- manual $1 review: `{summary['manual_review_count']}`",
        f"- peak-lock ≤ review: `{summary['peak_lock_manual_review_count']}`",
        f"- fast watch: `{summary['watch_fast_count']}`",
        f"- no trade: `{summary['no_trade_count']}`",
        f"- safety: `{summary['safety_reason']}`",
        "- auto-money: `OFF`",
        "",
        "| # | Type | Status | City | Bucket | Price | Fact age | Core | Why | Action |",
        "|---:|---|---|---|---:|---:|---:|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {rank} | `{kind}` | `{status}` | {city} | {bucket} | {price} | {age} | {core} | {reason} | {action} |".format(
                rank=row.get("rank", ""),
                kind=row.get("hunt_type", ""),
                status=row.get("hunt_status", ""),
                city=row.get("city", ""),
                bucket=row.get("bucket", ""),
                price=row.get("price_cents", ""),
                age=row.get("fact_age_min", ""),
                core=row.get("weather_core", ""),
                reason=row.get("reason", ""),
                action=row.get("action", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "`MANUAL_$1_REVIEW` не означает авто-вход. Это значит: показать человеку, проверить экран/источник, и только потом решать про $1.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
