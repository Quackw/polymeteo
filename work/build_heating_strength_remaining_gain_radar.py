#!/usr/bin/env python3
"""Shadow-only radar for strong heating and underpriced upper buckets.

The radar only uses observations and books captured at or before a candidate
timestamp.  It never sends Telegram messages, places orders, or changes the
working strategy selector.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
BOOK_DIR = OUT / "temperature_ladder_books"
REPORT_JSON = OUT / "heating_strength_remaining_gain_radar.json"
REPORT_MD = OUT / "heating_strength_remaining_gain_radar.md"
JOURNAL_JSONL = OUT / "heating_strength_remaining_gain_candidates.jsonl"

SAFETY = {
    "mode": "research_only",
    "decision_influence": False,
    "telegram_allowed": False,
    "orders_allowed": False,
    "shared_state_write_allowed": False,
}
WINDOWS_MINUTES = (15, 30, 60, 120)
MAX_OBSERVATION_AGE_MINUTES = 35.0
MAX_ENTRY_PRICE = 0.30
STAKE_USD = 1.0


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def native_temperature(temp_c: float | None, unit: str) -> float | None:
    if temp_c is None:
        return None
    return temp_c * 9.0 / 5.0 + 32.0 if unit.upper() == "F" else temp_c


def native_temperature_delta(delta_c: float | None, unit: str) -> float | None:
    """Convert a temperature difference without applying the Fahrenheit offset."""
    if delta_c is None:
        return None
    return delta_c * 9.0 / 5.0 if unit.upper() == "F" else delta_c


def bucket_interval(row: dict[str, Any]) -> tuple[float | None, float | None]:
    interval = row.get("bucket_interval_market_unit")
    if isinstance(interval, dict):
        return fnum(interval.get("low")), fnum(interval.get("high"))
    value = fnum(row.get("bucket_c"))
    return (value - 0.5, value + 0.5) if value is not None else (None, None)


def buy_fill(row: dict[str, Any], stake: float = STAKE_USD) -> dict[str, Any]:
    cached = row.get("fill_1usd")
    if stake == 1.0 and isinstance(cached, dict):
        return cached
    remaining, shares, cost = stake, 0.0, 0.0
    for level in row.get("asks_top") or []:
        price, size = fnum(level.get("price")), fnum(level.get("size"))
        if price is None or size is None or price <= 0:
            continue
        spend = min(remaining, price * size)
        shares += spend / price
        cost += spend
        remaining -= spend
        if remaining <= 1e-8:
            break
    return {
        "fully_filled": remaining <= 1e-8,
        "avg_price": cost / shares if shares else None,
        "shares": shares,
        "cost_usd": cost,
    }


def snapshot_key(row: dict[str, Any]) -> tuple[str, str, str]:
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    return (
        str(row.get("icao") or ""),
        str(row.get("local_date") or ""),
        str(weather.get("observation_utc") or row.get("captured_at_utc") or ""),
    )


def observation_from_row(row: dict[str, Any]) -> dict[str, Any] | None:
    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    at = parse_time(weather.get("observation_utc") or row.get("captured_at_utc"))
    temp_c = fnum(weather.get("current_temp_c"))
    unit = str(row.get("market_unit") or weather.get("market_temperature_unit") or "C").upper()
    native = native_temperature(temp_c, unit)
    if at is None or native is None:
        return None
    return {
        "at": at,
        "temperature": native,
        "temperature_c": temp_c,
        "unit": unit,
        "observed_max": native_temperature(fnum(weather.get("observed_max_c")), unit),
        "age_minutes": fnum(weather.get("observation_age_minutes")),
        "fresh": weather.get("fresh") is True,
        "phase": weather.get("temperature_phase"),
        "day_state": weather.get("day_state"),
        "remaining_gain": native_temperature_delta(fnum(weather.get("remaining_gain_c")), unit),
        "cloud": str(weather.get("cloud_cover_category") or "").upper(),
        "wind_knots": fnum(weather.get("wind_speed_knots")),
        "phenomena": weather.get("phenomena") if isinstance(weather.get("phenomena"), list) else [],
        "verification_ready": weather.get("verification_ready") is True,
        "source_grade": weather.get("source_quality_grade"),
        "captured_at": parse_time(row.get("captured_at_utc")),
    }


def slope_at(observations: list[dict[str, Any]], at: datetime, minutes: int) -> float | None:
    eligible = [row for row in observations if row["at"] <= at]
    if len(eligible) < 2:
        return None
    latest = eligible[-1]
    cutoff = at.timestamp() - minutes * 60
    earlier = min(eligible[:-1], key=lambda row: abs(row["at"].timestamp() - cutoff))
    elapsed = (latest["at"] - earlier["at"]).total_seconds() / 3600.0
    requested_hours = minutes / 60.0
    if elapsed < requested_hours * 0.35 or elapsed > requested_hours * 1.8:
        return None
    return round((latest["temperature"] - earlier["temperature"]) / elapsed, 4)


def heating_features(observations: list[dict[str, Any]]) -> dict[str, Any]:
    latest = observations[-1]
    at = latest["at"]
    slopes = {str(window): slope_at(observations, at, window) for window in WINDOWS_MINUTES}
    short = slopes["30"] if slopes["30"] is not None else slopes["15"]
    long = slopes["120"] if slopes["120"] is not None else slopes["60"]
    acceleration = short - long if short is not None and long is not None else None
    blockers: list[str] = []
    if latest["age_minutes"] is None or not (-5 <= latest["age_minutes"] <= MAX_OBSERVATION_AGE_MINUTES):
        blockers.append("observation_not_fresh")
    if not latest["verification_ready"]:
        blockers.append("source_not_verification_ready")
    if short is None:
        blockers.append("short_heating_slope_missing")
    elif short <= 0:
        blockers.append("not_currently_heating")
    if latest["phase"] not in {"morning_build", "afternoon_build", "near_peak"}:
        blockers.append("outside_active_heating_phase")
    if any(str(item).upper() in {"TS", "TSRA", "RA", "SHRA"} for item in latest["phenomena"]):
        blockers.append("cooling_or_convective_phenomena")

    score = 0.0
    if short is not None:
        score += min(3.0, max(0.0, short) / (1.5 if latest["unit"] == "C" else 2.7))
    if acceleration is not None:
        score += min(1.5, max(-0.5, acceleration / (1.0 if latest["unit"] == "C" else 1.8)))
    if latest["remaining_gain"] is not None:
        score += min(2.0, max(0.0, latest["remaining_gain"]) / (1.0 if latest["unit"] == "C" else 1.8))
    if latest["cloud"] in {"CLR", "SKC", "FEW"}:
        score += 0.75
    elif latest["cloud"] in {"BKN", "OVC"}:
        score -= 0.75
    if latest["wind_knots"] is not None and latest["wind_knots"] >= 18:
        score -= 0.5
    strength = "strong" if score >= 4.0 else "moderate" if score >= 2.5 else "weak"
    return {
        "slopes_native_per_hour": slopes,
        "acceleration_native_per_hour2": round(acceleration, 4) if acceleration is not None else None,
        "heating_score": round(score, 3),
        "heating_strength": strength,
        "blockers": blockers,
    }


def candidate_for_row(row: dict[str, Any], observation: dict[str, Any], features: dict[str, Any]) -> dict[str, Any] | None:
    if str(row.get("side") or "").upper() != "YES" or row.get("fetch_status") != "ok":
        return None
    low, high = bucket_interval(row)
    maximum = observation.get("observed_max")
    if low is None or maximum is None:
        return None
    step = 1.0 if observation["unit"] == "C" else 2.0
    distance = low - maximum
    degree_ahead = (
        1
        if -0.001 <= distance <= step + 0.001
        else 2
        if step < distance <= 2 * step + 0.001
        else 3
        if high is None and 2 * step < distance <= 3 * step + 0.001
        else None
    )
    if degree_ahead is None:
        return None
    fill = buy_fill(row)
    entry = fnum(fill.get("avg_price"))
    blockers = list(features["blockers"])
    if not fill.get("fully_filled") or entry is None:
        blockers.append("one_dollar_not_executable")
    elif entry > MAX_ENTRY_PRICE:
        blockers.append("entry_above_30c")
    if degree_ahead == 2 and features["heating_score"] < 4.5:
        blockers.append("plus_two_requires_strong_heating")
    if degree_ahead == 3:
        short_slope = features["slopes_native_per_hour"].get("30")
        remaining_gain = observation.get("remaining_gain")
        strong_tail_evidence = (
            features["heating_score"] >= 6.0
            and short_slope is not None
            and short_slope >= (2.0 if observation["unit"] == "C" else 3.6)
            and remaining_gain is not None
            and remaining_gain >= (2.5 if observation["unit"] == "C" else 4.5)
            and observation["phase"] in {"morning_build", "afternoon_build", "near_peak"}
        )
        if not strong_tail_evidence:
            blockers.append("plus_three_tail_not_confirmed")
    if not blockers and features["heating_strength"] in {"strong", "moderate"}:
        status = "PAPER_CANDIDATE"
    elif degree_ahead == 3:
        status = "TAIL_WATCH"
    else:
        status = "SHADOW_REVIEW"
    return {
        **SAFETY,
        "candidate_key": f"{row.get('icao')}|{row.get('local_date')}|{row.get('token_id')}|{row.get('captured_at_utc')}",
        "station": row.get("icao"),
        "city": row.get("city"),
        "market_date": row.get("local_date"),
        "captured_at_utc": row.get("captured_at_utc"),
        "observation_at_utc": observation["at"].isoformat(),
        "market_unit": observation["unit"],
        "current_temperature": observation["temperature"],
        "observed_maximum": maximum,
        "bucket_label": row.get("bucket_label"),
        "degree_ahead": degree_ahead,
        "entry_fill_1usd": fill,
        "best_ask": row.get("best_ask"),
        "best_bid": row.get("best_bid"),
        "spread": row.get("spread"),
        "token_id": row.get("token_id"),
        "event_url": row.get("event_url"),
        **features,
        "status": status,
        "blockers": blockers,
    }


def stream_books(
    paths: Iterable[Path],
    station_filter: str | None = None,
    tail_bytes: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    histories: dict[tuple[str, str], deque[dict[str, Any]]] = defaultdict(lambda: deque(maxlen=160))
    seen_observations: set[tuple[str, str, str]] = set()
    screening: dict[str, int] = defaultdict(int)
    candidates: deque[dict[str, Any]] = deque(maxlen=5000)
    last_candidate: dict[tuple[str, str, str], datetime] = {}

    for path in paths:
        if not path.exists():
            continue
        with path.open("rb") as handle:
            if tail_bytes and path.stat().st_size > tail_bytes:
                handle.seek(path.stat().st_size - tail_bytes)
                handle.readline()
            for raw_line in handle:
                try:
                    row = json.loads(raw_line.decode("utf-8", errors="replace"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    screening["invalid_json"] += 1
                    continue
                if not isinstance(row, dict):
                    continue
                station, market_date, observation_id = snapshot_key(row)
                if not station or not market_date:
                    continue
                if station_filter and station != station_filter:
                    continue
                observation = observation_from_row(row)
                if observation is not None and (station, market_date, observation_id) not in seen_observations:
                    histories[(station, market_date)].append(observation)
                    seen_observations.add((station, market_date, observation_id))
                captured = parse_time(row.get("captured_at_utc"))
                token = str(row.get("token_id") or "")
                if captured is None or not token:
                    continue
                history = list(histories[(station, market_date)])
                if len(history) < 2 or str(row.get("side") or "").upper() != "YES":
                    continue
                features = heating_features(history)
                candidate = candidate_for_row(row, history[-1], features)
                if candidate is None:
                    continue
                identity = (station, market_date, token)
                previous = last_candidate.get(identity)
                if previous is not None and (captured - previous).total_seconds() < 15 * 60:
                    continue
                last_candidate[identity] = captured
                candidates.append(candidate)
                screening[candidate["status"]] += 1
    return list(candidates), dict(screening)


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def append_new_candidates(path: Path, candidates: list[dict[str, Any]]) -> int:
    known: set[str] = set()
    if path.exists():
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    known.add(str(json.loads(line).get("candidate_key") or ""))
                except json.JSONDecodeError:
                    continue
    new = [row for row in candidates if row["status"] == "PAPER_CANDIDATE" and row["candidate_key"] not in known]
    if new:
        with path.open("a", encoding="utf-8") as handle:
            for row in new:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new)


def render_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Heating Strength / Remaining Gain Radar",
        "",
        "Только исследовательский бумажный слой. Telegram, ордера и рабочий селектор не меняются.",
        "",
        f"- обработано кандидатов: `{summary['candidate_count']}`",
        f"- бумажных кандидатов: `{summary['paper_candidate_count']}`",
        f"- на ручной разбор: `{summary['review_count']}`",
        f"- дальних верхних корзин под наблюдением: `{summary['tail_watch_count']}`",
        f"- новых записей в журнале: `{summary['new_journal_rows']}`",
        "",
        "| Время UTC | Город | Корзина | Шаг | Цена $1 | Сила | Балл | Статус |",
        "|---|---|---:|---:|---:|---|---:|---|",
    ]
    for row in payload["latest_candidates"][:40]:
        price = fnum((row.get("entry_fill_1usd") or {}).get("avg_price"))
        lines.append(
            f"| {row.get('captured_at_utc')} | {row.get('city')} | {row.get('bucket_label')} | "
            f"+{row.get('degree_ahead')} | {price if price is not None else ''} | "
            f"{row.get('heating_strength')} | {row.get('heating_score')} | {row.get('status')} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--books", action="append", type=Path)
    parser.add_argument("--date")
    parser.add_argument("--station", help="Limit a forensic run to one ICAO station.")
    parser.add_argument("--tail-bytes", type=int, help="Read only the fresh tail of large book journals.")
    parser.add_argument("--no-journal", action="store_true")
    args = parser.parse_args()
    paths = args.books or ([BOOK_DIR / f"books_{args.date}.jsonl"] if args.date else sorted(BOOK_DIR.glob("books_*.jsonl"))[-1:])
    candidates, screening = stream_books(paths, station_filter=args.station, tail_bytes=args.tail_bytes)
    candidates.sort(key=lambda row: str(row.get("captured_at_utc") or ""), reverse=True)
    new_rows = 0 if args.no_journal else append_new_candidates(JOURNAL_JSONL, candidates)
    payload = {
        **SAFETY,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "input_files": [str(path) for path in paths],
        "summary": {
            "candidate_count": len(candidates),
            "paper_candidate_count": sum(row["status"] == "PAPER_CANDIDATE" for row in candidates),
            "review_count": sum(row["status"] == "SHADOW_REVIEW" for row in candidates),
            "tail_watch_count": sum(row["status"] == "TAIL_WATCH" for row in candidates),
            "new_journal_rows": new_rows,
            "screening": screening,
        },
        "latest_candidates": candidates[:500],
    }
    atomic_json(REPORT_JSON, payload)
    REPORT_MD.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
