#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
STATE_JSON = OUT / "weather_edge_acceleration_state.json"
OUT_CSV = OUT / f"weather_edge_acceleration_watch_{RUN_DATE}.csv"
OUT_JSON = OUT / f"weather_edge_acceleration_watch_{RUN_DATE}.json"
OUT_MD = OUT / f"weather_edge_acceleration_watch_{RUN_DATE}.md"


FIELDS = [
    "generated_at_utc",
    "rank",
    "signal_status",
    "score",
    "station",
    "city",
    "date",
    "side",
    "bucket",
    "price",
    "price_cents",
    "observed_market",
    "current_bucket",
    "next_bucket",
    "distance_to_next_bucket",
    "forecast_above_current",
    "remaining_gain_market",
    "weather_core_direction",
    "weather_alignment",
    "audit_status",
    "weather_blockers",
    "observed_age_minutes_corrected",
    "quote_age_minutes",
    "elapsed_minutes",
    "temp_delta",
    "temp_rate_10m",
    "price_delta",
    "market_asleep",
    "pair_cost",
    "reason",
    "action",
    "event_url",
]


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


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


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "not_live_day", "missing_for_current_day"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def fmt(value: Any, digits: int = 3) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}".rstrip("0").rstrip(".")


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.3f}".rstrip("0").rstrip(".") + "c"


def overshoot_reason(row: dict[str, str]) -> str:
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    receiver = fnum(row.get("market_receiver_bucket"))
    next_bucket = fnum(row.get("next_bucket"))
    if receiver is not None and next_bucket is not None and receiver - next_bucket >= 2:
        return "рынок уже смотрит намного выше этого bucket"
    if remaining is not None and remaining >= 1.8:
        return "прогрев может перескочить выше ближайшего bucket"
    if forecast_gap is not None and forecast_gap >= 2.0:
        return "прогноз ведёт выше ближайшего bucket"
    return ""


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def row_key(row: dict[str, str]) -> str:
    return f"{row.get('station', '').strip()}|{row.get('date', '').strip()}"


def movement(previous: dict[str, Any] | None, row: dict[str, str], now: datetime) -> dict[str, Any]:
    if not previous:
        return {
            "elapsed_minutes": "",
            "temp_delta": "",
            "temp_rate_10m": "",
            "price_delta": "",
            "market_asleep": "baseline",
        }
    previous_time = parse_dt(previous.get("generated_at_utc"))
    if previous_time is None:
        return {
            "elapsed_minutes": "",
            "temp_delta": "",
            "temp_rate_10m": "",
            "price_delta": "",
            "market_asleep": "unknown",
        }
    elapsed = round((now - previous_time).total_seconds() / 60.0, 3)
    if elapsed <= 0 or elapsed > 45:
        return {
            "elapsed_minutes": fmt(elapsed),
            "temp_delta": "",
            "temp_rate_10m": "",
            "price_delta": "",
            "market_asleep": "old_baseline",
        }
    if elapsed < 2:
        return {
            "elapsed_minutes": fmt(elapsed),
            "temp_delta": "",
            "temp_rate_10m": "",
            "price_delta": "",
            "market_asleep": "warming_up",
        }
    observed = fnum(row.get("observed_market"))
    prev_observed = fnum(previous.get("observed_market"))
    price = fnum(row.get("next_yes_price"))
    prev_price = fnum(previous.get("next_yes_price"))
    temp_delta = observed - prev_observed if observed is not None and prev_observed is not None else None
    price_delta = price - prev_price if price is not None and prev_price is not None else None
    temp_rate = temp_delta / elapsed * 10.0 if temp_delta is not None else None
    asleep = "unknown"
    if price_delta is not None:
        asleep = "yes" if abs(price_delta) <= 0.025 else "no"
    return {
        "elapsed_minutes": fmt(elapsed),
        "temp_delta": fmt(temp_delta),
        "temp_rate_10m": fmt(temp_rate),
        "price_delta": fmt(price_delta),
        "market_asleep": asleep,
    }


def classify(row: dict[str, str], move: dict[str, Any]) -> tuple[str, int, str, str]:
    timing = row.get("market_timing_status", "")
    core = row.get("weather_core_direction", "")
    alignment = row.get("weather_alignment", "")
    audit = row.get("audit_status", "")
    blockers = row.get("weather_blockers", "")
    preprint = row.get("preprint_status", "")
    distance = fnum(row.get("distance_to_next_bucket"))
    forecast_gap = fnum(row.get("forecast_above_current"))
    remaining = fnum(row.get("remaining_gain_market"))
    next_yes = fnum(row.get("next_yes_price"))
    current_no = fnum(row.get("current_no_price"))
    pair_cost = fnum(row.get("paired_cost"))
    fact_age = fnum(row.get("observed_age_minutes_corrected"))
    quote_age = fnum(row.get("quote_age_minutes"))
    temp_rate = fnum(move.get("temp_rate_10m"))
    price_delta = fnum(move.get("price_delta"))
    asleep = move.get("market_asleep") == "yes"
    movement_known = move.get("market_asleep") not in {"baseline", "old_baseline", "unknown", "warming_up"}
    source_review = preprint.startswith("source_") or preprint == "source_lag_opportunity"

    if timing != "open_window":
        return ("NO_TRADE", 0, "рынок не live", "не трогать")
    if next_yes is None or distance is None:
        return ("NO_TRADE", 0, "нет цены или расстояния до bucket", "не трогать")
    jump_reason = overshoot_reason(row)
    if jump_reason:
        return ("NO_TRADE", 0, jump_reason, "не трогать")

    score = 10
    reasons: list[str] = []

    if next_yes <= 0.02:
        score += 35
        reasons.append("YES очень дешёвый")
    elif next_yes <= 0.10:
        score += 25
        reasons.append("YES дешёвый")
    elif next_yes <= 0.25:
        score += 15
        reasons.append("YES ещё не догнал")

    if distance <= 0.35:
        score += 35
        reasons.append("почти bucket")
    elif distance <= 0.75:
        score += 25
        reasons.append("близко к bucket")
    elif distance <= 1.15:
        score += 10
        reasons.append("рядом с bucket")

    if temp_rate is not None:
        if temp_rate >= 0.5:
            score += 40
            reasons.append("температура быстро ускоряется")
        elif temp_rate >= 0.25:
            score += 25
            reasons.append("температура ускоряется")
        elif temp_rate <= -0.25:
            score -= 20
            reasons.append("температура остывает")

    if asleep:
        score += 20
        reasons.append("рынок почти не двинул цену")
    elif price_delta is not None and price_delta > 0.05:
        score -= 15
        reasons.append("рынок уже просыпается")

    if forecast_gap is not None and forecast_gap >= 0.45:
        score += 15
        reasons.append("прогноз давит")
    if remaining is not None and 0.1 <= remaining <= 1.5:
        score += 10
        reasons.append("остаток прогрева рабочий")
    if core in {"heating_active", "stalling_watch", "stalling_avoid_upper"}:
        score += 10
        reasons.append("ядро дня рабочее")
    if preprint.startswith("preprint_"):
        score += 15
        reasons.append("есть pre-print")
    if source_review:
        score += 10
        reasons.append("source-review может быть задержкой")
    if pair_cost is not None and pair_cost <= 0.80 and current_no is not None and current_no <= 0.45:
        score += 15
        reasons.append("виден парный момент YES+NO")
    if fact_age is not None and fact_age > 15:
        score -= 10
        reasons.append("погодный факт старше 15 минут")
    if quote_age is not None and quote_age > 3:
        score -= 20
        reasons.append("цена старая")
    if blockers:
        score -= 20
        reasons.append("есть погодные оговорки")
    if audit == "red" or alignment == "conflict":
        score -= 20
        reasons.append("источники спорят")

    if not movement_known and not (distance <= 0.35 and next_yes <= 0.05):
        return (
            "LEARNING_BASELINE",
            score,
            "; ".join(reasons) or "копим первый снимок для сравнения движения",
            "ждать следующий снимок; без движения это не охотничий сигнал",
        )

    if (
        temp_rate is not None
        and temp_rate >= 0.25
        and asleep
        and next_yes <= 0.20
        and distance <= 1.15
    ):
        return (
            "HEATING_SPEED_MARKET_ASLEEP",
            score,
            "; ".join(reasons),
            "держать в самом быстром стороже; проверить экран, стакан и свежесть источника",
        )
    if distance <= 0.35 and next_yes <= 0.25:
        return (
            "ALMOST_BUCKET_CHEAP",
            score,
            "; ".join(reasons),
            "держать в самом быстром стороже; рынок может прыгнуть на следующей печати",
        )
    if pair_cost is not None and pair_cost <= 0.80 and next_yes <= 0.45 and current_no is not None and current_no <= 0.45:
        return (
            "PAIR_SWITCH_WATCH",
            score,
            "; ".join(reasons),
            "смотреть парное переключение YES next + NO current, без автоматики",
        )
    if source_review and next_yes <= 0.10 and distance <= 1.15:
        return (
            "SOURCE_LAG_SCOUT",
            score,
            "; ".join(reasons),
            "держать в source-review; искать задержку источника/рынка",
        )
    if score >= 70:
        return ("EDGE_WATCH", score, "; ".join(reasons), "держать в быстром наблюдении")
    return ("NO_TRADE", score, "; ".join(reasons) or "слабый сигнал", "не трогать")


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    now = now_dt()
    previous_state = read_json(STATE_JSON)
    previous_rows = previous_state.get("stations", {}) if isinstance(previous_state.get("stations", {}), dict) else {}
    next_state: dict[str, Any] = {"schema_version": 1, "generated_at_utc": now.isoformat(), "stations": {}}
    rows: list[dict[str, Any]] = []

    for pult in read_csv(PULT_CSV):
        key = row_key(pult)
        if not key.strip("|"):
            continue
        move = movement(previous_rows.get(key), pult, now)
        status, score, reason, action = classify(pult, move)
        next_state["stations"][key] = {
            "generated_at_utc": now.isoformat(),
            "station": pult.get("station", ""),
            "city": pult.get("city", ""),
            "date": pult.get("date", ""),
            "observed_market": pult.get("observed_market", ""),
            "next_yes_price": pult.get("next_yes_price", ""),
            "current_no_price": pult.get("current_no_price", ""),
            "paired_cost": pult.get("paired_cost", ""),
            "next_bucket": pult.get("next_bucket", ""),
        }
        if status == "LEARNING_BASELINE":
            continue
        if status == "NO_TRADE" and score < 55:
            continue
        rows.append(
            {
                "generated_at_utc": now.isoformat(),
                "signal_status": status,
                "score": score,
                "station": pult.get("station", ""),
                "city": pult.get("city", ""),
                "date": pult.get("date", ""),
                "side": "BUY YES",
                "bucket": pult.get("next_bucket", ""),
                "price": pult.get("next_yes_price", ""),
                "price_cents": cents(pult.get("next_yes_price")),
                "observed_market": pult.get("observed_market", ""),
                "current_bucket": pult.get("current_bucket", ""),
                "next_bucket": pult.get("next_bucket", ""),
                "distance_to_next_bucket": pult.get("distance_to_next_bucket", ""),
                "forecast_above_current": pult.get("forecast_above_current", ""),
                "remaining_gain_market": pult.get("remaining_gain_market", ""),
                "weather_core_direction": pult.get("weather_core_direction", ""),
                "weather_alignment": pult.get("weather_alignment", ""),
                "audit_status": pult.get("audit_status", ""),
                "weather_blockers": pult.get("weather_blockers", ""),
                "observed_age_minutes_corrected": pult.get("observed_age_minutes_corrected", ""),
                "quote_age_minutes": pult.get("quote_age_minutes", ""),
                "elapsed_minutes": move.get("elapsed_minutes", ""),
                "temp_delta": move.get("temp_delta", ""),
                "temp_rate_10m": move.get("temp_rate_10m", ""),
                "price_delta": move.get("price_delta", ""),
                "market_asleep": move.get("market_asleep", ""),
                "pair_cost": pult.get("paired_cost", ""),
                "reason": reason,
                "action": action,
                "event_url": pult.get("event_url", ""),
            }
        )

    rows.sort(key=lambda row: (-int(fnum(row.get("score")) or 0), str(row.get("city", ""))))
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    summary = {
        "schema_version": 1,
        "generated_at_utc": now.isoformat(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "heating_speed_market_asleep": sum(1 for row in rows if row["signal_status"] == "HEATING_SPEED_MARKET_ASLEEP"),
        "almost_bucket_cheap": sum(1 for row in rows if row["signal_status"] == "ALMOST_BUCKET_CHEAP"),
        "pair_switch_watch": sum(1 for row in rows if row["signal_status"] == "PAIR_SWITCH_WATCH"),
        "source_lag_scout": sum(1 for row in rows if row["signal_status"] == "SOURCE_LAG_SCOUT"),
        "edge_watch": sum(1 for row in rows if row["signal_status"] == "EDGE_WATCH"),
    }
    write_json(STATE_JSON, next_state)
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Edge Acceleration Watch - {RUN_DATE}",
        "",
        "Радар движения: ищет момент, где погода ускоряется к bucket, а рынок ещё не успел.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- rows: `{summary['rows']}`",
        f"- speed + market asleep: `{summary['heating_speed_market_asleep']}`",
        f"- almost bucket cheap: `{summary['almost_bucket_cheap']}`",
        f"- pair switch watch: `{summary['pair_switch_watch']}`",
        f"- source-lag scout: `{summary['source_lag_scout']}`",
        "",
    ]
    if not rows:
        lines.append("Сейчас радар движения не видит сильных кандидатов.")
    else:
        lines.append("| # | Статус | Город | Bucket | YES | Temp rate/10m | Price delta | Sleep | Score | Почему |")
        lines.append("|---:|---|---|---:|---:|---:|---:|---|---:|---|")
        for row in rows[:25]:
            lines.append(
                "| {rank} | `{status}` | {city} | {bucket} | {price} | {rate} | {delta} | {sleep} | {score} | {reason} |".format(
                    rank=row.get("rank", ""),
                    status=row.get("signal_status", ""),
                    city=row.get("city", ""),
                    bucket=row.get("bucket", ""),
                    price=row.get("price_cents", ""),
                    rate=row.get("temp_rate_10m", ""),
                    delta=row.get("price_delta", ""),
                    sleep=row.get("market_asleep", ""),
                    score=row.get("score", ""),
                    reason=row.get("reason", ""),
                )
            )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- Это не вход деньгами.",
            "- Это ранний радар: ускорение температуры, почти bucket, рынок спит, парное переключение.",
            "- Любой кандидат дальше должен пройти свежесть источника, стакан и ручной go/no-go.",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(OUT_CSV, rows)
    write_json(OUT_JSON, {"summary": summary, "rows": rows})
    write_md(rows, summary)
    print(OUT_MD)
    print(OUT_CSV)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
