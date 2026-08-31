#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
OUT = ROOT / "outputs"
DATE = datetime.now().astimezone().date().isoformat()

CITY_PASSPORTS = OUT / f"weather_city_passports_{DATE}.csv"
SOURCE_LAG = OUT / f"weather_source_lag_suspects_wu_web_{DATE}.csv"
WU_WATCH = OUT / f"weather_peak_shift_wu_watch_{DATE}.csv"
QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"

OUT_CSV = OUT / f"weather_peak_shift_detector_{DATE}.csv"
OUT_MD = OUT / f"weather_peak_shift_detector_{DATE}.md"


def latest_file(pattern: str) -> Path:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit(f"missing input file: {pattern}")
    return files[0]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fnum(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def whole(value: object) -> int | None:
    number = fnum(value)
    if number is None:
        return None
    return int(round(number))


def price_text(value: object) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def cents_text(value: object) -> str:
    number = fnum(value)
    if number is None:
        return ""
    cents = number * 100
    return f"{cents:.2f}".rstrip("0").rstrip(".") + "c"


def exact_bucket(label: object) -> int | None:
    text = str(label or "")
    lower = text.lower()
    if "≤" in text or "≥" in text or "below" in lower or "higher" in lower:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return int(round(float(match.group(0))))


def c_to_market_bucket(value_c: object, unit: object) -> int | None:
    number = fnum(value_c)
    if number is None:
        return None
    if str(unit or "C").upper() == "F":
        return int(round(number * 9 / 5 + 32))
    return int(round(number))


def index_rows(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def source_lag_index() -> dict[tuple[str, str], dict[str, str]]:
    rows = read_csv(SOURCE_LAG)
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("official_verdict") == "source_lag_confirmed" and row.get("station") and row.get("date")
    }


def wu_watch_index() -> dict[tuple[str, str], dict[str, str]]:
    rows = read_csv(WU_WATCH)
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("wu_watch_status") in {
            "official_shift_early_gap",
            "official_shift_missed_locked",
            "official_shift_watch",
            "official_shift_no_price_pair",
            "official_aligned",
        }
        and row.get("station")
        and row.get("date")
    }


def quote_groups() -> dict[tuple[str, str], list[dict[str, Any]]]:
    payload = read_json(QUOTE_CACHE)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in payload.get("rows", []):
        station = str(row.get("icao") or "")
        date = str(row.get("local_date") or "")
        if station and date:
            groups[(station, date)].append(row)
    return groups


def exact_quote_map(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for row in rows:
        bucket = exact_bucket(row.get("bucket_label") or row.get("bucket_c"))
        if bucket is None:
            continue
        yes = fnum(row.get("yes_price"))
        no = fnum(row.get("no_price"))
        if yes is None and row.get("side") == "YES":
            yes = fnum(row.get("price"))
        if no is None and row.get("side") == "NO":
            no = fnum(row.get("price"))
        current = out.get(bucket)
        if current is None:
            out[bucket] = {
                "bucket": bucket,
                "yes_price": yes,
                "no_price": no,
                "market_unit": row.get("market_unit", "C"),
                "timestamp_utc": row.get("timestamp_utc", ""),
                "event_url": row.get("event_url", ""),
                "city": row.get("city", ""),
            }
            continue
        if yes is not None:
            current["yes_price"] = yes
        if no is not None:
            current["no_price"] = no
        if row.get("timestamp_utc"):
            current["timestamp_utc"] = row.get("timestamp_utc")
        if row.get("event_url"):
            current["event_url"] = row.get("event_url")
    return out


def market_unit_from_quotes(rows: list[dict[str, Any]]) -> str:
    for row in rows:
        unit = str(row.get("market_unit") or "").upper()
        if unit in {"C", "F"}:
            return unit
    return "C"


def market_receiver(quotes: dict[int, dict[str, Any]]) -> tuple[int | None, float | None]:
    best_bucket: int | None = None
    best_yes: float | None = None
    for bucket, row in quotes.items():
        yes = fnum(row.get("yes_price"))
        if yes is None:
            continue
        if best_yes is None or yes > best_yes:
            best_bucket = bucket
            best_yes = yes
    return best_bucket, best_yes


def classify(row: dict[str, Any]) -> tuple[str, str, str]:
    trust = str(row.get("trust_tier") or "")
    timing = str(row.get("market_timing_status") or "")
    receiver_yes = fnum(row.get("receiver_yes_price"))
    lower_yes = fnum(row.get("lower_yes_price"))
    lower_no = fnum(row.get("lower_no_price"))
    market_receiver_bucket = row.get("market_receiver_bucket")
    weather_bucket = row.get("weather_receiver_bucket")
    peak_shift = str(row.get("peak_shift_detected") or "") == "yes"

    if trust == "T4_QUARANTINE":
        return ("quarantine", "не трогать", "город/источник в карантине")
    if trust == "T3_REPAIR_WEATHER":
        return ("repair_only", "чинить базу", "сначала ремонт погодной базы")
    if trust.startswith("T3") and timing != "after_market_end":
        return ("repair_only", "чинить базу", "сначала ремонт погодной базы")
    if weather_bucket in (None, ""):
        return ("no_weather_bucket", "не трогать", "нет честного погодного bucket")
    if receiver_yes is None:
        return ("no_receiver_price", "не трогать", "нет цены правильного bucket")
    if lower_yes is None or lower_no is None:
        return ("no_lower_price", "не трогать", "нет цены нижнего соседнего bucket")

    market_caught = receiver_yes >= 0.90 and lower_yes <= 0.03
    if timing == "after_market_end" and market_caught:
        return ("missed_locked", "урок", "погода уже сказала, рынок уже догнал")
    if timing == "after_market_end":
        return ("closed_learn_only", "урок", "окно входа уже закрыто")
    if market_caught:
        return ("missed_locked", "урок", "погода уже сказала, рынок уже догнал")
    if market_receiver_bucket not in (None, "") and str(market_receiver_bucket) != str(weather_bucket):
        if int(market_receiver_bucket) > int(weather_bucket):
            return ("market_above_weather_watch", "наблюдать", "рынок ждёт температуру выше текущего факта")
        return ("market_not_caught_up", "paper watch", "рынок ещё не стоит на погодном bucket")
    if peak_shift and lower_no <= 0.35:
        return ("paper_candidate_lower_no", "paper", "нижний bucket уже должен умереть, но NO ещё дешёвый")
    if receiver_yes <= 0.85:
        return ("paper_candidate_receiver_yes", "paper", "правильный bucket ещё не полностью оценён")
    if lower_no <= 0.75:
        return ("watch_lower_no", "наблюдать", "нижний NO не дешёвый, но ещё не закрыт")
    return ("watch_no_edge", "наблюдать", "цена уже не даёт явного paper-входа")


def classify_pair(row: dict[str, Any]) -> tuple[str, str, str]:
    trust = str(row.get("trust_tier") or "")
    timing = str(row.get("market_timing_status") or "")
    receiver_yes = fnum(row.get("receiver_yes_price"))
    lower_yes = fnum(row.get("lower_yes_price"))
    lower_no = fnum(row.get("lower_no_price"))
    weather_bucket = row.get("weather_receiver_bucket")
    market_receiver_bucket = row.get("market_receiver_bucket")
    peak_shift = str(row.get("peak_shift_detected") or "") == "yes"

    if trust == "T4_QUARANTINE":
        return ("paired_blocked", "не трогать", "город/источник в карантине")
    if trust.startswith("T3") and timing != "after_market_end":
        return ("paired_blocked", "чинить базу", "сначала ремонт погодной базы")
    if weather_bucket in (None, ""):
        return ("paired_blocked", "не трогать", "нет честного погодного bucket")
    if receiver_yes is None or lower_no is None:
        return ("paired_no_price", "не трогать", "нет цены для обеих ног пары")
    if not peak_shift and str(market_receiver_bucket) == str(weather_bucket):
        return ("paired_no_switch", "наблюдать", "нет переключения: рынок уже стоит на погодном bucket")

    pair_cost = receiver_yes + lower_no
    locked = receiver_yes >= 0.90 and lower_no >= 0.90 and (lower_yes is None or lower_yes <= 0.03)
    if timing == "after_market_end" and locked:
        return ("paired_missed_locked", "урок", "пара уже закрылась: YES receiver и NO нижнего уже дорогие")
    if timing == "after_market_end":
        return ("paired_closed_learn_only", "урок", "окно входа уже закрыто")
    if pair_cost <= 0.35 and receiver_yes <= 0.20 and lower_no <= 0.20:
        return ("paired_cheap_switch_paper_candidate", "paper", "дешёвая пара перед переоценкой: YES нового bucket + NO старого bucket")
    if pair_cost <= 0.80 and receiver_yes <= 0.45 and lower_no <= 0.45:
        return ("paired_paper_candidate", "paper", "оба плеча пары ещё недорогие")
    if pair_cost <= 1.10 and receiver_yes <= 0.65 and lower_no <= 0.65:
        return ("paired_watch", "наблюдать", "пара видна, но цена уже средняя")
    if locked:
        return ("paired_missed_locked", "урок", "пара уже закрылась: рынок догнал погоду")
    return ("paired_no_edge", "наблюдать", "пара есть, но цена уже не даёт явного преимущества")


def build_rows() -> list[dict[str, Any]]:
    city_rows = read_csv(CITY_PASSPORTS)
    signal = index_rows(read_csv(latest_file("weather_signal_passport_*.csv")))
    source_lags = source_lag_index()
    wu_watch = wu_watch_index()
    quotes_by_key = quote_groups()
    built_at = now_utc()

    rows: list[dict[str, Any]] = []
    for city in city_rows:
        key = (city.get("station", ""), city.get("date", ""))
        quote_rows = quotes_by_key.get(key, [])
        quotes = exact_quote_map(quote_rows)
        unit = market_unit_from_quotes(quote_rows)
        signal_row = signal.get(key, {})
        lag = source_lags.get(key, {})
        wu = wu_watch.get(key, {})

        official_bucket = whole(wu.get("wu_bucket")) or whole(city.get("source_lag_official_bucket")) or c_to_market_bucket(city.get("observed_max_c"), unit)
        original_bucket = whole(wu.get("live_bucket")) or c_to_market_bucket(city.get("source_lag_original_observed_max_c") or city.get("observed_max_c"), unit)
        lower_bucket = official_bucket - 1 if official_bucket is not None else None
        receiver_quote = quotes.get(official_bucket, {}) if official_bucket is not None else {}
        lower_quote = quotes.get(lower_bucket, {}) if lower_bucket is not None else {}
        market_bucket, market_yes = market_receiver(quotes)
        official_watch_shift = (
            wu.get("wu_watch_status", "").startswith("official_shift")
            and original_bucket is not None
            and official_bucket is not None
            and original_bucket != official_bucket
        )
        source_lag_shift = (
            city.get("source_lag_override_status") == "source_lag_override"
            and original_bucket is not None
            and official_bucket is not None
            and original_bucket != official_bucket
        )

        row: dict[str, Any] = {
            "schema_version": "1",
            "generated_at_utc": built_at,
            "station": city.get("station", ""),
            "city": city.get("city", ""),
            "date": city.get("date", ""),
            "trust_tier": city.get("trust_tier", ""),
            "permission": city.get("permission", ""),
            "market_timing_status": signal_row.get("market_timing_status", ""),
            "weather_core_direction": city.get("weather_core_direction", ""),
            "weather_alignment": city.get("weather_alignment", ""),
            "official_provider": city.get("official_provider", ""),
            "official_resolution_station": city.get("official_resolution_station", ""),
            "market_unit": unit,
            "observed_max_c": city.get("observed_max_c", ""),
            "forecast_c": city.get("forecast_c", ""),
            "source_lag_override_status": city.get("source_lag_override_status", ""),
            "source_lag_original_observed_max_c": city.get("source_lag_original_observed_max_c", ""),
            "source_lag_official_max_c": city.get("source_lag_official_max_c", ""),
            "source_lag_first_max_utc": wu.get("wu_first_max_utc", lag.get("wu_first_max_utc", signal_row.get("source_lag_official_first_max_utc", ""))),
            "wu_watch_status": wu.get("wu_watch_status", ""),
            "weather_receiver_bucket": official_bucket if official_bucket is not None else "",
            "original_weather_bucket": original_bucket if original_bucket is not None else "",
            "lower_neighbor_bucket": lower_bucket if lower_bucket is not None else "",
            "market_receiver_bucket": market_bucket if market_bucket is not None else "",
            "market_receiver_yes": price_text(market_yes),
            "receiver_yes_price": price_text(receiver_quote.get("yes_price")),
            "receiver_no_price": price_text(receiver_quote.get("no_price")),
            "lower_yes_price": price_text(lower_quote.get("yes_price")),
            "lower_no_price": price_text(lower_quote.get("no_price")),
            "quote_timestamp_utc": receiver_quote.get("timestamp_utc") or lower_quote.get("timestamp_utc") or "",
            "peak_shift_detected": "yes" if source_lag_shift or official_watch_shift else "no",
            "event_url": receiver_quote.get("event_url") or lower_quote.get("event_url") or city.get("official_source_url", ""),
        }
        receiver_yes_num = fnum(row.get("receiver_yes_price"))
        lower_no_num = fnum(row.get("lower_no_price"))
        if receiver_yes_num is not None and lower_no_num is not None:
            pair_cost = receiver_yes_num + lower_no_num
            row["paired_cost"] = price_text(pair_cost)
            row["paired_receiver_win_pnl"] = price_text(2 - pair_cost)
            row["paired_upper_escape_pnl"] = price_text(1 - pair_cost)
            row["paired_lower_fail_pnl"] = price_text(0 - pair_cost)
        else:
            row["paired_cost"] = ""
            row["paired_receiver_win_pnl"] = ""
            row["paired_upper_escape_pnl"] = ""
            row["paired_lower_fail_pnl"] = ""
        status, action, reason = classify(row)
        paired_status, paired_action, paired_reason = classify_pair(row)
        row["peak_shift_status"] = status
        row["action"] = action
        row["reason"] = reason
        row["paired_status"] = paired_status
        row["paired_action"] = paired_action
        row["paired_reason"] = paired_reason
        if row.get("wu_watch_status") == "official_shift_early_gap":
            row["lesson"] = "ранний WU gap: проверить руками и записать только paper"
        elif paired_status == "paired_missed_locked":
            row["lesson"] = "парный вход был бы раньше: YES правильного bucket + NO нижнего bucket"
        elif status == "missed_locked" and row["peak_shift_detected"] == "yes":
            row["lesson"] = "нужен более ранний official/WU peak-check: сейчас цена уже закрылась"
        elif status.startswith("paper_candidate"):
            row["lesson"] = "paper only: записать вход, причину, цену и закрыть исход"
        elif status == "market_not_caught_up":
            row["lesson"] = "проверить руками/бумагой: погода впереди рынка"
        else:
            row["lesson"] = ""
        rows.append(row)

    priority = {
        "paper_candidate_lower_no": 0,
        "paper_candidate_receiver_yes": 1,
        "market_not_caught_up": 2,
        "missed_locked": 3,
        "watch_lower_no": 4,
        "closed_learn_only": 5,
        "repair_only": 6,
        "quarantine": 7,
    }
    rows.sort(key=lambda item: (priority.get(str(item.get("peak_shift_status")), 9), str(item.get("city"))))
    return rows


def write_md(rows: list[dict[str, Any]]) -> None:
    counts = Counter(str(row.get("peak_shift_status", "")) for row in rows)
    paired_counts = Counter(str(row.get("paired_status", "")) for row in rows)
    paper = [row for row in rows if str(row.get("peak_shift_status", "")).startswith("paper_candidate")]
    paired_paper_statuses = {"paired_cheap_switch_paper_candidate", "paired_paper_candidate"}
    paired_paper = [row for row in rows if row.get("paired_status") in paired_paper_statuses]
    market_gap = [row for row in rows if row.get("peak_shift_status") == "market_not_caught_up"]
    market_above = [row for row in rows if row.get("peak_shift_status") == "market_above_weather_watch"]
    missed = [row for row in rows if row.get("peak_shift_status") == "missed_locked"]
    paired_missed = [row for row in rows if row.get("paired_status") == "paired_missed_locked"]
    source_lag_missed = [row for row in missed if row.get("peak_shift_detected") == "yes"]

    lines = [
        f"# Weather Peak Shift Detector - {DATE}",
        "",
        "Смысл: ловить момент, когда погода уже перевела день в новый bucket, а рынок ещё не успел полностью переоценить YES/NO.",
        "",
        "## Сводка",
        "",
        f"- всего городов: `{len(rows)}`",
        f"- paper-кандидаты сейчас: `{len(paper)}`",
        f"- рынок ниже погоды / не догнал: `{len(market_gap)}`",
        f"- рынок выше текущей погоды / ждёт прогрев: `{len(market_above)}`",
        f"- опоздали / рынок уже догнал: `{len(missed)}`",
        f"- парные paper-кандидаты YES receiver + NO lower: `{len(paired_paper)}`",
        f"- парные уроки / уже закрылись: `{len(paired_missed)}`",
        f"- из них source-lag уроков: `{len(source_lag_missed)}`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## Статусы Парной Сделки", ""])
    for status, count in paired_counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## Paper Сейчас", ""])
    if not paper:
        lines.append("Сейчас чистых paper-входов нет.")
    else:
        lines.append("| Город | Что | Bucket | YES | Нижний NO | Почему |")
        lines.append("|---|---|---:|---:|---:|---|")
        for row in paper[:20]:
            lines.append(
                "| {city} | {status} | {bucket} | {yes} | {no} | {reason} |".format(
                    city=row.get("city", ""),
                    status=row.get("peak_shift_status", ""),
                    bucket=row.get("weather_receiver_bucket", ""),
                    yes=cents_text(row.get("receiver_yes_price", "")),
                    no=cents_text(row.get("lower_no_price", "")),
                    reason=row.get("reason", ""),
                )
            )

    lines.extend(["", "## Парная Сделка", ""])
    lines.append("Идея: одновременно смотреть `YES правильного bucket` и `NO нижнего bucket`.")
    lines.append("")
    if not paired_paper:
        lines.append("Сейчас чистой парной paper-сделки нет.")
    else:
        lines.append("| Город | Статус | Receiver | YES | Нижний | NO нижнего | Цена пары | Если receiver | Если выше | Если ниже |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for row in paired_paper[:20]:
            lines.append(
                "| {city} | {status} | {receiver} | {yes} | {lower} | {no} | {cost} | {win} | {upper} | {lower_fail} |".format(
                    city=row.get("city", ""),
                    status=row.get("paired_status", ""),
                    receiver=row.get("weather_receiver_bucket", ""),
                    yes=cents_text(row.get("receiver_yes_price", ""),
                    ),
                    lower=row.get("lower_neighbor_bucket", ""),
                    no=cents_text(row.get("lower_no_price", "")),
                    cost=cents_text(row.get("paired_cost", "")),
                    win=cents_text(row.get("paired_receiver_win_pnl", "")),
                    upper=cents_text(row.get("paired_upper_escape_pnl", "")),
                    lower_fail=cents_text(row.get("paired_lower_fail_pnl", "")),
                )
            )

    lines.extend(["", "## Где Мы Опоздали", ""])
    if not missed:
        lines.append("Опозданий по этому слою сейчас нет.")
    else:
        lines.append("| Город | Было | Стало | Первый максимум UTC | YES правильного | NO нижнего | Урок |")
        lines.append("|---|---:|---:|---|---:|---:|---|")
        for row in missed[:25]:
            lines.append(
                "| {city} | {old} | {new} | {first} | {yes} | {no} | {lesson} |".format(
                    city=row.get("city", ""),
                    old=row.get("original_weather_bucket", ""),
                    new=row.get("weather_receiver_bucket", ""),
                    first=row.get("source_lag_first_max_utc", ""),
                    yes=cents_text(row.get("receiver_yes_price", "")),
                    no=cents_text(row.get("lower_no_price", "")),
                    lesson=row.get("lesson") or row.get("reason", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило",
            "",
            "1. Сначала официальный погодный максимум.",
            "2. Потом проверка: bucket изменился или нет.",
            "3. Потом соседняя пара: правильный YES и NO нижнего bucket.",
            "4. Парная сделка считается отдельно: YES правильного bucket + NO нижнего bucket.",
            "5. Сильный парный paper: YES нового bucket до 20c, NO старого bucket до 20c, вместе до 35c.",
            "6. Если рынок уже 90c+ на правильном bucket и нижний YES почти 0, это урок, не вход.",
            "7. Если цена ещё не догнала, только paper. Деньги по-прежнему выключены.",
            "",
            "Файлы:",
            "",
            f"- `{OUT_CSV}`",
            f"- `{OUT_MD}`",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows = build_rows()
    fields = [
        "schema_version",
        "generated_at_utc",
        "station",
        "city",
        "date",
        "trust_tier",
        "permission",
        "market_timing_status",
        "weather_core_direction",
        "weather_alignment",
        "official_provider",
        "official_resolution_station",
        "market_unit",
        "observed_max_c",
        "forecast_c",
        "source_lag_override_status",
        "source_lag_original_observed_max_c",
        "source_lag_official_max_c",
        "source_lag_first_max_utc",
        "wu_watch_status",
        "original_weather_bucket",
        "weather_receiver_bucket",
        "lower_neighbor_bucket",
        "market_receiver_bucket",
        "market_receiver_yes",
        "receiver_yes_price",
        "receiver_no_price",
        "lower_yes_price",
        "lower_no_price",
        "paired_cost",
        "paired_receiver_win_pnl",
        "paired_upper_escape_pnl",
        "paired_lower_fail_pnl",
        "paired_status",
        "paired_action",
        "paired_reason",
        "quote_timestamp_utc",
        "peak_shift_detected",
        "peak_shift_status",
        "action",
        "reason",
        "lesson",
        "event_url",
    ]
    write_csv(OUT_CSV, rows, fields)
    write_md(rows)
    print(OUT_CSV)
    print(OUT_MD)


if __name__ == "__main__":
    main()
