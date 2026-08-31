#!/usr/bin/env python3
"""Extend city heating timing with pre-atomic WU historical diagnostics."""
from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.build_city_heating_timing_archive import (  # noqa: E402
    _time,
    build_archive,
    load_jump_rows,
)


def load_wu_historical(paths: list[str]) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, Any]]]:
    converted: list[dict[str, Any]] = []
    coverage: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"observation_times": set(), "capture_times": set(), "source_rows": 0}
    )
    for raw_path in paths:
        with Path(raw_path).open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("schema_version") != "wu-fast-current-v1":
                    continue
                if row.get("fetch_status") != "ok":
                    continue
                station = str(row.get("station") or "")
                local_date = str(row.get("observed_local_date") or "")
                observed = row.get("observed_at_utc")
                captured = row.get("captured_at_utc")
                maximum = row.get("local_day_max_native")
                current = row.get("temp_native")
                if not station or not local_date or not observed or not captured:
                    continue
                key = (station, local_date)
                coverage[key]["source_rows"] += 1
                coverage[key]["observation_times"].add(observed)
                coverage[key]["capture_times"].add(captured)
                # A high-water timestamp is defensible only when the current
                # operational observation itself equals that high-water.
                if maximum is None or current is None or abs(float(maximum) - float(current)) > 1e-9:
                    continue
                converted.append({
                    "schema_version": "station_max_jump_forward_observation_v1",
                    "role": "current_yes",
                    "station": station,
                    "city": row.get("city"),
                    "local_date": local_date,
                    "market_unit": row.get("native_unit"),
                    "new_max_native": maximum,
                    "trigger_observed_at_utc": observed,
                    "trigger_captured_at_utc": captured,
                    "quote_captured_at_utc": captured,
                    "cohort_type": "HISTORICAL_DIAGNOSTIC",
                    "eligible_for_profit_proof": False,
                    "source_schema_version": "wu-fast-current-v1",
                })
    return converted, coverage


def grade_historical_days(archive: dict[str, Any], coverage: dict[tuple[str, str], dict[str, Any]]) -> None:
    for day in archive["station_days"]:
        key = (day["station"], day["local_date"])
        raw = coverage.get(key, {})
        observations = sorted(raw.get("observation_times", set()))
        span_minutes = None
        if len(observations) >= 2:
            span_minutes = round((_time(observations[-1]) - _time(observations[0])).total_seconds() / 60, 2)
        unique_polls = len(observations)
        if unique_polls >= 8 and (span_minutes or 0) >= 240 and day["jump_count"] >= 3:
            grade = "A"
        elif unique_polls >= 4 and (span_minutes or 0) >= 120 and day["jump_count"] >= 2:
            grade = "B"
        else:
            grade = "C"
        day["evidence_grade"] = grade
        day["source_poll_count"] = unique_polls
        day["source_span_minutes"] = span_minutes
        day["cohort_type"] = "HISTORICAL_DIAGNOSTIC"
        day["eligible_for_profit_proof"] = False

    grade_by_key = {
        (day["station"], day["local_date"]): day["evidence_grade"]
        for day in archive["station_days"]
    }
    for city in archive["cities"]:
        grades = Counter(
            grade_by_key[(day["station"], day["local_date"])]
            for day in archive["station_days"]
            if day["station"] == city["station"]
        )
        city["evidence_days"] = {grade: grades.get(grade, 0) for grade in ("A", "B", "C")}
        city["cohort_type"] = "HISTORICAL_DIAGNOSTIC"
        city["eligible_for_profit_proof"] = False


def compare_overlap(strict: dict[str, Any], historical: dict[str, Any]) -> dict[str, Any]:
    strict_days = {(d["station"], d["local_date"]): d for d in strict["station_days"]}
    historical_days = {(d["station"], d["local_date"]): d for d in historical["station_days"]}
    keys = sorted(strict_days.keys() & historical_days.keys())
    final_matches = 0
    usable = 0
    for key in keys:
        left = strict_days[key]
        right = historical_days[key]
        if left["unit"] != right["unit"]:
            continue
        usable += 1
        if abs(float(left["last_retained_max"]) - float(right["last_retained_max"])) < 1e-9:
            final_matches += 1
    return {
        "overlap_station_days": usable,
        "same_last_retained_max": final_matches,
        "same_last_retained_max_rate": round(final_matches / usable, 3) if usable else None,
        "meaning": "cross-source retained high-water agreement; not official settlement agreement",
    }


def render_markdown(payload: dict[str, Any]) -> str:
    h = payload["historical_diagnostic"]
    grades = Counter(day["evidence_grade"] for day in h["station_days"])
    lines = [
        "# Расширенный архив времени прогрева — 18 июля–20 августа",
        "",
        "Старые WU-снимки добавлены отдельно как `HISTORICAL_DIAGNOSTIC`. "
        "Они не смешиваются со строгим атомарным периодом и не доказывают прибыль.",
        "",
        "## Покрытие старого слоя",
        "",
        f"- станции: **{h['coverage']['station_count']}**;",
        f"- station-days: **{h['coverage']['station_days']}**;",
        f"- сохранённые ступени: **{h['coverage']['retained_unique_jumps']}**;",
        f"- период локальных дат: `{h['coverage']['first_local_date']}` — `{h['coverage']['last_local_date']}`;",
        f"- качество A/B/C: **{grades['A']} / {grades['B']} / {grades['C']}**.",
        "",
        "Качество A означает не меньше 8 наблюдений, не меньше 4 часов покрытия "
        "и минимум 3 сохранённые ступени. B — не меньше 4 наблюдений, 2 часов "
        "и 2 ступеней. Остальное остаётся C.",
        "",
        "## Сверка с атомарным периодом",
        "",
        f"- общих station-days: **{payload['overlap_check']['overlap_station_days']}**;",
        f"- совпал последний сохранённый максимум: **{payload['overlap_check']['same_last_retained_max']}**;",
        f"- доля совпадения: **{payload['overlap_check']['same_last_retained_max_rate']:.1%}**.",
        "",
        "Это сверка двух operational архивов, не официальный settlement score.",
        "",
        "## Профили городов исторического слоя",
        "",
        "| Город / станция | Дни | A/B/C | Медиана шага | Пауза ≥2ч | Тип |",
        "|---|---:|---|---:|---:|---|",
    ]
    for city in h["cities"]:
        g = city["evidence_days"]
        interval = city["median_step_interval_minutes"]
        lines.append(
            f"| {city['city']} / `{city['station']}` | {city['observed_days']} | "
            f"{g['A']}/{g['B']}/{g['C']} | "
            f"{'—' if interval is None else f'{interval:.0f} мин'} | "
            f"{city['late_resumption_days_120m']} | `{city['tempo_class']}` |"
        )
    lines.extend([
        "",
        "## Ограничение сезона",
        "",
        "Профили относятся только к концу июля и августу 2026 года. Их нельзя "
        "переносить на другой сезон без новой выборки. Сезон, облачность, длина "
        "дня, влажность и режим ветра должны позже стать отдельными полями City Passport.",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--strict-glob", required=True)
    parser.add_argument("--historical-wu-glob", required=True)
    parser.add_argument("--end-local-date")
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    args = parser.parse_args()
    strict_paths = sorted(glob.glob(args.strict_glob))
    historical_paths = sorted(glob.glob(args.historical_wu_glob))
    if not strict_paths or not historical_paths:
        raise SystemExit("strict and historical inputs are both required")
    strict = build_archive(load_jump_rows(strict_paths))
    rows, coverage = load_wu_historical(historical_paths)
    if args.end_local_date:
        rows = [row for row in rows if row["local_date"] <= args.end_local_date]
        coverage = {
            key: value for key, value in coverage.items()
            if key[1] <= args.end_local_date
        }
    historical = build_archive(rows)
    grade_historical_days(historical, coverage)
    payload = {
        "schema_version": "city_heating_history_extended_v1",
        "safety": {"paper_only": True, "shadow_only": True, "decision_influence": False},
        "strict_atomic": strict,
        "historical_diagnostic": historical,
        "overlap_check": compare_overlap(strict, historical),
    }
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.markdown_output.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps({
        "historical_coverage": historical["coverage"],
        "overlap_check": payload["overlap_check"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
