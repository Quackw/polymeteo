#!/usr/bin/env python3
"""Build a read-only city heating-timing profile from station-jump journals."""
from __future__ import annotations

import argparse
import glob
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.time_oracle import ICAO_TIMEZONES


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _clock(minutes: float | None) -> str | None:
    if minutes is None:
        return None
    value = int(round(minutes)) % (24 * 60)
    return f"{value // 60:02d}:{value % 60:02d}"


def load_jump_rows(paths: Iterable[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for raw_path in paths:
        path = Path(raw_path)
        with path.open(encoding="utf-8") as handle:
            for number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("schema_version") != "station_max_jump_forward_observation_v1":
                    continue
                if row.get("role") != "current_yes":
                    continue
                row["_source_file"] = path.name
                row["_source_line"] = number
                rows.append(row)
    return rows


def deduplicate_jumps(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    earliest: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = (
            row.get("station"),
            row.get("local_date"),
            row.get("market_unit"),
            row.get("new_max_native"),
        )
        stamp = row.get("trigger_observed_at_utc") or row.get("trigger_captured_at_utc")
        if not stamp:
            continue
        previous = earliest.get(key)
        previous_stamp = None if previous is None else (
            previous.get("trigger_observed_at_utc")
            or previous.get("trigger_captured_at_utc")
        )
        if previous_stamp is None or stamp < previous_stamp:
            earliest[key] = row
    return list(earliest.values())


def build_archive(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in deduplicate_jumps(rows):
        station = str(row.get("station") or "")
        local_date = str(row.get("local_date") or "")
        if station and local_date:
            grouped[(station, local_date)].append(row)

    days: list[dict[str, Any]] = []
    by_station: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (station, local_date), values in sorted(grouped.items()):
        values.sort(key=lambda row: _time(
            row.get("trigger_observed_at_utc") or row["trigger_captured_at_utc"]
        ))
        timezone_name = ICAO_TIMEZONES.get(station)
        zone = ZoneInfo(timezone_name) if timezone_name else None
        points = []
        for row in values:
            observed = _time(
                row.get("trigger_observed_at_utc") or row["trigger_captured_at_utc"]
            )
            received = _time(row.get("trigger_captured_at_utc") or row["quote_captured_at_utc"])
            local = observed.astimezone(zone) if zone else None
            points.append({
                "maximum": row.get("new_max_native"),
                "unit": row.get("market_unit"),
                "observed_at_utc": observed.isoformat(),
                "received_at_utc": received.isoformat(),
                "receipt_lag_minutes": round((received - observed).total_seconds() / 60, 2),
                "observed_local": local.isoformat() if local else None,
            })
        observed_times = [_time(point["observed_at_utc"]) for point in points]
        intervals = [
            round((right - left).total_seconds() / 60, 2)
            for left, right in zip(observed_times, observed_times[1:])
        ]
        daytime_intervals = []
        if zone:
            for left, right, interval in zip(observed_times, observed_times[1:], intervals):
                left_local = left.astimezone(zone)
                right_local = right.astimezone(zone)
                if left_local.date() == right_local.date() and left_local.hour >= 8 and right_local.hour < 20:
                    daytime_intervals.append(interval)
        maxima = [float(point["maximum"]) for point in points]
        deltas = [round(right - left, 3) for left, right in zip(maxima, maxima[1:])]
        start_local_minutes = None
        end_local_minutes = None
        if zone:
            start_local = observed_times[0].astimezone(zone)
            end_local = observed_times[-1].astimezone(zone)
            start_local_minutes = start_local.hour * 60 + start_local.minute
            end_local_minutes = end_local.hour * 60 + end_local.minute
        day = {
            "station": station,
            "city": values[0].get("city"),
            "local_date": local_date,
            "timezone": timezone_name,
            "unit": values[0].get("market_unit"),
            "jump_count": len(points),
            "first_retained_max": maxima[0],
            "last_retained_max": maxima[-1],
            "retained_rise_native": round(maxima[-1] - maxima[0], 3),
            "first_jump_local_minutes": start_local_minutes,
            "last_jump_local_minutes": end_local_minutes,
            "interval_minutes": intervals,
            "daytime_interval_minutes": daytime_intervals,
            "median_interval_minutes": round(statistics.median(intervals), 2) if intervals else None,
            "maximum_daytime_plateau_minutes": max(daytime_intervals) if daytime_intervals else None,
            "late_resumption_120m": any(value >= 120 for value in daytime_intervals),
            "skipped_native_steps": sum(value > 1.001 for value in deltas),
            "points": points,
        }
        days.append(day)
        by_station[station].append(day)

    cities = []
    for station, station_days in sorted(by_station.items()):
        intervals = [
            interval
            for day in station_days
            for interval in day["daytime_interval_minutes"]
        ]
        multi = [day for day in station_days if day["jump_count"] >= 2]
        starts = [day["first_jump_local_minutes"] for day in station_days if day["first_jump_local_minutes"] is not None]
        ends = [day["last_jump_local_minutes"] for day in station_days if day["last_jump_local_minutes"] is not None]
        median_interval = round(statistics.median(intervals), 2) if intervals else None
        if median_interval is None:
            tempo = "INSUFFICIENT"
        elif median_interval <= 40:
            tempo = "FAST_STAIRCASE"
        elif median_interval <= 75:
            tempo = "STEADY_HEATING"
        else:
            tempo = "SLOW_OR_INTERRUPTED"
        cities.append({
            "station": station,
            "city": station_days[0].get("city"),
            "timezone": station_days[0].get("timezone"),
            "unit": station_days[0].get("unit"),
            "observed_days": len(station_days),
            "multi_jump_days": len(multi),
            "retained_jumps": sum(day["jump_count"] for day in station_days),
            "median_first_jump_local": _clock(statistics.median(starts)) if starts else None,
            "median_last_jump_local": _clock(statistics.median(ends)) if ends else None,
            "median_step_interval_minutes": median_interval,
            "median_retained_rise_native": round(statistics.median(
                day["retained_rise_native"] for day in station_days
            ), 2),
            "late_resumption_days_120m": sum(day["late_resumption_120m"] for day in station_days),
            "late_resumption_rate": round(
                sum(day["late_resumption_120m"] for day in multi) / len(multi), 3
            ) if multi else None,
            "skipped_native_steps": sum(day["skipped_native_steps"] for day in station_days),
            "tempo_class": tempo,
        })

    return {
        "schema_version": "city_heating_timing_archive_v1",
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
        },
        "measurement_contract": {
            "meaning": "times between newly retained operational station-day maxima",
            "not_full_daily_heating_curve": True,
            "not_settlement_truth": True,
            "late_resumption_threshold_minutes": 120,
            "late_resumption_daytime_window": "prior step at/after 08:00 local; next step before 20:00 local",
            "dedupe_key": ["station", "local_date", "market_unit", "new_max_native"],
        },
        "coverage": {
            "station_count": len(cities),
            "station_days": len(days),
            "multi_jump_station_days": sum(day["jump_count"] >= 2 for day in days),
            "retained_unique_jumps": sum(day["jump_count"] for day in days),
            "first_local_date": min((day["local_date"] for day in days), default=None),
            "last_local_date": max((day["local_date"] for day in days), default=None),
        },
        "cities": cities,
        "station_days": days,
    }


def render_markdown(archive: dict[str, Any]) -> str:
    coverage = archive["coverage"]
    lines = [
        "# Архив времени прогрева городов v1",
        "",
        "Это read-only измерение времени между новыми оперативными максимумами. "
        "Оно не выбирает корзину и не влияет на paper-вход.",
        "",
        "## Покрытие",
        "",
        f"- период локальных дат: `{coverage['first_local_date']}` — `{coverage['last_local_date']}`;",
        f"- станций: **{coverage['station_count']}**;",
        f"- городо-дней: **{coverage['station_days']}**;",
        f"- городо-дней минимум с двумя новыми максимумами: **{coverage['multi_jump_station_days']}**;",
        f"- уникальных сохранённых ступеней: **{coverage['retained_unique_jumps']}**.",
        "",
        "> Время первой ступени не равно времени начала дневного прогрева: журнал "
        "мог включиться уже после нескольких утренних градусов. Оперативный максимум "
        "также не равен официальному settlement без D+1/D+2 сверки.",
        "",
        "## Профили городов",
        "",
        "| Город / станция | Дни | Ступени | Первая / последняя ступень | Медиана шага | Пауза ≥2ч | Тип |",
        "|---|---:|---:|---|---:|---:|---|",
    ]
    for city in archive["cities"]:
        interval = city["median_step_interval_minutes"]
        interval_text = "—" if interval is None else f"{interval:.0f} мин"
        lines.append(
            f"| {city['city']} / `{city['station']}` | {city['observed_days']} | "
            f"{city['retained_jumps']} | {city['median_first_jump_local'] or '—'} / "
            f"{city['median_last_jump_local'] or '—'} | {interval_text} | "
            f"{city['late_resumption_days_120m']} | `{city['tempo_class']}` |"
        )
    lines.extend([
        "",
        "## Как читать",
        "",
        "- `FAST_STAIRCASE`: медианный новый максимум не реже чем раз в 40 минут.",
        "- `STEADY_HEATING`: медианный шаг 40–75 минут.",
        "- `SLOW_OR_INTERRUPTED`: медианный шаг больше 75 минут.",
        "- `Пауза ≥2ч`: день, когда после плато появился ещё один новый максимум.",
        "",
        "Эти классы описывают наблюдаемую форму прогрева, а не торговое разрешение. "
        "Перед использованием нужны сверка station identity, официальный итог и "
        "отдельная forward activation boundary.",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-glob", required=True)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    args = parser.parse_args()
    paths = sorted(glob.glob(args.input_glob))
    if not paths:
        raise SystemExit("no input journals matched")
    archive = build_archive(load_jump_rows(paths))
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(archive, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown_output.write_text(render_markdown(archive), encoding="utf-8")
    print(json.dumps(archive["coverage"], ensure_ascii=False))


if __name__ == "__main__":
    main()
