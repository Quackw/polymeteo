#!/usr/bin/env python3
from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gates.project_support_layer_rollout import (  # noqa: E402
    historical_hint_card_enabled,
    historical_hint_pm_enabled,
    pm_model_signal_enabled,
    pm_range_hint_enabled,
    support_layer_gate_decision,
    support_layer_rollout_stage,
)
from core.telegram_weather_card import build_telegram_weather_card, render_telegram_weather_card  # noqa: E402
from scripts.build_global_card_audit import _build_supported_city_snapshots  # noqa: E402
from scripts.polymeteo_backtest_post_analysis import write_csv  # noqa: E402


REPORTS_DIR = ROOT / "reports" / "analysis"
FLOW_MD = REPORTS_DIR / "final_card_flow.md"
FLOW_MATRIX_CSV = REPORTS_DIR / "final_card_flow_matrix.csv"
ROLLOUT_CHECKLIST_MD = REPORTS_DIR / "rollout_checklist.md"
ROLLOUT_DECISIONS_MD = REPORTS_DIR / "rollout_gate_decisions.md"


def _block_positions(rendered: str) -> Dict[str, int]:
    labels = {
        "current_state": rendered.find("Сейчас:"),
        "variables": rendered.find("<b>Основа</b>"),
        "max": rendered.find("<b>Максимум дня:</b>"),
        "reasoning": rendered.find("<b>Почему:</b>"),
        "range_hint": rendered.find("<b>Диапазон:</b>"),
        "historical_hint": rendered.find("<b>Исторический хвост:</b>"),
        "conclusion": rendered.find("<b>Вывод</b>"),
        "airport": rendered.find("<b>Аэропорт:</b>"),
    }
    return labels


def _flow_order_ok(card: Dict[str, Any], rendered: str) -> bool:
    pos = _block_positions(rendered)
    required = [pos["current_state"], pos["variables"], pos["max"], pos["reasoning"], pos["conclusion"], pos["airport"]]
    if any(value < 0 for value in required):
        return False
    order = [pos["current_state"], pos["variables"], pos["max"], pos["reasoning"]]
    if card.get("range_hint_visible"):
        if pos["range_hint"] < 0:
            return False
        order.append(pos["range_hint"])
    if card.get("historical_hint_visible"):
        if pos["historical_hint"] < 0:
            return False
        order.append(pos["historical_hint"])
    order.extend([pos["conclusion"], pos["airport"]])
    return order == sorted(order)


def _duplication_issue(card: Dict[str, Any]) -> str:
    reasoning = str(card.get("reasoning") or "").strip().casefold()
    conclusion = str(card.get("conclusion") or "").strip().casefold()
    if conclusion and conclusion.rstrip(".") in reasoning:
        return "reasoning_repeats_conclusion"
    historical = str(card.get("historical_hint") or "").strip().casefold()
    if card.get("historical_hint_visible") and historical and historical.rstrip(".") in reasoning:
        return "historical_repeats_reasoning"
    return ""


def _build_rows() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for snapshot in _build_supported_city_snapshots():
        card = build_telegram_weather_card(snapshot, mode="standard")
        rendered = render_telegram_weather_card(snapshot, mode="standard")
        positions = _block_positions(rendered)
        row = {
            "icao": snapshot.get("icao"),
            "city": snapshot.get("city_name"),
            "truth_status": card["scenario"].get("market_truth_mode"),
            "current_state_present": positions["current_state"] >= 0,
            "variables_present": positions["variables"] >= 0,
            "max_present": positions["max"] >= 0,
            "reasoning_present": positions["reasoning"] >= 0,
            "range_hint_visible": bool(card.get("range_hint_visible")),
            "historical_hint_visible": bool(card.get("historical_hint_visible")),
            "conclusion_present": positions["conclusion"] >= 0,
            "airport_present": positions["airport"] >= 0,
            "flow_order_ok": _flow_order_ok(card, rendered),
            "duplication_issue": _duplication_issue(card),
            "range_stage": support_layer_rollout_stage("range_hint"),
            "historical_stage": support_layer_rollout_stage("historical_hint"),
            "model_stage": support_layer_rollout_stage("model_signal"),
        }
        row["status"] = "clean" if row["flow_order_ok"] and not row["duplication_issue"] else "needs_fix"
        rows.append(row)
    rows.sort(key=lambda item: str(item.get("icao") or ""))
    return rows


def _render_flow_report(rows: List[Dict[str, Any]]) -> str:
    clean = sum(1 for row in rows if row["status"] == "clean")
    historical_visible = sum(1 for row in rows if row["historical_hint_visible"])
    range_visible = sum(1 for row in rows if row["range_hint_visible"])
    lines = [
        "# Final Card Flow",
        "",
        "- Финальный порядок карточки зафиксирован как `Current state -> Variables -> Max / market reference -> Reasoning -> Range hint -> Historical hint -> Conclusion -> Airport note`.",
        "- Truth contract остаётся главным: support layers видны только если проходят свой rollout-gate и не спорят с финальным смыслом.",
        f"- Supported cities checked: {len(rows)}",
        f"- Clean flow rows: {clean}",
        f"- Range hint visible rows: {range_visible}",
        f"- Historical hint visible rows: {historical_visible}",
        "",
        "| ICAO | City | Truth | Flow | Range | Historical | Status |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {icao} | {city} | {truth} | {flow} | {range_visible} | {hist_visible} | {status} |".format(
                icao=row["icao"],
                city=row["city"],
                truth=row["truth_status"] or "—",
                flow="ok" if row["flow_order_ok"] else "bad",
                range_visible="visible" if row["range_hint_visible"] else "hidden",
                hist_visible="visible" if row["historical_hint_visible"] else "hidden",
                status=row["status"],
            )
        )
    return "\n".join(lines) + "\n"


def _render_rollout_checklist() -> str:
    return "\n".join(
        [
            "# Rollout Checklist",
            "",
            "1. Есть ли conflict с settlement truth?",
            "2. Не стал ли card flow длиннее без новой пользы?",
            "3. Не спорит ли range-hint с reasoning или final conclusion?",
            "4. Не спорит ли historical hint с current state?",
            "5. Не выросла ли confidence искусственно из-за support layers?",
            "6. Не появился ли шум на low-confidence или display-only городах?",
            "7. Карточка по-прежнему читается быстро обычным пользователем?",
            "",
            "Если хотя бы один пункт не проходит, слой остаётся на предыдущем rollout-gate.",
            "",
        ]
    )


def _render_rollout_decisions() -> str:
    layers = [
        ("model_signal", "card"),
        ("model_signal", "pm"),
        ("range_hint", "card"),
        ("range_hint", "pm"),
        ("historical_hint", "card"),
        ("historical_hint", "pm"),
    ]
    lines = [
        "# Rollout Gate Decisions",
        "",
        "- Support layers включаются только ступенчато: `shadow_only -> card_only / pm_only -> limited_cities -> full_live`.",
        "",
        "| Layer | Surface | Stage | Enabled | Reason |",
        "|---|---|---|---|---|",
    ]
    for layer, surface in layers:
        decision = support_layer_gate_decision(layer, surface, icao="LLBG")
        lines.append(
            "| {layer} | {surface} | {stage} | {enabled} | {reason} |".format(
                layer=layer,
                surface=surface,
                stage=decision["stage"],
                enabled="yes" if decision["enabled"] else "no",
                reason=decision["reason"],
            )
        )
    lines.extend(
        [
            "",
            f"- Historical hint card gate: {'enabled' if historical_hint_card_enabled('LLBG') else 'disabled'}",
            f"- Historical hint pm gate: {'enabled' if historical_hint_pm_enabled('LLBG') else 'disabled'}",
            f"- Range hint card gate: {'enabled' if support_layer_gate_decision('range_hint', 'card')['enabled'] else 'disabled'}",
            f"- Range hint pm gate: {'enabled' if pm_range_hint_enabled() else 'disabled'}",
            f"- Model layer pm gate: {'enabled' if pm_model_signal_enabled() else 'disabled'}",
            "",
        ]
    )
    return "\n".join(lines)


def build_final_card_flow_outputs(repo_root: Path = ROOT) -> Dict[str, str]:
    rows = _build_rows()
    write_csv(repo_root / FLOW_MATRIX_CSV, rows)
    (repo_root / FLOW_MD).write_text(_render_flow_report(rows), encoding="utf-8")
    (repo_root / ROLLOUT_CHECKLIST_MD).write_text(_render_rollout_checklist(), encoding="utf-8")
    (repo_root / ROLLOUT_DECISIONS_MD).write_text(_render_rollout_decisions(), encoding="utf-8")
    return {
        "final_card_flow_path": str(repo_root / FLOW_MD),
        "final_card_flow_matrix_path": str(repo_root / FLOW_MATRIX_CSV),
        "rollout_checklist_path": str(repo_root / ROLLOUT_CHECKLIST_MD),
        "rollout_gate_decisions_path": str(repo_root / ROLLOUT_DECISIONS_MD),
    }


def main() -> None:
    outputs = build_final_card_flow_outputs(ROOT)
    print(outputs["final_card_flow_path"])
    print(outputs["final_card_flow_matrix_path"])
    print(outputs["rollout_checklist_path"])
    print(outputs["rollout_gate_decisions_path"])


if __name__ == "__main__":
    main()
