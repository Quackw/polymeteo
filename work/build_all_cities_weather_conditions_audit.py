#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
POLYMETEO_ROOT = Path(os.environ.get("POLYMETEO_ROOT", "/opt/polymeteo_executor"))
DAY_STATE = Path(os.environ.get("WEATHER_DAY_STATE", POLYMETEO_ROOT / "data/day_state.json"))
DAY_STATE_SHADOW = OUT / "weather_day_state_full_shadow.json"

CSV_OUT = OUT / f"weather_all_cities_conditions_audit_{RUN_DATE}.csv"
MD_OUT = OUT / f"weather_all_cities_conditions_audit_{RUN_DATE}.md"


def latest_file(pattern: str) -> Path:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit(f"missing input file: {pattern}")
    return files[0]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def read_guarded_day_state() -> dict[str, Any]:
    current = read_json(DAY_STATE)
    shadow = read_json(DAY_STATE_SHADOW)
    if len(shadow) >= 40 and len(current) < len(shadow):
        merged = dict(shadow)
        merged.update({str(k).upper(): v for k, v in current.items() if isinstance(v, dict)})
        return merged
    return current


def fnum(value: object) -> float | None:
    try:
        if value in {"", None, "None"}:
            return None
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def local_day_waiting(passport: dict[str, str]) -> bool:
    phase = passport.get("time_of_day_phase", "")
    core = passport.get("weather_core_state", "")
    return core == "PRE_SUNRISE" or phase in {"late_night", "night"}


def classify_repeat(qc: dict[str, Any]) -> str:
    if not qc.get("metar_duplicate_flag"):
        return "new_report"
    stale = set(qc.get("stale_flags") or [])
    age = fnum(qc.get("metar_age_min"))
    cadence = str(qc.get("observation_cadence_grade", "standard"))
    allowance = 45.0 if cadence in {"rapid", "half_hour", "30_min"} else 75.0
    # The legacy QC marks a normal hourly METAR stale after 35 minutes.
    # For audit purposes cadence wins: an unchanged report inside its
    # publication window is expected, not a source failure.
    if age is not None and age <= allowance:
        return "expected_repeat"
    if "stale_metar" in stale or (age is not None and age > allowance):
        return "overdue_repeat"
    return "expected_repeat"


def source_flags(passport: dict[str, str], state: dict[str, Any]) -> tuple[list[str], list[str]]:
    faults: list[str] = []
    notes: list[str] = []
    qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}

    if passport.get("official_source_status") != "confirmed":
        faults.append("official source не подтвержден")
    if passport.get("source_conflict") == "yes":
        faults.append("source conflict")

    freshness = passport.get("observed_freshness", "")
    source_override = freshness == "source_lag_override"
    wu_age = fnum(qc.get("wu_age_min"))
    fresh_wu_wait = (
        local_day_waiting(passport)
        and qc.get("wu_present") is True
        and wu_age is not None
        and wu_age <= 35
    )
    if freshness not in {"fresh", "source_lag_override"}:
        faults.append("live факт не свежий")
    if source_override:
        notes.append("официальный WU override")

    if qc.get("metar_parse_ok") is False and not source_override:
        faults.append("METAR плохо читается")
    repeat = classify_repeat(qc)
    if repeat == "expected_repeat":
        notes.append("METAR ожидаемо повторяется")
    elif repeat == "overdue_repeat" and not source_override:
        if fresh_wu_wait:
            notes.append("METAR просрочен, свежий WU доступен до начала дня")
        else:
            faults.append("METAR просрочен")

    if qc.get("day_boundary_risk_flag") is True and not source_override:
        if repeat == "expected_repeat":
            notes.append("ожидается первый METAR нового локального дня")
        elif fresh_wu_wait:
            notes.append("граница дня контролируется свежим WU")
        else:
            faults.append("риск границы дня")

    stale_flags = set(qc.get("stale_flags") or [])
    if (
        "stale_metar" in stale_flags
        and repeat != "expected_repeat"
        and not source_override
        and not fresh_wu_wait
    ):
        faults.append("airport METAR stale")

    return faults, notes


def weather_notes(passport: dict[str, str], state: dict[str, Any]) -> list[str]:
    notes: list[str] = []
    metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
    grade = passport.get("source_quality_grade", "")
    if grade == "C":
        notes.append("качество источника C")
    if passport.get("weather_alignment") == "conflict":
        notes.append("прогноз и факт сильно расходятся")
    elif passport.get("weather_alignment") == "watch":
        notes.append("прогноз и факт расходятся")
    if passport.get("weather_core_direction") == "unknown" and not local_day_waiting(passport):
        notes.append("ядро активного дня неясное")
    phenomena = metar.get("phenomena") if isinstance(metar.get("phenomena"), list) else []
    if phenomena:
        notes.append("явления: " + ",".join(str(item) for item in phenomena))
    cloud = str(metar.get("cloud_cover_category", ""))
    if cloud in {"BKN", "OVC"}:
        notes.append(f"облачность {cloud}")
    wind = fnum(metar.get("wind_kt"))
    if wind is not None and wind >= 15:
        notes.append(f"ветер {wind:g} kt")
    return notes


def audit_status(
    passport: dict[str, str], source_faults: list[str], notes: list[str]
) -> tuple[str, str, str]:
    if passport.get("market_timing_status") == "after_market_end":
        return "closed", "closed", "рынок уже после дедлайна"
    if source_faults:
        return "red", "broken", "; ".join(source_faults[:3])
    if local_day_waiting(passport):
        return "waiting", "healthy_wait", "локальный погодный день ещё не начался"
    if passport.get("observed_freshness") == "source_lag_override":
        return "yellow", "official_override", "факт исправлен официальным источником"
    if passport.get("source_quality_grade") == "D":
        return "red", "broken", "низкое качество активной погодной записи"
    if passport.get("weather_alignment") == "conflict" or passport.get("weather_core_direction") == "unknown":
        return "yellow", "weather_uncertain", "данные читаются, но погодное решение неустойчиво"
    if passport.get("source_quality_grade") == "C" or notes:
        return "yellow", "weather_watch", "данные пригодны только для наблюдения"
    if passport.get("full_entry_status") == "paper_entry_candidate":
        return "green_paper", "healthy", "погодная основа годится для paper"
    return "green_watch", "healthy", "погодная основа исправна, торгового входа может не быть"


def build_rows() -> list[dict[str, str]]:
    passports = read_csv(latest_file("weather_signal_passport_*.csv"))
    day_state = read_guarded_day_state()
    rows: list[dict[str, str]] = []
    for passport in passports:
        station = passport.get("station", "")
        state = day_state.get(station, {}) if isinstance(day_state, dict) else {}
        metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), dict) else {}
        faults, source_notes = source_flags(passport, state)
        notes = source_notes + weather_notes(passport, state)
        status, data_status, reason = audit_status(passport, faults, notes)
        rows.append({
            "audit_status": status,
            "data_status": data_status,
            "station": station,
            "city": passport.get("city", ""),
            "date": passport.get("date", ""),
            "time_of_day_phase": passport.get("time_of_day_phase", ""),
            "weather_core_state": passport.get("weather_core_state", ""),
            "weather_core_direction": passport.get("weather_core_direction", ""),
            "forecast_c": passport.get("forecast_c", ""),
            "observed_max_c": passport.get("observed_max_c", ""),
            "observed_age_minutes": passport.get("observed_age_minutes", ""),
            "observed_freshness": passport.get("observed_freshness", ""),
            "metar_repeat_state": classify_repeat(qc),
            "metar_age_minutes": str(qc.get("metar_age_min", "")),
            "weather_description": str(metar.get("weather_description_ru", "")),
            "cloud_cover": str(metar.get("cloud_cover_category", "")),
            "source_quality_grade": passport.get("source_quality_grade", ""),
            "official_provider": passport.get("official_provider", ""),
            "official_resolution_station": passport.get("official_resolution_station", ""),
            "official_source_status": passport.get("official_source_status", ""),
            "weather_alignment": passport.get("weather_alignment", ""),
            "market_timing_status": passport.get("market_timing_status", ""),
            "full_entry_status": passport.get("full_entry_status", ""),
            "main_issue": "; ".join((faults + notes)[:5]) or reason,
            "audit_reason": reason,
        })
    return rows


def write_outputs(rows: list[dict[str, str]]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else ["audit_status", "data_status", "station", "city", "date"]
    with CSV_OUT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(row["audit_status"] for row in rows)
    lines = [
        f"# Проверка погоды по всем городам - {RUN_DATE}", "",
        "Отчёт разделяет реальную поломку данных, нормальное ожидание локального дня и погодную неопределённость.", "",
        "## Сводка", "",
        f"- всего: `{len(rows)}`",
        f"- реальные проблемы данных: `{counts['red']}`",
        f"- ожидают начала локального дня: `{counts['waiting']}`",
        f"- погодная неопределённость: `{counts['yellow']}`",
        f"- исправны для paper/watch: `{counts['green_paper'] + counts['green_watch']}`",
        f"- закрыты: `{counts['closed']}`", "",
    ]
    sections = [
        ("Реальные проблемы данных", "red"),
        ("Ожидают локального дня", "waiting"),
        ("Погодная неопределённость", "yellow"),
        ("Исправны", "green_paper"),
        ("Исправны для наблюдения", "green_watch"),
    ]
    for title, wanted in sections:
        items = [row for row in rows if row["audit_status"] == wanted]
        lines += [f"## {title}", ""]
        if not items:
            lines += ["Пусто.", ""]
            continue
        lines += ["| Город | Фаза | Факт | Источник | Повтор METAR | Причина |", "|---|---|---:|---|---|---|"]
        for row in items:
            lines.append(
                f"| {row['city']} | {row['time_of_day_phase']}/{row['weather_core_state']} | "
                f"{row['observed_max_c']} | {row['source_quality_grade']} | "
                f"{row['metar_repeat_state']} | {row['main_issue']} |"
            )
        lines.append("")
    MD_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows = build_rows()
    write_outputs(rows)
    print(CSV_OUT)
    print(MD_OUT)


if __name__ == "__main__":
    main()
