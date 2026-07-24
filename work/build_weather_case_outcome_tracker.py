#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any


def configure_csv_field_limit() -> int:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return limit
        except OverflowError:
            limit //= 10


CSV_FIELD_LIMIT = configure_csv_field_limit()

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
PAPER_VERDICTS = {"PAPER_ONLY", "PAPER_REVIEW", "PAPER_MATH_ONLY", "EXECUTION_PROOF_ONLY"}
COUNTABLE_PNL_LANES = {
    "manual_money_hunt",
    "fast_watch_money_hunt",
    "source_lag_wu_shift",
    "upper_bucket_fade_no",
}
US_FAHRENHEIT_STATIONS = {
    "KATL", "KAUS", "KBKF", "KDAL", "KHOU", "KORD",
    "KLAX", "KLGA", "KMIA", "KSEA", "KSFO",
}

PROFIT_OPS_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
PASSPORTS_CSV = OUT / f"weather_city_passports_{RUN_DATE}.csv"
CONDITIONS_CSV = OUT / f"weather_all_cities_conditions_audit_{RUN_DATE}.csv"
CLOSEOUT_CSV = OUT / f"weather_live_preprint_closeout_{RUN_DATE}.csv"
MANUAL_SETTLEMENTS_CSV = OUT / "weather_manual_settlements.csv"

REPORT_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fnum(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = text.replace("c", "").replace("%", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def clean_city(value: str) -> str:
    return str(value or "").strip()


def key(row: dict[str, str]) -> tuple[str, str]:
    return (row.get("station", "").strip(), row.get("date", "").strip())


def index_latest(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        if row.get("station") and row.get("date"):
            result[key(row)] = row
    return result


def index_settlements(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        station = row.get("station", "").strip()
        date = row.get("date", "").strip()
        if station and date:
            result[(station, date)] = row
    return result


def max_field_value(*sources_and_fields: tuple[dict[str, str] | None, str]) -> float | None:
    values: list[float] = []
    for source, field in sources_and_fields:
        if not source:
            continue
        value = fnum(source.get(field))
        if value is not None:
            values.append(value)
    return max(values) if values else None


def source_says_closed(source: dict[str, str] | None) -> bool:
    if not source:
        return False
    text = " ".join(
        str(source.get(field, ""))
        for field in (
            "market_timing_status",
            "observed_freshness",
            "observed_freshness_raw",
            "observed_freshness_corrected",
            "audit_status",
            "permission",
            "freshness",
        )
    ).lower()
    return any(
        token in text
        for token in (
            "closed",
            "historical_or_closed",
            "after_market_end",
            "after_local_day_end",
            "not_live_day",
        )
    )


def official_override_value(source: dict[str, str] | None, field: str) -> float | None:
    if not source:
        return None
    value = fnum(source.get(field))
    if value is None:
        return None
    status = str(source.get("source_lag_override_status", "")).strip().lower()
    if status not in {"", "none", "no", "false"}:
        return value
    # Some rows carry the official WU/source-lag value but miss the explicit
    # override flag. Once the day/source says closed, that official value must
    # beat stale live maxima; otherwise corrected cases can be counted as wins.
    if source_says_closed(source):
        return value
    return None


def parse_bucket(
    raw: Any,
    *,
    station: Any = None,
) -> tuple[str, float | None, str]:
    text = str(raw or "").strip()
    if not text:
        return ("unknown", None, text)
    compact = text.replace(" ", "")
    number_match = re.search(r"-?\d+(?:\.\d+)?", compact)
    value = float(number_match.group(0)) if number_match else None
    low = compact.lower()
    if compact.startswith(("≤", "<=")) or "orbelow" in low:
        return ("lte", value, text)
    if compact.startswith(("≥", ">=")) or "orhigher" in low:
        return ("gte", value, text)
    if "-" in compact and value is not None:
        # US Fahrenheit bucket like 94-95F: settle by range, not exact integer.
        numbers = [float(item) for item in re.findall(r"-?\d+(?:\.\d+)?", compact)]
        if len(numbers) >= 2:
            return ("range", numbers[0], text)
    if (
        value is not None
        and str(station or "").upper() in US_FAHRENHEIT_STATIONS
    ):
        # Numeric US labels store the lower bound of a two-degree market
        # (for example KSEA "74" means 74-75°F), not an exact degree.
        return ("range", value, f"{value:g}-{value + 1:g}F")
    return ("exact", value, text)


def plausible_bucket_value(candidate: dict[str, str], value: float) -> bool:
    _, target, _ = parse_bucket(
        candidate.get("bucket"), station=candidate.get("station")
    )
    if target is None:
        return -80 <= value <= 160
    # Polymarket US weather contracts are Fahrenheit buckets. A bad C->F double
    # conversion can create impossible values like 201.2; never let that close a
    # paper trade.
    if target >= 60:
        return -40 <= value <= 140
    return -80 <= value <= 65


def latest_bucket_for(
    row: dict[str, str],
    pult: dict[str, str] | None,
    passport: dict[str, str] | None,
    closeout: dict[str, str] | None,
    settlement: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> float | None:
    if settlement:
        value = fnum(settlement.get("resolved_bucket"))
        if value is not None:
            return value
    # If WU historical/source-lag override corrected the official bucket, that
    # value is the settlement candidate. Do not mix it with stale live/forecast
    # values by taking max(); Cape Town 2026-07-05 corrected 19 -> 18.
    for source in (passport, audit, pult):
        value = official_override_value(source, "source_lag_official_bucket")
        if value is not None and plausible_bucket_value(row, value):
            return value
    values: list[float] = []
    for source, field in (
        (closeout, "latest_observed_bucket"),
        (passport, "source_lag_official_bucket"),
        (passport, "observed_market"),
        (passport, "observed_max_c"),
        (audit, "observed_market"),
        (audit, "observed_max_c"),
        (pult, "source_lag_official_bucket"),
        (pult, "current_bucket"),
        (pult, "observed_market"),
    ):
        if source:
            value = fnum(source.get(field))
            if value is not None and plausible_bucket_value(row, value):
                values.append(value)
    return max(values) if values else None


def latest_max_for(
    pult: dict[str, str] | None,
    passport: dict[str, str] | None,
    closeout: dict[str, str] | None,
    settlement: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> float | None:
    if settlement:
        value = fnum(settlement.get("resolved_max") or settlement.get("resolved_bucket"))
        if value is not None:
            return value
    for source in (passport, audit, pult):
        value = official_override_value(source, "source_lag_official_max_c")
        if value is not None:
            return value
    return max_field_value(
        (closeout, "latest_observed_max_c"),
        (passport, "source_lag_official_max_c"),
        (passport, "observed_max_c"),
        (audit, "observed_max_c"),
        (pult, "source_lag_official_max_c"),
        (pult, "observed_max_c"),
    )


def timing_is_closed(
    pult: dict[str, str] | None,
    passport: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> bool:
    timing = (pult or {}).get("market_timing_status") or ""
    minutes_to_end = fnum((pult or {}).get("minutes_to_local_day_end"))
    if timing == "open_window" and (minutes_to_end is None or minutes_to_end > 0):
        return False
    if source_says_closed(pult) or source_says_closed(passport) or source_says_closed(audit):
        return True
    if timing in {"closed", "historical_or_closed", "after_local_day_end", "after_market_end"}:
        return True
    return minutes_to_end is not None and minutes_to_end <= 0


def settlement_is_final(
    settlement: dict[str, str] | None,
    pult: dict[str, str] | None,
    passport: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> bool:
    if not settlement:
        return False
    source = str(settlement.get("source", "")).strip().lower()
    if source in {"official_final", "official_settlement", "polymarket_resolved", "manual_final_after_close"}:
        return True
    # A user note before local day end is useful context, not final settlement.
    return timing_is_closed(pult, passport, audit)


def is_day_still_alive(
    pult: dict[str, str] | None,
    passport: dict[str, str] | None,
    closeout: dict[str, str] | None,
    settlement: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> bool:
    if settlement_is_final(settlement, pult, passport, audit):
        return False
    if timing_is_closed(pult, passport, audit):
        return False
    # Peak-locked is a trading clue, not a final result. Until the local day
    # actually ends or we have manual settlement, the outcome must remain open.
    return True


def paper_pnl_per_usd(price: float | None, outcome: str) -> float | None:
    if price is None or price <= 0:
        return None
    if outcome == "provisional_win":
        return round((1.0 / price) - 1.0, 4)
    if outcome.startswith("provisional_loss"):
        return -1.0
    return None


def pnl_block_reason(candidate: dict[str, str]) -> str:
    lane = str(candidate.get("lane", ""))
    reason = str(candidate.get("reason", ""))
    if lane not in COUNTABLE_PNL_LANES:
        return f"lane {lane or 'missing'} is review-only, not PnL"
    if "пыльная цена" in reason:
        return "dust-price lesson is not PnL"
    if candidate.get("execution_proof") != "fill_depth_ok":
        return f"нет свежего fill/depth proof: {candidate.get('execution_proof', '') or 'missing'}"
    return ""


def side_kind(side: str) -> str:
    text = str(side or "").upper()
    if "BUY NO" in text:
        return "NO"
    if "BUY YES" in text:
        return "YES"
    return "UNKNOWN"


def yes_outcome(
    *,
    kind: str,
    target: float,
    target_label: str,
    latest: float,
    live: bool,
    settlement: dict[str, str] | None,
) -> tuple[str, str]:
    if kind == "exact":
        if latest < target:
            if live:
                return ("open_not_printed", f"ждём печать {target_label}; сейчас {latest:g}")
            return ("provisional_loss_not_printed", f"цель {target_label} не напечаталась; финал {latest:g}")
        if math.isclose(latest, target):
            if live:
                return ("target_printed_day_still_alive", f"{target_label} уже напечатан, но день ещё живой")
            suffix = " по ручному settlement" if settlement else ""
            return ("provisional_win", f"{target_label} напечатан и день выглядит закрытым{suffix}")
        return ("provisional_loss_overshot", f"цель {target_label} перескочили, сейчас {latest:g}")

    if kind == "lte":
        if latest <= target:
            if live:
                return ("open_inside_range", f"пока внутри {target_label}, но день ещё живой")
            return ("provisional_win", f"день закрылся внутри {target_label}")
        return ("provisional_loss_range_broken", f"{target_label} сломан, сейчас {latest:g}")

    if kind == "gte":
        if latest >= target:
            if live:
                return ("target_printed_day_still_alive", f"{target_label} уже напечатан, но день ещё живой")
            return ("provisional_win", f"{target_label} напечатан и день выглядит закрытым")
        return ("open_not_printed", f"ждём {target_label}; сейчас {latest:g}")

    if kind == "range":
        text = target_label.replace("F", "").replace("°", "")
        nums = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", text)]
        if len(nums) >= 2 and nums[0] <= latest <= nums[1]:
            if live:
                return ("target_printed_day_still_alive", f"range {target_label} сейчас живой")
            return ("provisional_win", f"range {target_label} выглядит закрытым")
        if len(nums) >= 2 and latest > nums[1]:
            return ("provisional_loss_overshot", f"range {target_label} перескочили, сейчас {latest:g}")
        return ("open_not_printed", f"range {target_label} ещё не подтверждён, сейчас {latest:g}")

    return ("needs_manual_review", "нужен ручной разбор bucket")


def no_outcome(
    *,
    kind: str,
    target: float,
    target_label: str,
    latest: float,
    live: bool,
) -> tuple[str, str]:
    if kind == "exact":
        if latest > target:
            return ("provisional_win", f"NO {target_label} выиграл: день ушёл выше, сейчас {latest:g}")
        if math.isclose(latest, target):
            if live:
                return ("target_printed_day_still_alive", f"NO {target_label} под риском: сейчас ровно {target_label}, день живой")
            return ("provisional_loss_exact_hit", f"NO {target_label} проиграл: день закрылся ровно в bucket")
        if live:
            return ("open_not_printed", f"NO {target_label} ещё открыт: сейчас {latest:g}, день живой")
        return ("provisional_win", f"NO {target_label} выиграл: bucket не напечатан, финал {latest:g}")

    if kind == "lte":
        if latest > target:
            return ("provisional_win", f"NO {target_label} выиграл: диапазон сломан, сейчас {latest:g}")
        if live:
            return ("open_inside_range", f"NO {target_label} пока под риском: внутри диапазона, день живой")
        return ("provisional_loss_range_held", f"NO {target_label} проиграл: день закрылся внутри диапазона")

    if kind == "gte":
        if latest >= target:
            return ("provisional_loss_exact_hit", f"NO {target_label} проиграл: условие уже напечатано")
        if live:
            return ("open_not_printed", f"NO {target_label} ещё открыт: ждём, дойдёт ли до уровня")
        return ("provisional_win", f"NO {target_label} выиграл: уровень не напечатан")

    if kind == "range":
        text = target_label.replace("F", "").replace("°", "")
        nums = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", text)]
        if len(nums) >= 2 and latest > nums[1]:
            return ("provisional_win", f"NO range {target_label} выиграл: день ушёл выше, сейчас {latest:g}")
        if len(nums) >= 2 and nums[0] <= latest <= nums[1]:
            if live:
                return ("target_printed_day_still_alive", f"NO range {target_label} под риском: сейчас внутри, день живой")
            return ("provisional_loss_exact_hit", f"NO range {target_label} проиграл: день закрылся внутри")
        if live:
            return ("open_not_printed", f"NO range {target_label} ещё открыт: сейчас {latest:g}")
        return ("provisional_win", f"NO range {target_label} выиграл: финал вне диапазона")

    return ("needs_manual_review", "нужен ручной разбор NO bucket")


def classify(
    candidate: dict[str, str],
    pult: dict[str, str] | None,
    passport: dict[str, str] | None,
    closeout: dict[str, str] | None,
    settlement: dict[str, str] | None = None,
    audit: dict[str, str] | None = None,
) -> tuple[str, str]:
    verdict = candidate.get("verdict", "")
    if verdict == "WATCH_NO_MONEY":
        return ("watch_only_no_trade", "это важный сигнал, но без сделки: источник/погода ещё спорят")

    kind, target, target_label = parse_bucket(
        candidate.get("bucket"), station=candidate.get("station")
    )
    latest = latest_bucket_for(candidate, pult, passport, closeout, settlement, audit)
    if target is None:
        return ("needs_target_parse", "не смогли надёжно прочитать bucket")
    if latest is None:
        return ("needs_weather_fact", "нет свежего погодного факта для закрытия")

    live = is_day_still_alive(pult, passport, closeout, settlement, audit)
    side = side_kind(candidate.get("side", ""))
    if side == "YES":
        return yes_outcome(
            kind=kind,
            target=target,
            target_label=target_label,
            latest=latest,
            live=live,
            settlement=settlement,
        )
    if side == "NO":
        return no_outcome(kind=kind, target=target, target_label=target_label, latest=latest, live=live)
    return ("not_supported_side", "неизвестная сторона сделки")


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    profit_rows = read_csv(PROFIT_OPS_CSV)
    pult_index = index_latest(read_csv(PULT_CSV))
    passport_index = index_latest(read_csv(PASSPORTS_CSV))
    audit_index = index_latest(read_csv(CONDITIONS_CSV))
    closeout_index = index_latest(read_csv(CLOSEOUT_CSV))
    settlement_by_key = index_settlements(read_csv(MANUAL_SETTLEMENTS_CSV))

    rows: list[dict[str, Any]] = []
    for candidate in profit_rows:
        row_key = key(candidate)
        pult = pult_index.get(row_key)
        passport = passport_index.get(row_key)
        audit = audit_index.get(row_key)
        closeout = closeout_index.get(row_key)
        settlement = settlement_by_key.get(row_key)
        active_settlement = settlement if settlement_is_final(settlement, pult, passport, audit) else None
        outcome, lesson = classify(candidate, pult, passport, closeout, active_settlement, audit)
        price = fnum(candidate.get("price"))
        latest_bucket = latest_bucket_for(candidate, pult, passport, closeout, active_settlement, audit)
        latest_max = latest_max_for(pult, passport, closeout, active_settlement, audit)
        blocked_pnl = pnl_block_reason(candidate)
        pnl = None if blocked_pnl else paper_pnl_per_usd(price, outcome)
        if blocked_pnl and (
            outcome == "provisional_win" or str(outcome).startswith("provisional_loss")
        ):
            lesson = f"{lesson}; {blocked_pnl}".strip("; ")
        rows.append(
            {
                "rank": candidate.get("rank", ""),
                "lane": candidate.get("lane", ""),
                "verdict": candidate.get("verdict", ""),
                "city": clean_city(candidate.get("city", "")),
                "station": candidate.get("station", ""),
                "date": candidate.get("date", ""),
                "side": candidate.get("side", ""),
                "bucket": candidate.get("bucket", ""),
                "entry_price": candidate.get("price", ""),
                "entry_price_cents": candidate.get("price_cents", ""),
                "latest_bucket": "" if latest_bucket is None else f"{latest_bucket:g}",
                "latest_observed_max_c": "" if latest_max is None else f"{latest_max:g}",
                "weather_core": (pult or {}).get("weather_core_direction") or (passport or {}).get("weather_core_direction") or (audit or {}).get("weather_core_direction", ""),
                "freshness": (pult or {}).get("observed_freshness_corrected") or (passport or {}).get("observed_freshness") or (audit or {}).get("observed_freshness", ""),
                "source_lag": (pult or {}).get("source_lag_override_status") or (passport or {}).get("source_lag_override_status", ""),
                "market_timing": (pult or {}).get("market_timing_status") or (passport or {}).get("market_timing_status") or (audit or {}).get("market_timing_status", ""),
                "settlement_source": (active_settlement or {}).get("source", ""),
                "settlement_note": (active_settlement or {}).get("note", ""),
                "execution_proof": candidate.get("execution_proof", ""),
                "money_label": candidate.get("money_label", ""),
                "outcome_status": outcome,
                "paper_pnl_per_1usd": "" if pnl is None else pnl,
                "lesson": lesson,
                "event_url": candidate.get("event_url", ""),
            }
        )

    counts = Counter(row["outcome_status"] for row in rows)
    closed_rows = [
        row
        for row in rows
        if row["outcome_status"] == "provisional_win" or str(row["outcome_status"]).startswith("provisional_loss")
    ]
    pnl_values = [fnum(row["paper_pnl_per_1usd"]) for row in closed_rows]
    pnl_values = [value for value in pnl_values if value is not None]
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "source_files": {
            "profit_ops": str(PROFIT_OPS_CSV),
            "pult": str(PULT_CSV),
            "passports": str(PASSPORTS_CSV),
            "conditions": str(CONDITIONS_CSV),
            "closeout": str(CLOSEOUT_CSV),
        },
        "total_cases": len(rows),
        "paper_cases": sum(1 for row in rows if row["verdict"] in PAPER_VERDICTS),
        "watch_only_cases": sum(1 for row in rows if row["verdict"] == "WATCH_NO_MONEY"),
        "outcome_counts": dict(counts),
        "closed_cases": len(closed_rows),
        "execution_proof_cases": sum(1 for row in rows if row.get("execution_proof") == "fill_depth_ok"),
        "paper_math_pnl_per_1usd_closed_sum": round(sum(pnl_values), 4) if pnl_values else 0,
        "visible_pnl_policy": "hidden_until_fill_depth_proof",
        "micro_live_allowed": False,
        "money_rule": "real money OFF until repeated closed edge is proven",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    paper_rows = [row for row in rows if row["verdict"] in PAPER_VERDICTS]
    watch_rows = [row for row in rows if row["verdict"] == "WATCH_NO_MONEY"]
    lines = [
        f"# Weather Case Outcome Tracker - {RUN_DATE}",
        "",
        "Здесь ведём текущие paper/review кейсы до исхода: что было входом, чем стало, и был ли там реальный edge.",
        "",
        "## Коротко",
        "",
        f"- всего кейсов: `{summary['total_cases']}`",
        f"- paper/review: `{summary['paper_cases']}`",
        f"- watch-only: `{summary['watch_only_cases']}`",
        f"- закрытых исходов сейчас: `{summary['closed_cases']}`",
        f"- с доказанным стаканом: `{summary['execution_proof_cases']}`",
        "- PnL: `скрыт до доказанного исполнения`",
        "- real money: `OFF`",
        "",
        "## Исходы",
        "",
    ]
    for status, count in sorted(summary["outcome_counts"].items()):
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(
        [
            "",
            "## Paper / Review",
            "",
            "| # | City | Bucket | Price | Latest | Outcome | Execution | Lesson |",
            "|---:|---|---:|---:|---:|---|---|---|",
        ]
    )
    for row in paper_rows:
        execution = "не доказано"
        if row.get("execution_proof") == "fill_depth_ok":
            execution = "стакан доказан"
        elif row["outcome_status"] in {"open_not_printed", "open_inside_range", "target_printed_day_still_alive"}:
            execution = "ждём исход"
        elif row["outcome_status"].startswith("provisional_loss"):
            execution = "урок модели"
        lines.append(
            "| {rank} | {city} | {bucket} | {price} | {latest} | `{outcome}` | {execution} | {lesson} |".format(
                rank=row["rank"],
                city=row["city"],
                bucket=row["bucket"],
                price=row["entry_price_cents"] or row["entry_price"],
                latest=row["latest_bucket"],
                outcome=row["outcome_status"],
                execution=execution,
                lesson=row["lesson"],
            )
        )

    lines.extend(
        [
            "",
            "## Watch Only",
            "",
            "| # | City | Bucket | Price | Why |",
            "|---:|---|---:|---:|---|",
        ]
    )
    for row in watch_rows:
        lines.append(
            "| {rank} | {city} | {bucket} | {price} | {lesson} |".format(
                rank=row["rank"],
                city=row["city"],
                bucket=row["bucket"],
                price=row["entry_price_cents"] or row["entry_price"],
                lesson=row["lesson"],
            )
        )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "Сделка на бумаге считается полезной только после исхода. PnL не показывается как прибыль, пока нет fill/depth доказательства.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    fields = [
        "rank",
        "lane",
        "verdict",
        "city",
        "station",
        "date",
        "side",
        "bucket",
        "entry_price",
        "entry_price_cents",
        "latest_bucket",
        "latest_observed_max_c",
        "weather_core",
        "freshness",
        "source_lag",
        "market_timing",
        "settlement_source",
        "settlement_note",
        "execution_proof",
        "money_label",
        "outcome_status",
        "paper_pnl_per_1usd",
        "lesson",
        "event_url",
    ]
    write_csv(REPORT_CSV, rows, fields)
    REPORT_JSON.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_md(rows, summary)
    print(REPORT_MD)


if __name__ == "__main__":
    main()
