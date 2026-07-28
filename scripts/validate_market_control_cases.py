#!/usr/bin/env python3
"""Проверяет, что контрольные случаи не потеряли важные данные разбора."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


REQUIRED_TOP = {"id", "city", "market_date", "station_icao", "contract", "time_axes", "weather_before_move", "market_microstructure", "outcome", "training_question"}
REQUIRED_CONTRACT = {"native_unit", "raw_bucket_labels", "range_semantics", "graph_winner"}
REQUIRED_AXES = {"captured_utc", "station_local", "market_graph"}
REQUIRED_BOOK = {"bid", "ask", "depth", "fee"}


def validate(payload: dict) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != "market_screenshot_control_cases_v1":
        errors.append("неверная версия схемы")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        return errors + ["нет ни одного случая"]
    ids: set[str] = set()
    for index, case in enumerate(cases):
        prefix = f"cases[{index}]"
        missing = REQUIRED_TOP - case.keys()
        if missing:
            errors.append(f"{prefix}: отсутствуют поля {sorted(missing)}")
            continue
        if case["id"] in ids:
            errors.append(f"{prefix}: повтор id {case['id']}")
        ids.add(case["id"])
        if case["contract"].get("native_unit") not in {"C", "F"}:
            errors.append(f"{prefix}: native_unit должен быть C или F")
        if not case["contract"].get("raw_bucket_labels"):
            errors.append(f"{prefix}: не зафиксированы исходные названия корзин")
        for name, obj, wanted in (
            ("contract", case["contract"], REQUIRED_CONTRACT),
            ("time_axes", case["time_axes"], REQUIRED_AXES),
            ("market_microstructure", case["market_microstructure"], REQUIRED_BOOK),
        ):
            absent = wanted - obj.keys()
            if absent:
                errors.append(f"{prefix}.{name}: отсутствуют {sorted(absent)}")
        axes = case["time_axes"]
        if not isinstance(axes.get("station_local"), dict) or not axes["station_local"].get("timezone"):
            errors.append(f"{prefix}: нет часового пояса станции")
        if not isinstance(axes.get("market_graph"), dict):
            errors.append(f"{prefix}: нет отдельной шкалы графика")
        if not case["weather_before_move"].get("required"):
            errors.append(f"{prefix}: не задана погода до движения")
        if "official_status" not in case["outcome"]:
            errors.append(f"{prefix}: не указан статус официального исхода")
    denver = next((row for row in cases if row["id"] == "denver-2026-07-22"), None)
    if not denver or denver["contract"]["native_unit"] != "F" or "range" not in denver["contract"]["range_semantics"]:
        errors.append("Денвер должен остаться нативным диапазоном °F")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path, nargs="?", default=Path("docs/control_cases/market_screenshot_cases.json"))
    args = parser.parse_args()
    payload = json.loads(args.path.read_text())
    errors = validate(payload)
    print(json.dumps({"cases": len(payload.get("cases", [])), "errors": errors, "valid": not errors}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
