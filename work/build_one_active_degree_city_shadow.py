#!/usr/bin/env python3
"""Compare every next-degree entry with one causal active position per city."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SOURCE_NAME = "confirmed_heating_cheap_next_degree_scorecard.json"


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(content, encoding="utf-8")
    os.replace(incoming, path)


def atomic_json(path: Path, payload: Any) -> None:
    atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def choose_one_active(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for source in rows:
        row = dict(source)
        station = str(row.get("station") or "")
        market_date = str(row.get("date") or row.get("market_date") or "")
        if not station or not market_date or parse_time(row.get("opened_at_utc")) is None:
            continue
        groups.setdefault((station, market_date), []).append(row)

    accepted: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    for group_rows in groups.values():
        ordered = sorted(
            group_rows,
            key=lambda row: (parse_time(row.get("opened_at_utc")), str(row.get("candidate_key") or "")),
        )
        active: dict[str, Any] | None = None
        for row in ordered:
            opened = parse_time(row.get("opened_at_utc"))
            active_closed = parse_time(active.get("closed_at_utc")) if active else None
            if active is None or (active_closed is not None and opened is not None and opened >= active_closed):
                row["shadow_decision"] = "accepted_first_qualified" if active is None else "accepted_after_prior_closed"
                row["blocked_by_candidate_key"] = None
                accepted.append(row)
                active = row
                continue
            row["shadow_decision"] = "blocked_city_position_already_active"
            row["blocked_by_candidate_key"] = active.get("candidate_key")
            blocked.append(row)
    return accepted, blocked


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("status") != "open"]
    opened = [row for row in rows if row.get("status") == "open"]
    realized = [number(row.get("realized_pnl_usd")) or 0.0 for row in closed]
    ranked = sorted(realized, reverse=True)
    marked = [number(row.get("latest_executable_pnl_usd")) for row in opened]
    known_marks = [value for value in marked if value is not None]
    open_stake = sum(number(row.get("entry_total_cash_usd")) or 0.0 for row in opened)
    committed = sum(number(row.get("entry_total_cash_usd")) or 0.0 for row in rows)
    realized_total = sum(realized)
    mark_total = sum(known_marks)
    return {
        "cases": len(rows),
        "closed": len(closed),
        "open": len(opened),
        "wins": sum(value > 0 for value in realized),
        "losses": sum(value <= 0 for value in realized),
        "stake_committed_usd": round(committed, 6),
        "realized_pnl_usd": round(realized_total, 6),
        "realized_pnl_without_best_usd": round(sum(ranked[1:]), 6) if ranked else 0.0,
        "open_with_executable_mark": len(known_marks),
        "open_without_executable_mark": len(opened) - len(known_marks),
        "open_latest_executable_pnl_usd": round(mark_total, 6),
        "snapshot_total_pnl_usd": round(realized_total + mark_total, 6),
        "worst_case_total_pnl_usd": round(realized_total - open_stake, 6),
    }


def build(payload: dict[str, Any], generated_at: datetime) -> dict[str, Any]:
    source_rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    baseline = [dict(row) for row in source_rows if isinstance(row, dict)]
    selected, blocked = choose_one_active(baseline)
    baseline_metrics = metrics(baseline)
    selected_metrics = metrics(selected)
    return {
        "schema_version": "one_active_degree_city_shadow_v1",
        "generated_at_utc": generated_at.isoformat(),
        "source_generated_at_utc": (payload.get("summary") or {}).get("generated_at_utc"),
        "experiment_name_ru": "Одна активная ступень на город против всех ступеней",
        "policy": (
            "Причинный shadow: принимается первый квалифицированный вход по станции и дате; "
            "следующий вход разрешён только после доказанного закрытия принятой позиции."
        ),
        "baseline_all_steps": baseline_metrics,
        "one_active_step": selected_metrics,
        "comparison": {
            "blocked_repeated_entries": len(blocked),
            "case_reduction": baseline_metrics["cases"] - selected_metrics["cases"],
            "realized_pnl_delta_usd": round(selected_metrics["realized_pnl_usd"] - baseline_metrics["realized_pnl_usd"], 6),
            "snapshot_total_pnl_delta_usd": round(selected_metrics["snapshot_total_pnl_usd"] - baseline_metrics["snapshot_total_pnl_usd"], 6),
            "worst_case_total_pnl_delta_usd": round(selected_metrics["worst_case_total_pnl_usd"] - baseline_metrics["worst_case_total_pnl_usd"], 6),
        },
        "selected_rows": selected,
        "blocked_rows": blocked,
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    all_steps = report["baseline_all_steps"]
    one = report["one_active_step"]
    comparison = report["comparison"]
    return "\n".join([
        "# Одна активная ступень на город",
        "",
        "Теневое сравнение. Действующая бумажная стратегия, Telegram и ордера не изменяются.",
        "",
        "| Показатель | Все ступени | Одна активная |",
        "|---|---:|---:|",
        f"| Случаи | {all_steps['cases']} | {one['cases']} |",
        f"| Закрыто / открыто | {all_steps['closed']} / {all_steps['open']} | {one['closed']} / {one['open']} |",
        f"| Зафиксированный PnL | ${all_steps['realized_pnl_usd']} | ${one['realized_pnl_usd']} |",
        f"| Без крупнейшей победы | ${all_steps['realized_pnl_without_best_usd']} | ${one['realized_pnl_without_best_usd']} |",
        f"| Текущая исполнимая оценка открытых | ${all_steps['open_latest_executable_pnl_usd']} | ${one['open_latest_executable_pnl_usd']} |",
        f"| Зафиксировано + текущая оценка | ${all_steps['snapshot_total_pnl_usd']} | ${one['snapshot_total_pnl_usd']} |",
        f"| Худший сценарий открытых | ${all_steps['worst_case_total_pnl_usd']} | ${one['worst_case_total_pnl_usd']} |",
        "",
        f"Повторных входов заблокировано: **{comparison['blocked_repeated_entries']}**.",
        "",
        "Правило причинное: первый допустимый вход выбирается без знания будущего; новая ступень допускается только после фактического закрытия предыдущей.",
        "",
    ])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--now", help="UTC ISO timestamp")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else now()
    if generated is None:
        raise SystemExit("invalid --now")
    source = args.outputs / SOURCE_NAME
    if not source.exists():
        raise SystemExit(f"missing source scorecard: {source}")
    payload = json.loads(source.read_text(encoding="utf-8"))
    report = build(payload, generated)
    atomic_json(args.outputs / "one_active_degree_city_shadow.json", report)
    atomic_text(args.outputs / "one_active_degree_city_shadow.md", render_markdown(report))
    print(json.dumps({
        "baseline_all_steps": report["baseline_all_steps"],
        "one_active_step": report["one_active_step"],
        "comparison": report["comparison"],
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
