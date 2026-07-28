#!/usr/bin/env python3
"""Validate permanent official-loss learning cases."""
from __future__ import annotations

import json
from pathlib import Path


REQUIRED = {"id", "station", "city", "unit", "chosen", "official_winner", "weather_before_move", "root_cause", "execution", "current_contract_valid", "learning_label"}


def validate(payload: dict) -> list[str]:
    errors: list[str] = []
    if payload.get("schema_version") != "official_loss_learning_cases_v1":
        errors.append("неверная версия схемы")
    cases = payload.get("cases")
    if not isinstance(cases, list) or len(cases) != 6:
        return errors + ["должно быть ровно шесть официальных проигрышей"]
    for index, case in enumerate(cases):
        missing = REQUIRED - case.keys()
        if missing:
            errors.append(f"cases[{index}]: отсутствуют {sorted(missing)}")
        if case.get("unit") not in {"C", "F"}:
            errors.append(f"cases[{index}]: неверная единица")
    if not any(case.get("unit") == "F" and "–" in str(case.get("chosen")) for case in cases):
        errors.append("потеряна нативная °F-корзина")
    if sum(not bool(case.get("current_contract_valid")) for case in cases) != 2:
        errors.append("должны быть отмечены два случая с будущим стаканом")
    return errors


if __name__ == "__main__":
    path = Path("docs/control_cases/official_loss_learning_cases.json")
    payload = json.loads(path.read_text(encoding="utf-8"))
    errors = validate(payload)
    print(json.dumps({"cases": len(payload.get("cases", [])), "errors": errors, "valid": not errors}, ensure_ascii=False))
    raise SystemExit(0 if not errors else 1)
