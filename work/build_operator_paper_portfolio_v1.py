#!/usr/bin/env python3
"""Build the single human-facing strict + experimental paper board.

This writer has presentation and isolated experimental-paper accounting
authority only.  It cannot change Airport decisions, risk, Telegram routing,
orders, or live trading.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.operator_paper_portfolio_v1 import (  # noqa: E402
    LEGACY_STATE_SCHEMA_VERSION,
    STATE_SCHEMA_VERSION,
    build_operator_paper_portfolio,
)
from work.pair_settlement import token_settlements  # noqa: E402


DEFAULT_AIRPORT = ROOT / "outputs/airport_degree_transition_shadow_v1/latest.json"
DEFAULT_ATOMIC = ROOT / "outputs/atomic_probability_passport/latest.json"
DEFAULT_SETTLEMENT = ROOT / "outputs/pair_market_settlement_cache.json"
DEFAULT_HEALTH = ROOT / "outputs/PAPER_EVIDENCE_HEALTH.json"
DEFAULT_DIR = ROOT / "outputs/operator_paper_portfolio_v1"
MAX_INLINE_RESEARCH_ARTIFACT_BYTES = 4 * 1024 * 1024


def research_inventory(outputs: Path) -> dict[str, dict[str, Any]]:
    """Keep other laboratories visible without treating them as positions."""

    specifications = {
        "SOURCE_ALIGNED_V12": {
            "path": outputs / "source_aligned_v12_forward_score/latest.json",
            "summary_path": ("forward", "summary"),
            "fields": (
                "first_selection_cases", "officially_scored", "wins", "losses",
                "hold_pnl_after_entry_costs_usd", "profit_proven",
                "independent_local_dates",
            ),
            "meaning": "frozen comparison cohort; not operator positions",
        },
        "WEATHERBUCK_V2": {
            "path": outputs / "WEATHERBUCK_2.json",
            "summary_path": ("summary",),
            "fields": (
                "open", "officially_closed", "wins", "losses",
                "pnl_after_costs_usd", "open_with_current_mark",
                "open_executable_mark_pnl_usd",
            ),
            "meaning": "independent research control; overlaps other exposures",
        },
        "STRATEGY_LEDGER": {
            "path": outputs / "STRATEGY_LEDGER.json",
            "summary_path": ("summary",),
            "fields": (
                "paper_trade_groups", "selected_trade_groups",
                "watch_only_decisions", "combined_system_pnl_usd",
                "combined_system_pnl_without_best_usd",
            ),
            "meaning": "measurement-only overlap ledger; not canonical PnL",
        },
        "EDGE_LAB": {
            "path": outputs / "EDGE_LAB.json",
            "summary_path": ("summary",),
            "fields": (
                "unique_opportunities", "opened_this_run", "tp25", "tp50",
                "tp100", "latest_executable_mark_usd",
            ),
            "meaning": "counterfactual opportunity laboratory; not exposure",
        },
        "EARLY_TAIL_VALUE": {
            "path": outputs / "early_tail_value_shadow_v1/latest.json",
            "summary_path": ("scorecard",),
            "fields": (
                "frozen_candidates", "officially_scored", "wins", "losses",
                "hold_pnl_after_entry_costs_usd", "profit_status",
                "independent_local_dates",
            ),
            "meaning": "research-only frozen hypothesis",
        },
        "MISSED_OPPORTUNITY": {
            "path": outputs / "missed_opportunity_shadow_v1/latest.json",
            "summary_path": ("daily_report",),
            "fields": (
                "unique_candidate_paths", "officially_scored_unique_candidate_paths",
                "hypothetical_hold_to_settlement_pnl_after_entry_costs_usd",
                "provably_executable_unique_candidate_share", "top_repeating_reason",
            ),
            "meaning": "research audit of skipped candidates; not trades",
        },
        "STATION_JUMP_TRANSITION": {
            "path": outputs / "station_jump_transition_lifecycle_v1/latest.json",
            "summary_path": ("summary",),
            "fields": (
                "source_evaluations", "entry_rejections",
                "entry_rejection_counts",
                "active_paper_positions", "closed_paper_positions",
                "causal_degree_hits", "tp25_causal_exits",
                "paper_exit_realized_pnl_usd", "official_hold_realized_pnl_usd",
                "promotion_evidence_status",
            ),
            "meaning": (
                "visible forward-paper next-listed-bucket lifecycle; separate from "
                "strict Airport positions and canonical PnL"
            ),
        },
    }
    inventory: dict[str, dict[str, Any]] = {}
    for name, spec in specifications.items():
        try:
            artifact_bytes = spec["path"].stat().st_size
        except OSError:
            artifact_bytes = None
        if (
            artifact_bytes is not None
            and artifact_bytes > MAX_INLINE_RESEARCH_ARTIFACT_BYTES
        ):
            inventory[name] = {
                "status": "PRESENT_LARGE_ARTIFACT",
                "classification": "RESEARCH_NOT_CURRENT_OPERATOR_POSITION",
                "meaning": spec["meaning"],
                "artifact": str(spec["path"].relative_to(outputs.parent)),
                "artifact_bytes": artifact_bytes,
                "generated_at_utc": None,
                "summary": {
                    "detail": "deferred_to_own_report_to_protect_operator_memory"
                },
                "decision_influence": False,
            }
            continue
        payload = read_json(spec["path"])
        value: Any = payload
        for key in spec["summary_path"]:
            value = value.get(key) if isinstance(value, dict) else None
        summary = value if isinstance(value, dict) else {}
        inventory[name] = {
            "status": "PRESENT" if payload and summary else "NO_EVIDENCE",
            "classification": "RESEARCH_NOT_CURRENT_OPERATOR_POSITION",
            "meaning": spec["meaning"],
            "artifact": str(spec["path"].relative_to(outputs.parent)),
            "artifact_bytes": artifact_bytes,
            "generated_at_utc": (
                summary.get("generated_at_utc")
                or payload.get("generated_at_utc")
            ),
            "summary": {
                field: summary.get(field)
                for field in spec["fields"] if field in summary
            },
            "decision_influence": False,
        }
    return inventory


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(value.rstrip() + "\n", encoding="utf-8")
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        for row in rows:
            os.write(
                fd,
                (json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n").encode(),
            )
        os.fsync(fd)
    finally:
        os.close(fd)


def settlement_view(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    return {
        token: {"payout": payout, "settled_at_utc": settled_at}
        for token, (payout, settled_at) in token_settlements(path.parent).items()
    }


def money(value: Any) -> str:
    try:
        return f"${float(value):+.4f}"
    except (TypeError, ValueError):
        return "нет доказательства"


def short_token(value: Any) -> str:
    text = str(value or "")
    return text if len(text) <= 14 else f"{text[:6]}…{text[-6:]}"


def render_markdown(board: dict[str, Any]) -> str:
    summary = board.get("summary") or {}
    levels = board.get("levels") or {}
    strict = (levels.get("VERIFIED_PAPER") or {}).get("active_positions") or {}
    experimental = (levels.get("EXPERIMENTAL_PAPER") or {}).get("active_positions") or {}
    rejected = levels.get("REJECTED") or {}
    maker = levels.get("MAKER_LIMIT_SHADOW") or {}
    health = board.get("operator_health") or {}
    closure_queue = board.get("official_closure_queue") or []
    lines = [
        "# Polymeteo — единая paper/shadow панель",
        "",
        f"Обновлено: `{board.get('generated_at_utc')}`  ",
        f"Поколение: `{board.get('capture_generation_id') or 'нет доказательства'}`",
        "",
        "## Коротко",
        "",
        f"- Строгие VERIFIED позиции: **{summary.get('strict_active_positions', 0)}**.",
        f"- Отдельные EXPERIMENTAL позиции: **{summary.get('experimental_active_positions', 0)}**.",
        f"  - reversible: **{summary.get('experimental_reversible_positions', 0)}**; hold-to-settlement: **{summary.get('experimental_hold_to_settlement_positions', 0)}**.",
        f"- Maker-limit shadow intents без предполагаемого fill: **{summary.get('maker_limit_shadow_intents', 0)}**.",
        f"- Экспериментальные официально закрытые: **{summary.get('experimental_closed_positions', 0)}**.",
        f"- Экспериментальный realised PnL: **{money(summary.get('experimental_realized_pnl_usd'))}**.",
        f"- Экспериментальный quick-exit mark: **{money(summary.get('experimental_unrealized_quick_exit_pnl_usd'))}**.",
        "- Строгий и экспериментальный PnL **не складываются**: это разные доказательные контуры.",
        f"- Health: **{health.get('overall_status') or 'NO_EVIDENCE'}**; критических проверок: **{len(health.get('broken_checks') or [])}**.",
        f"- Ожидают официального закрытия: **{len(closure_queue)}** позиций.",
        "",
        "## VERIFIED_PAPER — строгий основной контур",
        "",
    ]
    if not strict:
        lines.append("Нет активных строгих бумажных позиций.")
    else:
        lines.extend([
            "| Станция/дата | Стратегия | Сторона/корзина | Вход → текущий bid | Quick-exit PnL |",
            "|---|---|---|---|---:|",
        ])
        for key, row in sorted(strict.items()):
            mark = row.get("current_mark") or {}
            lines.append(
                f"| {key} | {row.get('strategy') or '—'} | "
                f"{row.get('side') or '—'} {row.get('bucket_label') or '—'} | "
                f"{row.get('entry_average_ask') if row.get('entry_average_ask') is not None else '—'} → "
                f"{mark.get('best_bid') if mark.get('status') == 'PROVEN' else 'NO_EVIDENCE'} | "
                f"{money(mark.get('quick_exit_pnl_usd')) if mark.get('status') == 'PROVEN' else 'NO_EVIDENCE'} |"
            )
    lines.extend(["", "## EXPERIMENTAL_PAPER — видимый исследовательский портфель", ""])
    if not experimental:
        lines.append("Нет активных экспериментальных позиций, прошедших доказательный контракт.")
    else:
        lines.extend([
            "| Станция/дата | Режим | Гипотеза | Сторона/корзина | Ask → Bid | Hold edge | Quick-exit mark | Недостаёт |",
            "|---|---|---|---|---|---:|---:|---|",
        ])
        for row in sorted(
            experimental.values(),
            key=lambda value: (str(value.get("market_date")), str(value.get("station"))),
        ):
            mark = row.get("latest_mark") or {}
            quick = mark.get("quick_exit") or {}
            mark_text = (
                money(quick.get("unrealized_pnl_usd"))
                if mark.get("status") == "PROVEN" else "NO_EVIDENCE"
            )
            lines.append(
                f"| {row.get('station')} / {row.get('market_date')} | "
                f"{row.get('execution_mode') or 'NO_EVIDENCE'} | "
                f"{', '.join(row.get('strategy_hypotheses') or [])} | "
                f"{row.get('side')} {row.get('bucket_label')} | "
                f"{row.get('entry_average_ask')} → {mark.get('best_bid', '—')} | "
                f"{money(row.get('expected_hold_pnl_after_entry_costs_usd'))} | "
                f"{mark_text} | {', '.join(row.get('research_gaps') or [])} |"
            )
    lines.extend(["", "## MAKER_LIMIT_SHADOW — намерения без предполагаемого исполнения", ""])
    if not maker.get("current_intents"):
        lines.append("Нет текущих maker-shadow намерений.")
    else:
        lines.extend([
            "| Станция/дата | Сторона/корзина | Limit | Fill | После-затрат если fill |",
            "|---|---|---:|---|---:|",
        ])
        for row in maker.get("current_intents") or []:
            intent = row.get("maker_limit_shadow") or {}
            lines.append(
                f"| {row.get('station')} / {row.get('market_date')} | "
                f"{row.get('side')} {row.get('bucket_label')} | "
                f"{intent.get('limit_price')} | {intent.get('fill_status')} | "
                f"{money(intent.get('expected_pnl_if_filled_usd'))} |"
            )
        lines.append("Ни один intent не считается позицией, пока последующий причинный стакан не докажет fill.")
    lines.extend(["", "## Очередь официальных закрытий", ""])
    if not closure_queue:
        lines.append("Нет активных бумажных позиций, ожидающих официальный исход.")
    else:
        for row in closure_queue:
            lines.append(
                f"- `{row.get('lane')}` {row.get('station')} / {row.get('market_date')}: "
                f"{row.get('side')} {row.get('bucket_label')} — `{row.get('official_status')}`."
            )
    lines.extend(["", "## Критические проблемы", ""])
    if not health.get("broken_checks"):
        lines.append("Нет доказанных BROKEN-проверок; NO_EVIDENCE остаётся видимым отдельно.")
    else:
        for name in health.get("broken_checks") or []:
            lines.append(f"- `{name}`")
        lines.append(
            "BROKEN относится к доказательному/runtime-контракту; "
            "это не реальная сделка и не разрешение на вход."
        )
    quarantined = (
        board.get("levels", {}).get("QUARANTINED_LEGACY", {})
    )
    lines.extend(["", "## QUARANTINED_LEGACY — только аудит", ""])
    lines.append(
        f"Старых записей без доказанного execution mode: "
        f"**{quarantined.get('position_count', 0)}**. Они не являются "
        "активными позициями, не влияют на cash/PnL и сохранены только для разбора."
    )
    lines.extend([
        "",
        "## REJECTED — без позиции",
        "",
        f"Отклонено оценок: **{rejected.get('evaluation_count', 0)}**.",
        "",
    ])
    for reason, count in list((rejected.get("reason_counts") or {}).items())[:12]:
        lines.append(f"- `{reason}`: {count}")
    lines.extend(["", "## Остальные research-контуры — не текущие позиции", ""])
    lines.extend([
        "| Контур | Статус | Что это | Короткие факты |",
        "|---|---|---|---|",
    ])
    for name, row in (board.get("research_lanes") or {}).items():
        facts = ", ".join(
            f"{key}={value}" for key, value in (row.get("summary") or {}).items()
        ) or "нет доказательства"
        lines.append(
            f"| {name} | {row.get('status')} | {row.get('meaning')} | {facts} |"
        )
    lines.extend([
        "",
        "## Безопасность",
        "",
        "Paper/shadow only. Решения строгого контура, live, orders, risk и Telegram trading actions не изменяются.",
    ])
    return "\n".join(lines)


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser()
    result.add_argument("--airport", type=Path, default=DEFAULT_AIRPORT)
    result.add_argument("--atomic", type=Path, default=DEFAULT_ATOMIC)
    result.add_argument("--settlement-cache", type=Path, default=DEFAULT_SETTLEMENT)
    result.add_argument("--health", type=Path, default=DEFAULT_HEALTH)
    result.add_argument("--state", type=Path, default=DEFAULT_DIR / "state.json")
    result.add_argument("--output-json", type=Path, default=DEFAULT_DIR / "latest.json")
    result.add_argument("--output-md", type=Path, default=DEFAULT_DIR / "latest.md")
    result.add_argument("--journal", type=Path, default=DEFAULT_DIR / "journal.jsonl")
    result.add_argument("--research-root", type=Path, default=ROOT / "outputs")
    result.add_argument("--fee-rate", type=float, default=0.05)
    return result


def main() -> int:
    args = parser().parse_args()
    airport = read_json(args.airport)
    atomic = read_json(args.atomic)
    if not airport or not atomic:
        raise SystemExit("airport and atomic evidence inputs are required")
    previous_state: dict[str, Any] = {}
    if args.state.exists():
        previous_state = read_json(args.state)
        if previous_state.get("schema_version") not in {
            STATE_SCHEMA_VERSION,
            LEGACY_STATE_SCHEMA_VERSION,
        }:
            raise SystemExit(
                "existing experimental state is invalid; refusing to reset paper accounting"
            )
    board, state, actions = build_operator_paper_portfolio(
        airport,
        atomic,
        previous_state=previous_state,
        token_settlements=settlement_view(args.settlement_cache),
        fee_rate=args.fee_rate,
    )
    health_payload = read_json(args.health)
    checks = health_payload.get("checks") if isinstance(health_payload.get("checks"), list) else []
    board["operator_health"] = {
        "overall_status": health_payload.get("overall_status") or "NO_EVIDENCE",
        "broken_checks": [
            row.get("invariant") or row.get("name")
            for row in checks
            if isinstance(row, dict) and row.get("state") == "BROKEN"
        ],
        "no_evidence_checks": [
            row.get("invariant") or row.get("name")
            for row in checks
            if isinstance(row, dict) and row.get("state") == "NO_EVIDENCE"
        ],
        "decision_influence": False,
    }
    strict_active = (board.get("levels", {}).get("VERIFIED_PAPER", {}).get("active_positions") or {})
    experimental_active = (board.get("levels", {}).get("EXPERIMENTAL_PAPER", {}).get("active_positions") or {})
    board["official_closure_queue"] = [
        {
            "lane": lane,
            "position_id": str(position_id),
            "station": row.get("station"),
            "market_date": row.get("market_date"),
            "side": row.get("side"),
            "bucket_label": row.get("bucket_label"),
            "official_status": "PENDING",
            "decision_influence": False,
        }
        for lane, positions in (
            ("VERIFIED_PAPER", strict_active),
            ("EXPERIMENTAL_PAPER", experimental_active),
        )
        for position_id, row in positions.items()
        if isinstance(row, dict)
    ]
    board["research_lanes"] = research_inventory(args.research_root)
    # Presentation is rendered before any persistent accounting write.  A
    # malformed health row therefore cannot advance state/latest while losing
    # the matching journal action or leaving markdown stale.
    rendered_markdown = render_markdown(board)
    atomic_json(args.state, state)
    atomic_json(args.output_json, board)
    atomic_text(args.output_md, rendered_markdown)
    append_jsonl(args.journal, actions)
    print(json.dumps({"status": "PROVEN", **board["summary"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
