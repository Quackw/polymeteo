#!/usr/bin/env python3
"""Explainable pre-entry selector for confirmed-heating next-degree candidates."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_one_active_degree_city_shadow import metrics, number, parse_time

OUT = ROOT / "outputs"
SOURCE_NAME = "confirmed_heating_cheap_next_degree_scorecard.json"
THRESHOLDS = (55, 60, 65, 70, 75)
RESEARCH_THRESHOLD = 70


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(content, encoding="utf-8")
    os.replace(incoming, path)


def score_row(source: dict[str, Any], progression_index: int) -> dict[str, Any]:
    row = dict(source)
    remaining = number(row.get("remaining_gain_at_event"))
    minutes = number(row.get("heating_step_minutes"))
    ask = number(row.get("entry_best_ask"))
    bid = number(row.get("entry_best_bid"))
    ratio = bid / ask if ask and bid is not None and ask > 0 else 0.0

    components: dict[str, int] = {"wu_confirmed": 25}
    components["progression_maturity"] = min(20, max(0, progression_index - 1) * 8)
    if minutes is None:
        components["heating_pace"] = 0
    elif minutes <= 45:
        components["heating_pace"] = 10
    elif minutes <= 90:
        components["heating_pace"] = 6
    elif minutes <= 150:
        components["heating_pace"] = 3
    else:
        components["heating_pace"] = 0

    if remaining is None:
        components["remaining_heating"] = 0
    elif remaining <= 0:
        components["remaining_heating"] = -20
    elif remaining <= 1.5:
        components["remaining_heating"] = 12
    else:
        components["remaining_heating"] = 5

    if ask is None:
        components["entry_value"] = 0
    elif ask <= 0.03:
        components["entry_value"] = 8
    elif ask <= 0.12:
        components["entry_value"] = 10
    elif ask <= 0.20:
        components["entry_value"] = 5
    else:
        components["entry_value"] = 0

    if ratio >= 0.75:
        components["book_confirmation"] = 15
    elif ratio >= 0.35:
        components["book_confirmation"] = 8
    elif ratio > 0:
        components["book_confirmation"] = 3
    else:
        components["book_confirmation"] = 0

    score = max(0, min(100, sum(components.values())))
    if score >= 75:
        band = "priority_shadow"
    elif score >= 65:
        band = "strong_shadow"
    elif score >= 55:
        band = "candidate_only"
    else:
        band = "observe_only"
    row.update({
        "selector_progression_index": progression_index,
        "selector_bid_ask_ratio": round(ratio, 4),
        "selector_components": components,
        "selector_score": score,
        "selector_band": band,
        "selector_uses_future_information": False,
    })
    return row


def score_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for source in rows:
        if not isinstance(source, dict) or parse_time(source.get("opened_at_utc")) is None:
            continue
        key = (str(source.get("station") or ""), str(source.get("date") or source.get("market_date") or ""))
        if not all(key):
            continue
        groups.setdefault(key, []).append(source)
    scored: list[dict[str, Any]] = []
    for group in groups.values():
        ordered = sorted(group, key=lambda row: (parse_time(row.get("opened_at_utc")), str(row.get("candidate_key") or "")))
        scored.extend(score_row(row, index) for index, row in enumerate(ordered, start=1))
    return sorted(scored, key=lambda row: (parse_time(row.get("opened_at_utc")), str(row.get("candidate_key") or "")))


def causal_threshold_selection(rows: list[dict[str, Any]], threshold: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        key = (str(row.get("station") or ""), str(row.get("date") or row.get("market_date") or ""))
        groups.setdefault(key, []).append(row)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for group in groups.values():
        active: dict[str, Any] | None = None
        for source in sorted(group, key=lambda row: (parse_time(row.get("opened_at_utc")), str(row.get("candidate_key") or ""))):
            row = dict(source)
            opened = parse_time(row.get("opened_at_utc"))
            active_closed = parse_time(active.get("closed_at_utc")) if active else None
            if active is not None and (active_closed is None or opened is None or opened < active_closed):
                row["selector_decision"] = "blocked_existing_active_position"
                row["selector_blocked_by"] = active.get("candidate_key")
                rejected.append(row)
                continue
            if (number(row.get("selector_score")) or 0) < threshold:
                row["selector_decision"] = "below_score_threshold"
                row["selector_blocked_by"] = None
                rejected.append(row)
                continue
            row["selector_decision"] = "accepted_score_threshold"
            row["selector_blocked_by"] = None
            accepted.append(row)
            active = row
    return accepted, rejected


def build(payload: dict[str, Any], generated_at: datetime) -> dict[str, Any]:
    source_rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    scored = score_rows(source_rows)
    threshold_results: dict[str, Any] = {}
    selected_by_threshold: dict[int, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
    for threshold in THRESHOLDS:
        selected, rejected = causal_threshold_selection(scored, threshold)
        selected_by_threshold[threshold] = (selected, rejected)
        threshold_results[str(threshold)] = {
            **metrics(selected),
            "rejected": len(rejected),
            "threshold": threshold,
        }
    selected, rejected = selected_by_threshold[RESEARCH_THRESHOLD]
    closed_scored = [row for row in scored if row.get("status") != "open"]
    return {
        "schema_version": "next_degree_selector_shadow_v1",
        "generated_at_utc": generated_at.isoformat(),
        "source_generated_at_utc": (payload.get("summary") or {}).get("generated_at_utc"),
        "name_ru": "Рейтинг ступеней после подтверждённого прогрева",
        "research_threshold": RESEARCH_THRESHOLD,
        "policy": (
            "Shadow only. Балл использует только доступные до входа WU progression, скорость прогрева, "
            "remaining gain, цену и стакан. Первый кандидат, достигший порога, становится единственной активной позицией города."
        ),
        "all_rows_metrics": metrics(scored),
        "threshold_comparison": threshold_results,
        "research_selection_metrics": metrics(selected),
        "scored_rows": scored,
        "research_selected_rows": selected,
        "research_rejected_rows": rejected,
        "closed_evidence_count": len(closed_scored),
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Рейтинг ступеней после подтверждённого прогрева",
        "",
        "Только теневое исследование. Рабочие входы, Telegram и ордера не изменяются.",
        "",
        f"- закрытых исходов для проверки: `{report['closed_evidence_count']}`",
        f"- исследовательский порог: `{report['research_threshold']}`",
        "",
        "| Порог | Входы | Закрыто | Открыто | Зафиксировано | С текущей оценкой | Худший сценарий |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for threshold in THRESHOLDS:
        row = report["threshold_comparison"][str(threshold)]
        lines.append(
            f"| {threshold} | {row['cases']} | {row['closed']} | {row['open']} | "
            f"${row['realized_pnl_usd']} | ${row['snapshot_total_pnl_usd']} | ${row['worst_case_total_pnl_usd']} |"
        )
    lines.extend([
        "",
        "Баллы объяснимы и сохраняются по компонентам: WU, зрелость прогрева, скорость, оставшийся потенциал, цена и стакан.",
        "Порог нельзя переносить в рабочую торговлю, пока не накоплены независимые закрытия.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else now()
    if generated is None:
        raise SystemExit("invalid --now")
    source = args.outputs / SOURCE_NAME
    if not source.exists():
        raise SystemExit(f"missing source scorecard: {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    report = build(payload, generated)
    atomic_text(args.outputs / "next_degree_selector_shadow.json", json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    atomic_text(args.outputs / "next_degree_selector_shadow.md", render_markdown(report))
    print(json.dumps({
        "all_rows_metrics": report["all_rows_metrics"],
        "threshold_comparison": report["threshold_comparison"],
        "research_selection_metrics": report["research_selection_metrics"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
