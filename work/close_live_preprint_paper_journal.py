#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from weather_market_bucket import resolution_bucket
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

JOURNAL_CSV = OUT / "weather_live_preprint_paper_journal.csv"
CLOSEOUT_CSV = OUT / f"weather_live_preprint_closeout_{RUN_DATE}.csv"
CLOSEOUT_MD = OUT / f"weather_live_preprint_closeout_{RUN_DATE}.md"
CLOSEOUT_JSON = OUT / f"weather_live_preprint_closeout_{RUN_DATE}.json"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_csv(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def journal_outcome_status(closeout_status: str) -> str:
    if closeout_status in {"overshot_yes_loss", "overshot_yes_loss_no_helped"}:
        return "closed_loss_overshot"
    if closeout_status == "provisional_exact_hit":
        return "provisional_exact_hit"
    if closeout_status == "target_printed_day_still_alive":
        return "open_target_printed_day_still_alive"
    if closeout_status == "needs_weather_fact":
        return "open_needs_weather_fact"
    return "open_pending_outcome"


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "missing_for_current_day", "not_live_day"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number * 100:.2f}".rstrip("0").rstrip(".") + "c"


def key(row: dict[str, str]) -> tuple[str, str]:
    return row.get("station", ""), row.get("date", "")


def index_latest(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        if key(row) != ("", ""):
            out[key(row)] = row
    return out


def market_bucket_from_sources(
    city: dict[str, str],
    pult: dict[str, str],
    wu: dict[str, str],
) -> tuple[int | None, str, str, str, str, str]:
    wu_bucket = fnum(wu.get("wu_bucket"))
    wu_max = wu.get("wu_max", "")
    if (
        wu_bucket is not None
        and wu.get("official_date_match") == "yes"
        and wu.get("wu_status") == "OK"
    ):
        return (
            int(round(wu_bucket)),
            wu_max,
            "official_wu_historical",
            "0",
            pult.get("weather_core_direction", city.get("weather_core_direction", "")),
            "WU",
        )

    source_lag_bucket = fnum(pult.get("source_lag_official_bucket"))
    if source_lag_bucket is not None:
        return (
            int(round(source_lag_bucket)),
            pult.get("source_lag_official_max_c", ""),
            pult.get("observed_freshness_corrected", city.get("observed_freshness", "")),
            pult.get("observed_age_minutes_corrected", city.get("observed_age_minutes", "")),
            pult.get("weather_core_direction", city.get("weather_core_direction", "")),
            "source_lag_official",
        )

    bucket = fnum(pult.get("current_bucket"))
    if bucket is not None:
        return (
            int(round(bucket)),
            city.get("observed_max_c", pult.get("observed_max_c", "")),
            pult.get("observed_freshness_corrected", city.get("observed_freshness", "")),
            pult.get("observed_age_minutes_corrected", city.get("observed_age_minutes", "")),
            pult.get("weather_core_direction", city.get("weather_core_direction", "")),
            "live_pult",
        )
    observed = fnum(city.get("observed_max_c"))
    if observed is not None:
        return (
            resolution_bucket(
                observed,
                station=city.get("station", ""),
                resolution_rule=city.get("official_resolution_rule", ""),
            ),
            city.get("observed_max_c", ""),
            city.get("observed_freshness", ""),
            city.get("observed_age_minutes", ""),
            city.get("weather_core_direction", ""),
            "city_passport",
        )
    return None, "", "", "", "", ""


def classify_outcome(
    signal: dict[str, str],
    city: dict[str, str],
    pult: dict[str, str],
    wu: dict[str, str],
) -> tuple[str, str]:
    target = fnum(signal.get("next_bucket"))
    observed_bucket, *_ = market_bucket_from_sources(city, pult, wu)
    freshness = pult.get("observed_freshness_corrected") or city.get("observed_freshness", "")
    timing = pult.get("market_timing_status") or city.get("market_timing_status", "")

    if target is None or observed_bucket is None:
        return ("needs_weather_fact", "нет нормального факта для проверки")

    target_i = int(round(target))
    closed_hint = timing in {"after_market_end", "after_local_day_end", "closed", "historical_or_closed"}

    if observed_bucket < target_i:
        return ("open_not_printed", f"пока максимум {observed_bucket}, цель {target_i} ещё не напечаталась")
    if observed_bucket == target_i:
        if closed_hint:
            return ("provisional_exact_hit", f"цель {target_i} уже напечаталась; нужен официальный финал")
        return ("target_printed_day_still_alive", f"цель {target_i} напечаталась, но день ещё может уйти выше")

    if "pair" in signal.get("status", ""):
        return ("overshot_yes_loss_no_helped", f"день ушёл выше {target_i}; YES exact под риском/убытком, NO current помог")
    return ("overshot_yes_loss", f"день ушёл выше цели {target_i}; для YES exact это плохой сценарий")


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    journal_rows = read_csv(JOURNAL_CSV)
    city_path = latest_file("weather_city_passports_*.csv")
    pult_path = latest_file("weather_live_preprint_pult_*.csv")
    wu_path = latest_file("weather_peak_shift_wu_watch_*.csv")
    city_by_key = index_latest(read_csv(city_path))
    pult_by_key = index_latest(read_csv(pult_path))
    wu_by_key = index_latest(read_csv(wu_path))

    rows: list[dict[str, Any]] = []
    for signal in journal_rows:
        city = city_by_key.get(key(signal), {})
        pult = pult_by_key.get(key(signal), {})
        wu = wu_by_key.get(key(signal), {})
        outcome, note = classify_outcome(signal, city, pult, wu)
        latest_bucket, latest_max, latest_freshness, latest_age, latest_core, latest_source = market_bucket_from_sources(
            city, pult, wu
        )
        target = signal.get("next_bucket", "")
        rows.append(
            {
                "signal_key": signal.get("signal_key", ""),
                "first_seen_utc": signal.get("first_seen_utc", ""),
                "station": signal.get("station", ""),
                "city": signal.get("city", ""),
                "date": signal.get("date", ""),
                "signal_status": signal.get("status", ""),
                "entry_price": signal.get("next_yes_price", ""),
                "entry_price_cents": cents(signal.get("next_yes_price", "")),
                "current_bucket_at_entry": signal.get("current_bucket", ""),
                "target_bucket": target,
                "latest_observed_bucket": latest_bucket if latest_bucket is not None else "",
                "latest_observed_max_c": latest_max,
                "latest_freshness": latest_freshness,
                "latest_age_minutes": latest_age,
                "latest_core": latest_core,
                "latest_fact_source": latest_source,
                "outcome_status": outcome,
                "outcome_note": note,
                "event_url": signal.get("event_url", ""),
            }
        )

    meta = {
        "generated_at_utc": now_utc(),
        "journal": str(JOURNAL_CSV),
        "city_file": str(city_path or ""),
        "pult_file": str(pult_path or ""),
        "wu_file": str(wu_path or ""),
        "signals": len(rows),
    }
    return rows, meta


FIELDS = [
    "signal_key",
    "first_seen_utc",
    "station",
    "city",
    "date",
    "signal_status",
    "entry_price",
    "entry_price_cents",
    "current_bucket_at_entry",
    "target_bucket",
    "latest_observed_bucket",
    "latest_observed_max_c",
    "latest_freshness",
    "latest_age_minutes",
    "latest_core",
    "latest_fact_source",
    "outcome_status",
    "outcome_note",
    "event_url",
]


def write_md(rows: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    counts = Counter(str(row.get("outcome_status", "")) for row in rows)
    city_counts = Counter(str(row.get("city", "")) for row in rows)

    lines = [
        f"# Live Pre-Print Closeout - {RUN_DATE}",
        "",
        "Смысл: закрыть paper-сигналы сторожа. Это не финальный settlement, а честный текущий разбор.",
        "",
        f"- generated UTC: `{meta.get('generated_at_utc')}`",
        f"- сигналов: `{len(rows)}`",
        f"- journal: `{Path(str(meta.get('journal') or '')).name}`",
        f"- weather: `{Path(str(meta.get('city_file') or '')).name}`",
        f"- pult: `{Path(str(meta.get('pult_file') or '')).name}`",
        "",
        "## Итог Сейчас",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## По Городам", ""])
    for city, count in city_counts.most_common():
        lines.append(f"- {city}: `{count}`")

    lines.extend(["", "## Сигналы", ""])
    if not rows:
        lines.append("Сигналов для закрытия нет.")
    else:
        lines.append("| Город | Вход | Цель | Сейчас | Статус | Урок |")
        lines.append("|---|---:|---:|---:|---|---|")
        for row in rows:
            lines.append(
                "| {city} | {price} | {target} | {latest} | {status} | {note} |".format(
                    city=row.get("city", ""),
                    price=row.get("entry_price_cents", ""),
                    target=row.get("target_bucket", ""),
                    latest=row.get("latest_observed_bucket", ""),
                    status=row.get("outcome_status", ""),
                    note=row.get("outcome_note", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Правило Чтения",
            "",
            "- `provisional_exact_hit`: цель уже напечаталась, но нужен официальный финал.",
            "- `target_printed_day_still_alive`: хороший ранний сигнал, но есть риск перескока выше.",
            "- `open_not_printed`: вход пока не доказан.",
            "- `overshot_yes_loss`: погода пошла выше нашего bucket, это главный риск дешёвого YES.",
            "- `overshot_yes_loss_no_helped`: для пары YES+NO часть риска страховал NO current.",
            "",
            "Файлы:",
            "",
            f"- `{CLOSEOUT_CSV}`",
            f"- `{CLOSEOUT_JSON}`",
        ]
    )
    CLOSEOUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def update_journal_with_closeout(rows: list[dict[str, Any]]) -> None:
    journal_rows = read_csv(JOURNAL_CSV)
    closeout_by_key = {row.get("signal_key", ""): row for row in rows}
    if not journal_rows:
        return

    existing_fields = list(journal_rows[0].keys())
    extra_fields = [
        "closeout_status",
        "closeout_note",
        "latest_observed_bucket",
        "latest_observed_max_c",
        "latest_freshness",
        "latest_age_minutes",
        "latest_fact_source",
        "closeout_checked_at_utc",
    ]
    fields = existing_fields + [field for field in extra_fields if field not in existing_fields]
    checked_at = now_utc()

    for journal_row in journal_rows:
        closeout = closeout_by_key.get(journal_row.get("signal_key", ""))
        if not closeout:
            continue
        closeout_status = str(closeout.get("outcome_status", ""))
        journal_row["outcome_status"] = journal_outcome_status(closeout_status)
        journal_row["closeout_status"] = closeout_status
        journal_row["closeout_note"] = str(closeout.get("outcome_note", ""))
        journal_row["latest_observed_bucket"] = str(closeout.get("latest_observed_bucket", ""))
        journal_row["latest_observed_max_c"] = str(closeout.get("latest_observed_max_c", ""))
        journal_row["latest_freshness"] = str(closeout.get("latest_freshness", ""))
        journal_row["latest_age_minutes"] = str(closeout.get("latest_age_minutes", ""))
        journal_row["latest_fact_source"] = str(closeout.get("latest_fact_source", ""))
        journal_row["closeout_checked_at_utc"] = checked_at

    write_csv(JOURNAL_CSV, journal_rows, fields)


def main() -> None:
    rows, meta = build_rows()
    write_csv(CLOSEOUT_CSV, rows, FIELDS)
    write_json(CLOSEOUT_JSON, {"meta": meta, "rows": rows})
    write_md(rows, meta)
    update_journal_with_closeout(rows)
    print(CLOSEOUT_CSV)
    print(CLOSEOUT_MD)
    print(CLOSEOUT_JSON)


if __name__ == "__main__":
    main()
