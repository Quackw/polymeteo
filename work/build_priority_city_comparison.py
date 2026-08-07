#!/usr/bin/env python3
"""Combine the three priority-city shadow experiments into one report."""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
PRIORITY = (
    "Taipei", "Seoul", "Kuala Lumpur", "Tokyo", "Chengdu",
    "Shanghai", "Beijing", "Busan", "Manila", "Wuhan",
)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def city_key(value: Any) -> str:
    text = re.sub(r"[^A-Za-z ]+", "", str(value or "")).strip()
    return " ".join(text.split())


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".incoming")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def build(outputs: Path, target_closures: int = 10) -> dict[str, Any]:
    degree = read_json(outputs / "degree_choice_shadow.json")
    active = read_json(outputs / "one_active_degree_city_shadow.json")
    exits = read_json(outputs / "PARTIAL_HOLD_EXIT_REPLAY.json")

    by_city: dict[str, dict[str, Any]] = {
        city: {
            "city": city,
            "degree_events": 0,
            "complete_degree_comparisons": 0,
            "selected_plus_1": 0,
            "selected_plus_2": 0,
            "selected_better_or_equal_hindsight": 0,
            "one_active_entries": 0,
            "one_active_closed": 0,
            "one_active_realized_pnl_usd": 0.0,
            "blocked_repeated_entries": 0,
            "exit_comparisons": 0,
            "full_tp_pnl_usd": 0.0,
            "partial_25_75_pnl_usd": 0.0,
            "full_hold_pnl_usd": 0.0,
        }
        for city in PRIORITY
    }

    for row in degree.get("rows", []):
        city = city_key(row.get("city"))
        if city not in by_city:
            continue
        item = by_city[city]
        item["degree_events"] += 1
        choices = row.get("choices") if isinstance(row.get("choices"), list) else []
        if len(choices) != 2:
            continue
        item["complete_degree_comparisons"] += 1
        selected_bucket = fnum(row.get("selected_target_bucket"))
        observed = fnum(row.get("observed_max_c"))
        selected = next((choice for choice in choices if fnum(choice.get("target_bucket")) == selected_bucket), None)
        alternate = next((choice for choice in choices if choice is not selected), None)
        if selected_bucket is not None and observed is not None:
            offset = round(selected_bucket - observed)
            if offset == 1:
                item["selected_plus_1"] += 1
            elif offset == 2:
                item["selected_plus_2"] += 1
        selected_pnl = fnum((selected or {}).get("max_gross_pnl_per_1usd"))
        alternate_pnl = fnum((alternate or {}).get("max_gross_pnl_per_1usd"))
        if selected_pnl is not None and alternate_pnl is not None and selected_pnl >= alternate_pnl:
            item["selected_better_or_equal_hindsight"] += 1

    for row in active.get("selected_rows", []):
        city = city_key(row.get("city"))
        if city not in by_city:
            continue
        item = by_city[city]
        item["one_active_entries"] += 1
        if str(row.get("status", "")).startswith("closed"):
            item["one_active_closed"] += 1
            item["one_active_realized_pnl_usd"] += fnum(row.get("realized_pnl_usd")) or 0.0
    for row in active.get("blocked_rows", []):
        city = city_key(row.get("city"))
        if city in by_city:
            by_city[city]["blocked_repeated_entries"] += 1

    unique_exit_tokens: set[str] = set()
    for row in exits.get("rows", []):
        city = city_key(row.get("city"))
        token = str(row.get("token_id") or "")
        if city not in by_city or not token or token in unique_exit_tokens:
            continue
        unique_exit_tokens.add(token)
        item = by_city[city]
        item["exit_comparisons"] += 1
        item["full_tp_pnl_usd"] += fnum(row.get("full_tp_pnl_usd")) or 0.0
        item["partial_25_75_pnl_usd"] += fnum(row.get("partial_tp_hold_pnl_usd")) or 0.0
        item["full_hold_pnl_usd"] += fnum(row.get("full_settlement_pnl_usd")) or 0.0

    rows = []
    for city in PRIORITY:
        row = by_city[city]
        for key in ("one_active_realized_pnl_usd", "full_tp_pnl_usd", "partial_25_75_pnl_usd", "full_hold_pnl_usd"):
            row[key] = round(row[key], 6)
        complete = row["complete_degree_comparisons"]
        row["selector_hindsight_rate"] = round(row["selected_better_or_equal_hindsight"] / complete, 4) if complete else None
        rows.append(row)

    closed = sum(row["one_active_closed"] for row in rows)
    exit_cases = sum(row["exit_comparisons"] for row in rows)
    return {
        "schema_version": "priority_city_comparison_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "name_ru": "Единое сравнение приоритетных городов",
        "scope": list(PRIORITY),
        "summary": {
            "priority_cities": len(rows),
            "degree_events": sum(row["degree_events"] for row in rows),
            "complete_degree_comparisons": sum(row["complete_degree_comparisons"] for row in rows),
            "one_active_closed": closed,
            "exit_comparisons": exit_cases,
            "target_new_independent_closures": target_closures,
            "remaining_until_target": max(0, target_closures - closed),
            "decision_ready": closed >= target_closures and exit_cases >= target_closures,
        },
        "warnings": [
            "Degree max-gross is hindsight diagnostic, not executable PnL.",
            "Exit comparison only includes resolved unique tokens with depth-proven TP.",
            "Do not sum metrics across experiments as portfolio PnL.",
        ],
        "rows": rows,
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def write(report: dict[str, Any], outputs: Path) -> None:
    atomic_text(outputs / "PRIORITY_CITY_COMPARISON.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    summary = report["summary"]
    lines = [
        "# Единое сравнение приоритетных городов", "",
        f"- закрыто одной активной ступенью: `{summary['one_active_closed']}/{summary['target_new_independent_closures']}`",
        f"- полностью доказанных сравнений выхода: `{summary['exit_comparisons']}/{summary['target_new_independent_closures']}`",
        f"- готово для решения: `{'да' if summary['decision_ready'] else 'нет'}`", "",
        "| Город | +1/+2 | Одна ступень: входы/закрытия | Заблокировано повторов | Выходы | TP / 25-75 / Hold |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in report["rows"]:
        degree = f"{row['selected_plus_1']}/{row['selected_plus_2']}"
        active = f"{row['one_active_entries']}/{row['one_active_closed']}"
        exits = f"${row['full_tp_pnl_usd']:.2f} / ${row['partial_25_75_pnl_usd']:.2f} / ${row['full_hold_pnl_usd']:.2f}"
        lines.append(f"| {row['city']} | {degree} | {active} | {row['blocked_repeated_entries']} | {row['exit_comparisons']} | {exits} |")
    lines += ["", "Важно: три эксперимента не складываются в общий PnL. Это сравнительная исследовательская доска."]
    atomic_text(outputs / "PRIORITY_CITY_COMPARISON.md", "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--target-closures", type=int, default=10)
    args = parser.parse_args()
    report = build(args.outputs, args.target_closures)
    write(report, args.outputs)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
