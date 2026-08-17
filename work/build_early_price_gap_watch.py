#!/usr/bin/env python3
from __future__ import annotations

import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
DATE = datetime.now().astimezone().date().isoformat()

DECISION_CSV = OUT / f"weather_decision_cockpit_{DATE}.csv"
PEAK_CSV = OUT / f"weather_peak_shift_detector_{DATE}.csv"
CITY_CSV = OUT / f"weather_city_passports_{DATE}.csv"
PRE_PRINT_CSV = OUT / f"weather_pre_print_watch_{DATE}.csv"

OUT_CSV = OUT / f"weather_early_price_gap_watch_{DATE}.csv"
OUT_MD = OUT / f"weather_early_price_gap_watch_{DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fnum(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def price_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def cents_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    cents = number * 100
    return f"{cents:.2f}".rstrip("0").rstrip(".") + "c"


def city_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def decision_side(row: dict[str, str]) -> tuple[str, str, str]:
    lane = row.get("strategy_lane", "")
    contract = row.get("best_contract", "") or row.get("receiver_bucket", "")
    if lane == "dying_level_no":
        return ("BUY NO", row.get("dying_neighbor_bucket", "") or contract, "нижний bucket умирает")
    if lane in {"catchup_yes", "receiver_yes_or_hold"}:
        return ("BUY YES", contract, "рынок ещё не догнал погодный bucket")
    return ("WATCH", contract, lane or "paper-ready signal")


def from_decision(rows: list[dict[str, str]], cities: dict[tuple[str, str], dict[str, str]], generated_at: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        if row.get("full_entry_status") != "paper_entry_candidate":
            continue
        if row.get("decision") not in {"PAPER_READY", "PAPER_REVIEW"}:
            continue
        city = cities.get((row.get("station", ""), row.get("date", "")), {})
        if city.get("trust_tier") == "T4_QUARANTINE" or city.get("permission") == "quarantine":
            continue
        side, contract, note = decision_side(row)
        status = "early_price_gap_paper" if row.get("decision") == "PAPER_READY" else "early_price_gap_review"
        out.append(
            {
                "schema_version": "1",
                "generated_at_utc": generated_at,
                "source_layer": "decision_cockpit",
                "status": status,
                "action": "paper",
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "strategy_lane": row.get("strategy_lane", ""),
                "side": side,
                "contract": contract,
                "price": row.get("best_price", ""),
                "edge": row.get("best_edge", ""),
                "weather_core": row.get("weather_core", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "observed_max_c": row.get("observed_max_c", ""),
                "forecast_c": row.get("forecast_c", ""),
                "receiver_bucket": row.get("receiver_bucket", ""),
                "receiver_yes_price": row.get("receiver_yes_price", ""),
                "lower_bucket": row.get("dying_neighbor_bucket", ""),
                "lower_no_price": row.get("dying_neighbor_no_price", ""),
                "paired_cost": "",
                "reason": row.get("shortlist_reason", "") or note,
                "event_url": row.get("official_source_url", ""),
            }
        )
    return out


def from_peak(rows: list[dict[str, str]], generated_at: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    paired_paper_statuses = {"paired_cheap_switch_paper_candidate", "paired_paper_candidate"}
    for row in rows:
        peak_status = row.get("peak_shift_status", "")
        paired_status = row.get("paired_status", "")
        if peak_status not in {"paper_candidate_lower_no", "paper_candidate_receiver_yes", "market_not_caught_up"} and paired_status not in paired_paper_statuses:
            continue
        if row.get("market_timing_status") == "after_market_end":
            continue

        if paired_status in paired_paper_statuses:
            side = "BUY YES + BUY NO"
            contract = f"{row.get('weather_receiver_bucket')} + NO {row.get('lower_neighbor_bucket')}"
            price = row.get("paired_cost", "")
            reason = row.get("paired_reason", "")
            status = "early_pair_gap_paper"
        elif peak_status == "paper_candidate_lower_no":
            side = "BUY NO"
            contract = row.get("lower_neighbor_bucket", "")
            price = row.get("lower_no_price", "")
            reason = row.get("reason", "")
            status = "early_lower_no_gap_paper"
        else:
            side = "BUY YES"
            contract = row.get("weather_receiver_bucket", "")
            price = row.get("receiver_yes_price", "")
            reason = row.get("reason", "")
            status = "early_receiver_yes_gap_paper"

        out.append(
            {
                "schema_version": "1",
                "generated_at_utc": generated_at,
                "source_layer": "peak_shift_detector",
                "status": status,
                "action": "paper",
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "strategy_lane": "paired_adjacent_switch" if paired_status in paired_paper_statuses else peak_status,
                "side": side,
                "contract": contract,
                "price": price,
                "edge": "",
                "weather_core": row.get("weather_core_direction", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "observed_max_c": row.get("observed_max_c", ""),
                "forecast_c": row.get("forecast_c", ""),
                "receiver_bucket": row.get("weather_receiver_bucket", ""),
                "receiver_yes_price": row.get("receiver_yes_price", ""),
                "lower_bucket": row.get("lower_neighbor_bucket", ""),
                "lower_no_price": row.get("lower_no_price", ""),
                "paired_cost": row.get("paired_cost", ""),
                "reason": reason,
                "event_url": row.get("event_url", ""),
            }
        )
    return out


def from_pre_print(rows: list[dict[str, str]], generated_at: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    allowed = {
        "pre_print_pair_strong",
        "pre_print_pair_watch",
        "pre_print_yes_strong",
        "pre_print_yes_watch",
    }
    for row in rows:
        status = row.get("pre_print_status", "")
        if status not in allowed:
            continue
        if row.get("action") not in {"paper", "paper/watch"}:
            continue
        is_pair = str(row.get("pair_type", "")).startswith("YES next + NO")
        out.append(
            {
                "schema_version": "1",
                "generated_at_utc": generated_at,
                "source_layer": "pre_print_watch",
                "status": status,
                "action": "paper",
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "strategy_lane": "pre_print_pair" if is_pair else "pre_print_yes",
                "side": "BUY YES + BUY NO" if is_pair else "BUY YES",
                "contract": (
                    f"{row.get('next_bucket')} + NO {row.get('current_bucket')}"
                    if is_pair
                    else row.get("next_bucket", "")
                ),
                "price": row.get("paired_cost", "") if is_pair else row.get("next_yes_price", ""),
                "edge": "",
                "weather_core": row.get("weather_core_direction", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "observed_max_c": row.get("observed_max_c", ""),
                "forecast_c": row.get("forecast_c", ""),
                "receiver_bucket": row.get("next_bucket", ""),
                "receiver_yes_price": row.get("next_yes_price", ""),
                "lower_bucket": row.get("current_bucket", ""),
                "lower_no_price": row.get("current_no_price", ""),
                "paired_cost": row.get("paired_cost", ""),
                "reason": row.get("reason", ""),
                "event_url": row.get("event_url", ""),
            }
        )
    return out


def dedupe(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    priority = {
        "pre_print_pair_strong": 0,
        "pre_print_yes_strong": 1,
        "pre_print_pair_watch": 2,
        "pre_print_yes_watch": 3,
        "early_pair_gap_paper": 4,
        "early_price_gap_paper": 5,
        "early_lower_no_gap_paper": 6,
        "early_receiver_yes_gap_paper": 7,
        "early_price_gap_review": 8,
    }
    best: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("station", "")), str(row.get("date", "")), str(row.get("side", "")), str(row.get("contract", "")))
        old = best.get(key)
        if old is None or priority.get(str(row.get("status")), 99) < priority.get(str(old.get("status")), 99):
            best[key] = row
    return sorted(
        best.values(),
        key=lambda row: (
            priority.get(str(row.get("status")), 99),
            fnum(row.get("price")) if fnum(row.get("price")) is not None else 99,
            str(row.get("city", "")),
        ),
    )


def write_md(rows: list[dict[str, Any]]) -> None:
    counts = Counter(str(row.get("status", "")) for row in rows)
    lines = [
        f"# Early Price Gap Watch - {DATE}",
        "",
        "Смысл: ловить момент до скачка цены: погода уже дала направление, рынок ещё не закрыл цену.",
        "",
        f"- generated UTC: `{now_utc()}`",
        f"- ранних paper-сигналов: `{len(rows)}`",
        "",
        "## Статусы",
        "",
    ]
    if counts:
        for status, count in counts.most_common():
            lines.append(f"- `{status}`: `{count}`")
    else:
        lines.append("- ранних сигналов сейчас нет")

    lines.extend(["", "## Сейчас Смотреть", ""])
    if not rows:
        lines.append("Сейчас нет чистого раннего paper-сигнала.")
    else:
        lines.append("| Город | Что | Контракт | Цена | Ядро | Почему |")
        lines.append("|---|---|---:|---:|---|---|")
        for row in rows[:20]:
            lines.append(
                "| {city} | {side} | {contract} | {price} | {core} | {reason} |".format(
                    city=row.get("city", ""),
                    side=row.get("side", ""),
                    contract=row.get("contract", ""),
                    price=cents_text(row.get("price", "")),
                    core=row.get("weather_core", ""),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- это не реальные сделки;",
            "- каждый сигнал сначала пишется в paper-журнал;",
            "- если сигнал исчез через 5 минут, это тоже урок: рынок догнал быстро;",
            "- если сигнал повторяется и закрывается в плюс, тогда растим статистику.",
            "",
            "Файлы:",
            "",
            f"- `{OUT_CSV}`",
            f"- `{OUT_MD}`",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    generated_at = now_utc()
    cities = city_index(read_csv(CITY_CSV))
    rows = dedupe(
        from_pre_print(read_csv(PRE_PRINT_CSV), generated_at)
        + from_decision(read_csv(DECISION_CSV), cities, generated_at)
        + from_peak(read_csv(PEAK_CSV), generated_at)
    )
    fields = [
        "schema_version",
        "generated_at_utc",
        "source_layer",
        "status",
        "action",
        "station",
        "city",
        "date",
        "strategy_lane",
        "side",
        "contract",
        "price",
        "edge",
        "weather_core",
        "weather_alignment",
        "observed_max_c",
        "forecast_c",
        "receiver_bucket",
        "receiver_yes_price",
        "lower_bucket",
        "lower_no_price",
        "paired_cost",
        "reason",
        "event_url",
    ]
    write_csv(OUT_CSV, rows, fields)
    write_md(rows)
    print(OUT_CSV)
    print(OUT_MD)


if __name__ == "__main__":
    main()
