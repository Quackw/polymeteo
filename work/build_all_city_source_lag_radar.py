#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")

QUOTE_CACHE = PM / "data/polymarket_connection_quote_cache.json"
DAY_STATE = PM / "data/day_state.json"
DAY_STATE_SHADOW = ROOT / "outputs/weather_day_state_full_shadow.json"
RUN_DATE = datetime.now().astimezone().date().isoformat()

OUT_CSV = ROOT / f"outputs/weather_all_city_source_lag_radar_{RUN_DATE}.csv"
OUT_MD = ROOT / f"outputs/weather_all_city_source_lag_radar_{RUN_DATE}.md"


def latest_file(pattern: str) -> Path:
    out = ROOT / "outputs"
    files = sorted(out.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit(f"missing input file: {pattern}")
    return files[0]


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_guarded_day_state() -> dict:
    current = read_json(DAY_STATE)
    shadow = read_json(DAY_STATE_SHADOW)
    if len(shadow) >= 40 and len(current) < len(shadow):
        merged = dict(shadow)
        merged.update({str(station).upper(): row for station, row in current.items() if isinstance(row, dict)})
        return merged
    return current


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def fnum(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def exact_bucket(label: str) -> int | None:
    text = str(label or "")
    if "≤" in text or "≥" in text or "below" in text.lower() or "higher" in text.lower():
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return int(round(float(match.group(0))))


def whole_bucket(value: object) -> int | None:
    number = fnum(value)
    if number is None:
        return None
    return int(round(number))


def bucket_for_unit(value_c: object, unit: object) -> int | None:
    number = fnum(value_c)
    if number is None:
        return None
    if str(unit or "C").upper() == "F":
        return int(round(number * 9 / 5 + 32))
    return int(round(number))


def index_cockpit() -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in read_csv(latest_file("weather_decision_cockpit_*.csv"))
        if row.get("station") and row.get("date")
    }


def quote_groups() -> dict[tuple[str, str], list[dict]]:
    payload = read_json(QUOTE_CACHE)
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in payload.get("rows", []):
        station = str(row.get("icao") or "")
        date = str(row.get("local_date") or "")
        if station and date:
            groups[(station, date)].append(row)
    return groups


def market_receiver(rows: list[dict]) -> dict[str, object]:
    by_bucket: dict[int, dict[str, object]] = {}
    for row in rows:
        bucket = exact_bucket(str(row.get("bucket_label") or row.get("bucket_c") or ""))
        if bucket is None:
            continue
        yes = fnum(row.get("yes_price"))
        if yes is None and row.get("side") == "YES":
            yes = fnum(row.get("price"))
        if yes is None:
            continue
        current = by_bucket.get(bucket)
        if current is None or yes > float(current["yes_price"]):
            by_bucket[bucket] = {
                "bucket": bucket,
                "yes_price": yes,
                "no_price": fnum(row.get("no_price")),
                "timestamp_utc": row.get("timestamp_utc", ""),
                "city": row.get("city", ""),
                "event_url": row.get("event_url", ""),
                "market_unit": row.get("market_unit", "C"),
            }
    if not by_bucket:
        return {}
    winner = max(by_bucket.values(), key=lambda item: float(item["yes_price"]))
    lower = by_bucket.get(int(winner["bucket"]) - 1, {})
    upper = by_bucket.get(int(winner["bucket"]) + 1, {})
    return {
        "market_receiver_bucket": winner["bucket"],
        "market_receiver_yes": winner["yes_price"],
        "market_timestamp_utc": winner.get("timestamp_utc", ""),
        "market_city": winner.get("city", ""),
        "event_url": winner.get("event_url", ""),
        "market_unit": winner.get("market_unit", "C"),
        "lower_neighbor_bucket": int(winner["bucket"]) - 1,
        "lower_neighbor_yes": lower.get("yes_price", ""),
        "upper_neighbor_bucket": int(winner["bucket"]) + 1,
        "upper_neighbor_yes": upper.get("yes_price", ""),
    }


def classify(row: dict[str, object]) -> tuple[str, str, str]:
    market_bucket = row.get("market_receiver_bucket")
    live_bucket = row.get("live_bucket")
    market_yes = fnum(row.get("market_receiver_yes"))
    source_grade = str(row.get("source_quality_grade") or "")
    live_freshness = str(row.get("live_freshness") or "")
    metar_age = fnum(row.get("metar_age_min"))
    audit_issue = str(row.get("audit_issue") or "")

    if market_bucket in (None, ""):
        return ("no_market_exact_receiver", "нет точного winner-bucket в quote-cache", "ignore")
    if market_yes is None or market_yes < 0.90:
        return ("market_not_locked", "рынок ещё не дал 90%+ одному точному bucket", "watch")
    if live_bucket in (None, ""):
        return ("missing_live_bucket", "нет live-bucket в нашей погодной базе", "repair")
    if int(market_bucket) == int(live_bucket):
        return ("aligned", "рынок и наша база видят один bucket", "ok")

    direction = "market_above_live" if int(market_bucket) > int(live_bucket) else "market_below_live"
    weak_source = source_grade in {"C", "D", ""} or live_freshness not in {"fresh"} or (metar_age is not None and metar_age > 35)
    uncertain_source = weak_source or any(
        marker in audit_issue
        for marker in (
            "ядро дня неясное",
            "прогноз и факт расходятся",
            "METAR повторяется",
            "есть погодные явления",
            "качество источника C",
            "качество источника D",
        )
    )
    if uncertain_source:
        if direction == "market_below_live":
            return (
                "possible_source_noise",
                f"{direction}: рынок={market_bucket}, база={live_bucket}, источник слабый/uncertain; не считать market asleep",
                "trust_market_leader_as_lesson",
            )
        return ("source_lag_suspect", f"{direction}: рынок={market_bucket}, база={live_bucket}, источник слабый/uncertain", "check_official_source")
    return ("bucket_conflict_review", f"{direction}: рынок={market_bucket}, база={live_bucket}", "manual_review")


def build_rows() -> list[dict[str, object]]:
    day_state = read_guarded_day_state()
    cockpit = index_cockpit()
    rows: list[dict[str, object]] = []
    for key, quotes in sorted(quote_groups().items()):
        station, date = key
        market = market_receiver(quotes)
        state = day_state.get(station, {}) if isinstance(day_state.get(station), dict) else {}
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
        metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
        cockpit_row = cockpit.get(key, {})
        live_max = state.get("day_max")
        if live_max is None:
            live_max = cockpit_row.get("observed_max_c", "")
        market_unit = market.get("market_unit", "C")
        row: dict[str, object] = {
            "station": station,
            "city": market.get("market_city") or cockpit_row.get("city", ""),
            "date": date,
            "official_provider": cockpit_row.get("official_provider", ""),
            "official_resolution_station": cockpit_row.get("official_resolution_station", ""),
            "live_max_c": live_max,
            "live_bucket": bucket_for_unit(live_max, market_unit),
            "live_freshness": cockpit_row.get("live_freshness", ""),
            "live_age_minutes": cockpit_row.get("live_age_minutes", ""),
            "source_quality_grade": qc.get("source_quality_grade", ""),
            "observation_trust_score": qc.get("observation_trust_score", ""),
            "metar_age_min": qc.get("metar_age_min") or metar.get("obs_age_min", ""),
            "wu_age_min": qc.get("wu_age_min", ""),
            "wu_metar_delta": qc.get("wu_metar_delta", ""),
            "weather_core": cockpit_row.get("weather_core", ""),
            "audit_issue": cockpit_row.get("audit_issue", ""),
            **market,
        }
        status, reason, action = classify(row)
        row["source_lag_status"] = status
        row["reason"] = reason
        row["next_action"] = action
        rows.append(row)

    severity = {
        "source_lag_suspect": 0,
        "possible_source_noise": 1,
        "bucket_conflict_review": 2,
        "missing_live_bucket": 3,
        "market_not_locked": 4,
        "aligned": 5,
        "no_market_exact_receiver": 6,
    }
    rows.sort(key=lambda r: (severity.get(str(r.get("source_lag_status")), 9), str(r.get("city"))))
    return rows


def write_csv(rows: list[dict[str, object]]) -> None:
    fields = [
        "source_lag_status",
        "next_action",
        "station",
        "city",
        "date",
        "official_provider",
        "market_unit",
        "live_max_c",
        "live_bucket",
        "live_freshness",
        "live_age_minutes",
        "source_quality_grade",
        "metar_age_min",
        "wu_age_min",
        "wu_metar_delta",
        "market_receiver_bucket",
        "market_receiver_yes",
        "lower_neighbor_bucket",
        "lower_neighbor_yes",
        "upper_neighbor_bucket",
        "upper_neighbor_yes",
        "reason",
        "audit_issue",
        "event_url",
    ]
    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_md(rows: list[dict[str, object]]) -> None:
    counts = Counter(str(row.get("source_lag_status")) for row in rows)
    suspects = [row for row in rows if row.get("source_lag_status") == "source_lag_suspect"]
    noise = [row for row in rows if row.get("source_lag_status") == "possible_source_noise"]
    conflicts = [row for row in rows if row.get("source_lag_status") == "bucket_conflict_review"]
    aligned = [row for row in rows if row.get("source_lag_status") == "aligned"]

    lines = [
        f"# Weather All-City Source Lag Radar - {RUN_DATE}",
        "",
        "Смысл: найти Busan-тип ошибки по всем городам: рынок уже выбрал один bucket, а наша live-база держит другой.",
        "",
        "## Счётчики",
        "",
        f"- всего городов с quote-cache: `{len(rows)}`",
        f"- source lag suspect: `{len(suspects)}`",
        f"- possible source noise: `{len(noise)}`",
        f"- bucket conflict review: `{len(conflicts)}`",
        f"- aligned: `{len(aligned)}`",
        f"- market not locked: `{counts['market_not_locked']}`",
        "",
        "## Source-lag suspect",
        "",
    ]
    if suspects:
        lines.append("| Город | База | Рынок | YES | Источник | Возраст | Почему | Действие |")
        lines.append("|---|---:|---:|---:|---|---:|---|---|")
        for row in suspects[:30]:
            lines.append(
                "| {city} | {live} | {market} | {price} | {grade} | {age} | {why} | {action} |".format(
                    city=row.get("city", ""),
                    live=row.get("live_bucket", ""),
                    market=row.get("market_receiver_bucket", ""),
                    price=row.get("market_receiver_yes", ""),
                    grade=row.get("source_quality_grade", ""),
                    age=row.get("live_age_minutes", ""),
                    why=row.get("reason", ""),
                    action=row.get("next_action", ""),
                )
            )
    else:
        lines.append("Нет явных Busan-type расхождений.")

    lines.extend(["", "## Что это значит", ""])
    lines.extend(
        [
            "- `aligned`: рынок и наша база видят один bucket.",
            "- `source_lag_suspect`: рынок уже дал 90%+ другому bucket, а наша база слабая/stale.",
            "- `possible_source_noise`: рынок держит нижний leader, а слабый источник тянет выше; не считать это market asleep.",
            "- для таких строк нельзя брать старый receiver из live-базы;",
            "- сначала нужно проверить официальный settlement source, чаще WU historical.",
            "",
            "## Файлы",
            "",
            f"- `{OUT_MD}`",
            f"- `{OUT_CSV}`",
            "",
        ]
    )
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    rows = build_rows()
    write_csv(rows)
    write_md(rows)
    print(OUT_MD)
    print(OUT_CSV)


if __name__ == "__main__":
    main()
