#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WORK_DIR = Path(__file__).resolve().parent
if str(WORK_DIR) not in sys.path:
    sys.path.insert(0, str(WORK_DIR))

from temperature_units import canonical_temperature, market_unit_for_station, to_market_unit


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"

DATE = datetime.now().astimezone().date().isoformat()

COCKPIT = OUT / f"weather_decision_cockpit_{DATE}.csv"
AUDIT = OUT / f"weather_all_cities_conditions_audit_{DATE}.csv"
SOURCE_LAG = OUT / f"weather_source_lag_suspects_wu_web_{DATE}.csv"
PEAK_SHIFT_WU = OUT / f"weather_peak_shift_wu_watch_{DATE}.csv"
PAPER_JOURNAL = OUT / f"weather_decision_paper_journal_{DATE}.csv"

CITY_PASSPORT_CSV = OUT / f"weather_city_passports_{DATE}.csv"
CITY_PASSPORT_JSON = OUT / f"weather_city_passports_{DATE}.json"
CITY_PASSPORT_MD = OUT / f"weather_city_passports_{DATE}.md"
TRUST_TIERS_CSV = OUT / f"weather_city_trust_tiers_{DATE}.csv"
TRUST_TIERS_MD = OUT / f"weather_city_trust_tiers_{DATE}.md"
DAILY_REPLAY_CSV = OUT / f"weather_daily_replay_{DATE}.csv"
DAILY_REPLAY_MD = OUT / f"weather_daily_replay_{DATE}.md"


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


def key(row: dict[str, str]) -> tuple[str, str]:
    return row.get("station", ""), row.get("date", "")


def index_rows(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {key(row): row for row in rows if key(row) != ("", "")}


def paper_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], list[dict[str, str]]]:
    out: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in rows:
        out.setdefault(key(row), []).append(row)
    return out


def source_lag_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        key(row): row
        for row in rows
        if row.get("official_verdict") == "source_lag_confirmed" and key(row) != ("", "")
    }


def wu_official_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        key(row): row
        for row in rows
        if row.get("official_date_match") == "yes"
        and row.get("wu_status") == "OK"
        and row.get("wu_max")
        and row.get("wu_bucket")
        and key(row) != ("", "")
    }


def has_text(row: dict[str, str], field: str) -> bool:
    return bool(str(row.get(field, "")).strip())


def source_anomaly(row: dict[str, str]) -> str:
    station = row.get("station", "")
    provider = row.get("official_provider", "")
    resolution_station = row.get("official_resolution_station", "")
    url = row.get("official_source_url", "")
    notes: list[str] = []
    if row.get("official_source_status") != "confirmed":
        notes.append("official source not confirmed")
    if row.get("source_conflict") == "yes":
        notes.append("source conflict")
    if resolution_station and station and resolution_station != station:
        notes.append(f"station mismatch {resolution_station}!={station}")
    if provider not in {"Wunderground", "NOAA", "Hong Kong Observatory"}:
        notes.append(f"unknown provider {provider}")
    if not url:
        notes.append("missing source url")
    return "; ".join(notes)


def trust_tier(row: dict[str, str], audit: dict[str, str]) -> tuple[str, str, str]:
    anomaly = source_anomaly(row)
    freshness = row.get("observed_freshness", "")
    decision = row.get("decision", "")
    audit_status = audit.get("audit_status", row.get("audit_status", ""))
    grade = row.get("source_quality_grade", "")
    source_override = row.get("source_lag_override_status") in {
        "source_lag_override",
        "wu_official_fact_override",
        "wu_official_fallback",
    }
    phase = row.get("time_of_day_phase", "")
    core_state = row.get("weather_core_state", "")
    waiting_local_day = audit_status == "waiting" or core_state == "PRE_SUNRISE" or phase in {"night", "late_night"}

    if anomaly:
        return ("T4_QUARANTINE", "quarantine", anomaly)
    if freshness in {"missing", "historical_or_closed", ""} or decision in {"STOP_LIVE_FACT", "STOP_STALE_FACT"}:
        return ("T3_REPAIR_LIVE_FACT", "repair", "live fact is missing/stale")
    if waiting_local_day and grade != "D":
        return ("T1_WAIT_LOCAL_DAY", "wait_local_day", "local weather day has not started")
    if source_override:
        return ("T2_OFFICIAL_OVERRIDE", "manual_replay_only", "official WU corrected stale live base")
    if decision.startswith("STOP") or audit_status == "red" or grade == "D":
        return ("T3_REPAIR_WEATHER", "repair", row.get("why") or audit.get("main_issue", "weather base needs repair"))
    if grade == "C" or audit_status == "yellow":
        return ("T1_MANUAL_WATCH", "watch_only", audit.get("main_issue", "quality C/manual control"))
    if row.get("full_entry_status") == "paper_entry_candidate" or decision in {"PAPER_READY", "PAPER_REVIEW"}:
        return ("T0_PAPER_ELIGIBLE", "paper_only", "clean enough for paper, not money")
    return ("T1_WATCH", "watch_only", "clean enough to watch, no edge permission")


def replay_verdict(row: dict[str, str], source_lag: dict[str, str]) -> tuple[str, str]:
    decision = row.get("decision", "")
    source_override = row.get("source_lag_override_status") in {
        "source_lag_override",
        "wu_official_fact_override",
        "wu_official_fallback",
    }
    if source_override or source_lag:
        old = row.get("source_lag_original_observed_max_c") or source_lag.get("live_bucket", "")
        new = row.get("source_lag_official_max_c") or source_lag.get("wu_max", "")
        return ("source_lag_found", f"official WU changed fact {old} -> {new}")
    if decision.startswith("STOP"):
        return ("blocked_correctly", row.get("why", "system blocked before paper"))
    if decision in {"PAPER_READY", "PAPER_REVIEW"}:
        return ("paper_case_to_track", "needs outcome closeout")
    if row.get("adjacent_switch_status") in {"missed_locked", "closed_watch"}:
        return ("market_already_moved", row.get("adjacent_switch_reason", "market moved before entry"))
    return ("watch_only", row.get("why", "no paper edge"))


def with_wu_official_fact(row: dict[str, str], wu_row: dict[str, str]) -> dict[str, str]:
    if not wu_row:
        return row
    wu_max = str(wu_row.get("wu_max", "")).strip()
    wu_bucket = str(wu_row.get("wu_bucket", "")).strip()
    if not wu_max or not wu_bucket:
        return row

    out = dict(row)
    market_unit = market_unit_for_station(out.get("station"), out.get("market_temperature_unit"))
    typed = canonical_temperature(
        wu_max,
        station=out.get("station"),
        source_unit=wu_row.get("wu_unit") or market_unit,
        market_unit=market_unit,
    )
    if typed["value_c"] is None:
        return row
    original_max = str(out.get("observed_max_c", "")).strip()
    out["market_temperature_unit"] = market_unit
    out["observed_max_c"] = str(typed["value_c"])
    out["observed_max_market_unit"] = str(typed["native_value"])
    out["observed_freshness"] = "official_wu_historical"
    out["observed_age_minutes"] = "0"
    out["source_lag_official_max_c"] = str(typed["value_c"])
    out["source_lag_official_native_value"] = str(typed["native_value"])
    out["source_lag_official_native_unit"] = typed["native_unit"]
    out["source_lag_official_bucket"] = wu_bucket
    if original_max and original_max != wu_max:
        out["source_lag_override_status"] = "wu_official_fact_override"
        out["source_lag_original_observed_max_c"] = original_max
    return out


def build_city_rows() -> list[dict[str, Any]]:
    passport_rows = read_csv(latest_file("weather_signal_passport_*.csv"))
    cockpit = index_rows(read_csv(COCKPIT))
    audits = index_rows(read_csv(AUDIT))
    source_lags = source_lag_index(read_csv(SOURCE_LAG))
    wu_officials = wu_official_index(read_csv(PEAK_SHIFT_WU))
    papers = paper_index(read_csv(PAPER_JOURNAL))

    rows: list[dict[str, Any]] = []
    for passport in sorted(passport_rows, key=lambda r: (r.get("city", ""), r.get("station", ""))):
        k = key(passport)
        cockpit_row = cockpit.get(k, {})
        audit = audits.get(k, {})
        source_lag = source_lags.get(k, {})
        combined = with_wu_official_fact({**passport, **cockpit_row}, wu_officials.get(k, {}))
        override_status = combined.get("source_lag_override_status", "")
        freshness = (
            combined.get("observed_freshness", "")
            if override_status in {"source_lag_override", "wu_official_fact_override", "wu_official_fallback"}
            else combined.get("live_freshness") or combined.get("observed_freshness", "")
        )
        observed_age = (
            combined.get("observed_age_minutes", "")
            if override_status in {"source_lag_override", "wu_official_fact_override", "wu_official_fallback"}
            else combined.get("live_age_minutes") or combined.get("observed_age_minutes", "")
        )
        tier, permission, tier_reason = trust_tier(combined, audit)
        replay_status, replay_reason = replay_verdict(combined, source_lag)
        paper_items = papers.get(k, [])
        paper_status = ", ".join(item.get("status", "") for item in paper_items if item.get("status"))

        rows.append(
            {
                "schema_version": "1",
                "generated_at_utc": now_utc(),
                "station": passport.get("station", ""),
                "city": passport.get("city", ""),
                "date": passport.get("date", ""),
                "trust_tier": tier,
                "permission": permission,
                "trust_reason": tier_reason,
                "decision": combined.get("decision", ""),
                "action_now": combined.get("action_now", ""),
                "official_provider": combined.get("official_provider", ""),
                "official_resolution_station": combined.get("official_resolution_station", ""),
                "official_source_status": combined.get("official_source_status", ""),
                "source_anomaly": source_anomaly(combined),
                "observed_max_c": combined.get("observed_max_c", ""),
                "market_temperature_unit": combined.get("market_temperature_unit", market_unit_for_station(passport.get("station"))),
                "observed_max_market_unit": combined.get(
                    "observed_max_market_unit",
                    to_market_unit(combined.get("observed_max_c"), market_unit_for_station(passport.get("station"))),
                ),
                "forecast_c": combined.get("forecast_c", ""),
                "observed_freshness": freshness,
                "observed_age_minutes": observed_age,
                "source_lag_override_status": combined.get("source_lag_override_status", ""),
                "source_lag_original_observed_max_c": combined.get("source_lag_original_observed_max_c", ""),
                "source_lag_official_max_c": combined.get("source_lag_official_max_c", ""),
                "source_lag_official_native_value": combined.get("source_lag_official_native_value", ""),
                "source_lag_official_native_unit": combined.get("source_lag_official_native_unit", ""),
                "source_lag_official_bucket": combined.get("source_lag_official_bucket", ""),
                "weather_alignment": combined.get("weather_alignment", ""),
                "weather_core_direction": combined.get("weather_core_direction", ""),
                "weather_core_state": combined.get("weather_core_state", ""),
                "time_of_day_phase": combined.get("time_of_day_phase", ""),
                "remaining_gain_c": combined.get("remaining_gain_c", ""),
                "source_quality_grade": combined.get("source_quality_grade", ""),
                "audit_status": audit.get("audit_status", cockpit_row.get("audit_status", "")),
                "audit_issue": audit.get("main_issue", cockpit_row.get("audit_issue", "")),
                "market_price_status": combined.get("market_price_status", ""),
                "strategy_lane": combined.get("strategy_lane", ""),
                "best_contract": combined.get("best_contract", combined.get("best_contract_seen", "")),
                "best_price": combined.get("best_price", combined.get("best_market_p_seen", "")),
                "adjacent_switch_status": combined.get("adjacent_switch_status", ""),
                "receiver_bucket": combined.get("receiver_bucket", ""),
                "dying_neighbor_bucket": combined.get("dying_neighbor_bucket", ""),
                "replay_status": replay_status,
                "replay_reason": replay_reason,
                "paper_status": paper_status,
                "official_source_url": combined.get("official_source_url", ""),
            }
        )
    return rows


def write_city_passports(rows: list[dict[str, Any]]) -> None:
    fields = list(rows[0].keys()) if rows else []
    write_csv(CITY_PASSPORT_CSV, rows, fields)
    write_json(
        CITY_PASSPORT_JSON,
        {
            "schema_version": 1,
            "generated_at_utc": now_utc(),
            "date": DATE,
            "rows": rows,
        },
    )

    counts = Counter(str(row.get("trust_tier", "")) for row in rows)
    lines = [
        f"# Weather City Passports - {DATE}",
        "",
        "Это постоянный паспорт города на день: источник, факт, доверие, решение, replay.",
        "",
        "## Сводка",
        "",
        f"- всего городов: `{len(rows)}`",
    ]
    for tier, count in counts.most_common():
        lines.append(f"- `{tier}`: `{count}`")
    lines.extend(["", "## Паспорт", ""])
    lines.append("| Город | Tier | Факт | Источник | Решение | Replay | Причина |")
    lines.append("|---|---|---:|---|---|---|---|")
    for row in rows:
        source = f"{row.get('official_provider', '')}/{row.get('official_resolution_station', '')}".strip("/")
        lines.append(
            "| {city} | {tier} | {obs} | {source} | {decision} | {replay} | {reason} |".format(
                city=row.get("city", ""),
                tier=row.get("trust_tier", ""),
                obs=row.get("observed_max_c", ""),
                source=source,
                decision=row.get("decision", ""),
                replay=row.get("replay_status", ""),
                reason=row.get("trust_reason", ""),
            )
        )
    lines.extend(["", "Файлы:", "", f"- `{CITY_PASSPORT_CSV}`", f"- `{CITY_PASSPORT_JSON}`"])
    CITY_PASSPORT_MD.write_text("\n".join(lines), encoding="utf-8")


def write_trust_tiers(rows: list[dict[str, Any]]) -> None:
    fields = [
        "trust_tier",
        "permission",
        "station",
        "city",
        "date",
        "trust_reason",
        "decision",
        "observed_freshness",
        "source_quality_grade",
        "source_lag_override_status",
        "source_anomaly",
        "audit_status",
        "audit_issue",
        "official_provider",
        "official_resolution_station",
    ]
    sorted_rows = sorted(rows, key=lambda r: (str(r.get("trust_tier", "")), str(r.get("city", ""))))
    write_csv(TRUST_TIERS_CSV, sorted_rows, fields)

    groups: dict[str, list[dict[str, Any]]] = {}
    for row in sorted_rows:
        groups.setdefault(str(row.get("trust_tier", "")), []).append(row)

    lines = [
        f"# Weather City Trust Tiers - {DATE}",
        "",
        "Уровни доверия не дают разрешение на деньги. Они говорят, насколько чиста база города.",
        "",
    ]
    for tier, items in groups.items():
        lines.append(f"## {tier} ({len(items)})")
        lines.append("")
        lines.append("| Город | Permission | Решение | Почему |")
        lines.append("|---|---|---|---|")
        for row in items:
            lines.append(
                "| {city} | {permission} | {decision} | {reason} |".format(
                    city=row.get("city", ""),
                    permission=row.get("permission", ""),
                    decision=row.get("decision", ""),
                    reason=row.get("trust_reason", ""),
                )
            )
        lines.append("")
    lines.extend(["Файл:", "", f"- `{TRUST_TIERS_CSV}`"])
    TRUST_TIERS_MD.write_text("\n".join(lines), encoding="utf-8")


def write_daily_replay(rows: list[dict[str, Any]]) -> None:
    fields = [
        "replay_status",
        "station",
        "city",
        "date",
        "decision",
        "observed_max_c",
        "forecast_c",
        "best_contract",
        "best_price",
        "trust_tier",
        "replay_reason",
        "source_lag_original_observed_max_c",
        "source_lag_official_max_c",
        "source_lag_official_bucket",
        "adjacent_switch_status",
        "paper_status",
    ]
    sorted_rows = sorted(rows, key=lambda r: (str(r.get("replay_status", "")), str(r.get("city", ""))))
    write_csv(DAILY_REPLAY_CSV, sorted_rows, fields)

    counts = Counter(str(row.get("replay_status", "")) for row in rows)
    source_lags = [row for row in rows if row.get("replay_status") == "source_lag_found"]
    paper = [row for row in rows if row.get("replay_status") == "paper_case_to_track"]
    moved = [row for row in rows if row.get("replay_status") == "market_already_moved"]

    lines = [
        f"# Weather Daily Replay - {DATE}",
        "",
        "Replay отвечает на простой вопрос: что система видела, где ошиблась база, и что надо завтра чинить.",
        "",
        "## Сводка",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    def section(title: str, items: list[dict[str, Any]], limit: int = 20) -> None:
        lines.extend(["", f"## {title}", ""])
        if not items:
            lines.append("Пусто.")
            return
        lines.append("| Город | Решение | Факт | Bucket/цена | Причина |")
        lines.append("|---|---|---:|---|---|")
        for row in items[:limit]:
            price = f"{row.get('best_contract', '')} @{row.get('best_price', '')}".strip(" @")
            lines.append(
                "| {city} | {decision} | {obs} | {price} | {reason} |".format(
                    city=row.get("city", ""),
                    decision=row.get("decision", ""),
                    obs=row.get("observed_max_c", ""),
                    price=price,
                    reason=row.get("replay_reason", ""),
                )
            )

    section("Source-lag найден", source_lags)
    section("Paper cases", paper)
    section("Рынок уже убежал", moved)

    lines.extend(
        [
            "",
            "## Завтрашнее правило",
            "",
            "Если город попал в `source_lag_found`, следующий день он не должен опираться только на live-факт после пика. Нужен WU historical check.",
            "",
            "Файл:",
            "",
            f"- `{DAILY_REPLAY_CSV}`",
        ]
    )
    DAILY_REPLAY_MD.write_text("\n".join(lines), encoding="utf-8")


def validate(rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    missing_station = [row for row in rows if not has_text(row, "station")]
    if missing_station:
        raise SystemExit(f"City passport validation failed: {len(missing_station)} rows without station")
    duplicate_keys = [key for key, count in Counter((row["station"], row["date"]) for row in rows).items() if count > 1]
    if duplicate_keys:
        raise SystemExit(f"City passport validation failed: duplicate station/date keys {duplicate_keys[:5]}")


def main() -> None:
    rows = build_city_rows()
    validate(rows)
    write_city_passports(rows)
    write_trust_tiers(rows)
    write_daily_replay(rows)
    print(CITY_PASSPORT_MD)
    print(TRUST_TIERS_MD)
    print(DAILY_REPLAY_MD)


if __name__ == "__main__":
    main()
