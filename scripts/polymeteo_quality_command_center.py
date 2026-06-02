#!/usr/bin/env python3
"""Unified quality command center for source/signal/strategy/money work.

Read-only. This joins the existing quality reports into one operator view:

- Source Quality: runtime/source repair status and remaining blockers.
- Signal Quality: pre-helicopter and forward-clean readiness.
- Strategy Quality: registry/promotion maturity by strategy family.
- Money Quality: top city+strategy pairs and what blocks real-money progress.

It never enables live trading, changes limits, or sends orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"

SOURCE_PROGRESS_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
SURVIVAL_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
STRATEGY_REGISTRY_JSON = ANALYSIS_DIR / "strategy_registry_status.json"
STRATEGY_PROMOTION_JSON = ANALYSIS_DIR / "thermal_core_strategy_promotion_audit.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
STAKE_READINESS_JSON = ANALYSIS_DIR / "current_stake_readiness_board.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
STRATEGY_EXECUTION_JSON = ANALYSIS_DIR / "strategy_quality_execution_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "polymeteo_quality_command_center.json"
OUTPUT_MD = ANALYSIS_DIR / "polymeteo_quality_command_center.md"
OUTPUT_CSV = ANALYSIS_DIR / "polymeteo_quality_command_center.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def summarize_source(source_payload: Mapping[str, Any]) -> dict[str, Any]:
    rows = payload_rows(source_payload)
    by_status = Counter(str(row.get("repair_status") or "unknown") for row in rows)
    by_lane = Counter(str(row.get("repair_lane") or "unknown") for row in rows)
    still_blocked = [row for row in rows if str(row.get("repair_status") or "") == "still_blocked"]
    ready = [row for row in rows if str(row.get("repair_status") or "") == "repair_ready_to_clear_to_watch"]
    collecting = [row for row in rows if str(row.get("repair_status") or "") == "collecting_clean_samples"]
    return {
        "rows": len(rows),
        "by_status": dict(by_status),
        "by_lane": dict(by_lane),
        "still_blocked": len(still_blocked),
        "ready_to_clear": len(ready),
        "collecting_clean_samples": len(collecting),
        "still_blocked_icaos": [str(row.get("icao") or "") for row in still_blocked],
        "ready_to_clear_icaos": [str(row.get("icao") or "") for row in ready],
        "top_source_repairs": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "lane": row.get("repair_lane"),
                "status": row.get("repair_status"),
                "pass": row.get("consecutive_pass"),
                "need": row.get("required_clean_samples"),
                "blockers": row.get("sample_blockers") or [],
            }
            for row in sorted(
                rows,
                key=lambda row: (
                    0 if str(row.get("repair_status") or "") == "still_blocked" else 1,
                    str(row.get("priority") or "P9"),
                    str(row.get("icao") or ""),
                ),
            )[:8]
        ],
    }


def summarize_signal(pre_payload: Mapping[str, Any], forward_payload: Mapping[str, Any]) -> dict[str, Any]:
    pre_rows = payload_rows(pre_payload)
    forward_rows = payload_rows(forward_payload)
    by_verdict = Counter(str(row.get("verdict") or "unknown") for row in pre_rows)
    by_forward = Counter(str(row.get("status") or "unknown") for row in forward_rows)
    rehearsal = [
        row
        for row in pre_rows
        if str(row.get("verdict") or "") == "pre_helicopter_rehearsal_candidate"
    ]
    watch = [row for row in pre_rows if str(row.get("verdict") or "") == "pre_helicopter_watch"]
    forward_clean = [row for row in forward_rows if str(row.get("status") or "") == "forward_clean"]
    forward_clean_evidence = [row for row in forward_rows if str(row.get("status") or "") == "forward_clean_evidence"]
    return {
        "pre_rows": len(pre_rows),
        "forward_rows": len(forward_rows),
        "pre_by_verdict": dict(by_verdict),
        "forward_by_status": dict(by_forward),
        "pre_helicopter_rehearsal": len(rehearsal),
        "pre_helicopter_watch": len(watch),
        "forward_clean": len(forward_clean),
        "forward_clean_evidence": len(forward_clean_evidence),
        "forward_quality_total": len(forward_clean) + len(forward_clean_evidence),
        "top_pre_watch": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket_c"),
                "price": row.get("current_price"),
                "score": row.get("score"),
                "verdict": row.get("verdict"),
                "blockers": row.get("blockers") or [],
            }
            for row in sorted(pre_rows, key=lambda row: (-safe_int(row.get("score")), str(row.get("icao") or "")))[:8]
        ],
    }


def summarize_survival(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload_rows(payload)
    by_action = summary.get("by_quality_action") if isinstance(summary.get("by_quality_action"), Mapping) else {}
    return {
        "rows": safe_int(summary.get("rows")),
        "by_quality_action": dict(by_action),
        "forward_quality_candidates": summary.get("forward_quality_candidates") if isinstance(summary.get("forward_quality_candidates"), list) else [],
        "promote_watch_shapes": summary.get("promote_watch_shapes") if isinstance(summary.get("promote_watch_shapes"), list) else [],
        "tighten_shapes": summary.get("tighten_shapes") if isinstance(summary.get("tighten_shapes"), list) else [],
        "top_learning": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "action": row.get("quality_action"),
                "score": row.get("quality_score"),
                "survival_rate": row.get("survival_rate"),
                "died": row.get("died"),
                "helicopters": row.get("helicopters"),
                "forward_clean": row.get("forward_clean"),
            }
            for row in sorted(rows, key=lambda row: (-safe_int(row.get("quality_score")), str(row.get("icao") or "")))[:8]
        ],
    }


def summarize_strategy(registry_payload: Mapping[str, Any], promotion_payload: Mapping[str, Any]) -> dict[str, Any]:
    registry_rows = payload_rows(registry_payload)
    promotion_rows = payload_rows(promotion_payload)
    by_status = Counter(str(row.get("status") or "unknown") for row in registry_rows)
    by_verdict = Counter(str(row.get("promotion_verdict") or "unknown") for row in promotion_rows)
    return {
        "strategies": len(registry_rows),
        "by_status": dict(by_status),
        "promotion_classes": len(promotion_rows),
        "promotion_by_verdict": dict(by_verdict),
        "live_ready": by_status.get("live_ready", 0),
        "paper_live_rehearsal": by_status.get("paper_live_rehearsal", 0),
        "top_strategy_work": [
            {
                "strategy": row.get("class") or row.get("family"),
                "status": row.get("status"),
                "verdict": row.get("promotion_verdict"),
                "closed": row.get("closed"),
                "pending": row.get("pending"),
                "reason": row.get("promotion_reason") or row.get("reason"),
                "next_action": row.get("operator_action") or row.get("next_action"),
            }
            for row in sorted(
                promotion_rows,
                key=lambda row: (
                    0 if str(row.get("promotion_verdict") or "") == "eligible_for_operator_live_review" else 1,
                    -safe_int(row.get("closed")),
                    str(row.get("class") or ""),
                ),
            )[:8]
        ],
    }


def summarize_strategy_execution(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return {
        "fresh_missing_quote_rows": safe_int(summary.get("fresh_missing_quote_rows")),
        "legacy_missing_quote_rows": safe_int(summary.get("legacy_missing_quote_rows")),
        "by_action": summary.get("by_action") if isinstance(summary.get("by_action"), Mapping) else {},
    }


def summarize_money(action_payload: Mapping[str, Any], city_payload: Mapping[str, Any]) -> dict[str, Any]:
    action_rows = payload_rows(action_payload)
    city_rows = payload_rows(city_payload)
    by_action = Counter(str(row.get("action") or "unknown") for row in action_rows)
    by_money = Counter(str(row.get("money_status") or "unknown") for row in city_rows)
    manual = [row for row in action_rows if str(row.get("action") or "") == "manual_package_review"]
    wait = [row for row in action_rows if str(row.get("action") or "") == "wait_forward_signal"]
    return {
        "action_rows": len(action_rows),
        "city_rows": len(city_rows),
        "by_action": dict(by_action),
        "by_city_money_status": dict(by_money),
        "manual_package_review": len(manual),
        "wait_forward_signal": len(wait),
        "auto_micro_ready": by_money.get("auto_micro_ready", 0),
        "manual_micro_ready": by_money.get("manual_micro_ready", 0),
        "top_money_pairs": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("score"),
                "entry": row.get("entry_reference"),
                "pnl": row.get("paper_pnl_usd"),
                "action": row.get("action"),
                "forward_status": row.get("forward_status"),
            }
            for row in sorted(
                action_rows,
                key=lambda row: (
                    0 if str(row.get("action") or "") == "manual_package_review" else 1,
                    -safe_int(row.get("score")),
                    -safe_float(row.get("paper_pnl_usd")),
                    str(row.get("icao") or ""),
                ),
            )[:10]
        ],
    }


def summarize_stake_readiness(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return {
        "rows": safe_int(summary.get("rows")),
        "stake_ready_review": safe_int(summary.get("stake_ready_review")),
        "near_stake_watch": safe_int(summary.get("near_stake_watch")),
        "review_only": safe_int(summary.get("review_only")),
        "by_readiness_status": summary.get("by_readiness_status") if isinstance(summary.get("by_readiness_status"), Mapping) else {},
        "top_stake_ready": summary.get("top_stake_ready") if isinstance(summary.get("top_stake_ready"), list) else [],
        "top_near_stake": summary.get("top_near_stake") if isinstance(summary.get("top_near_stake"), list) else [],
        "top_review_only": summary.get("top_review_only") if isinstance(summary.get("top_review_only"), list) else [],
    }


def build_quality_tasks(
    source: Mapping[str, Any],
    signal: Mapping[str, Any],
    survival: Mapping[str, Any],
    strategy: Mapping[str, Any],
    money: Mapping[str, Any],
) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    if safe_int(source.get("still_blocked")):
        tasks.append(
            {
                "priority": "P0",
                "layer": "source",
                "task": "repair still-blocked runtime sources",
                "target": ",".join(source.get("still_blocked_icaos") or []),
                "why": "money cannot trust dirty actual/settlement runtime",
            }
        )
    if safe_int(signal.get("forward_clean")) == 0:
        tasks.append(
            {
                "priority": "P0",
                "layer": "signal",
                "task": "convert pre-helicopter watch into forward-clean evidence",
                "target": "pre_helicopter_detector",
                "why": "auto_micro_ready stays 0 until signals prove they appeared before movement",
            }
        )
    if survival.get("tighten_shapes"):
        tasks.append(
            {
                "priority": "P1",
                "layer": "signal",
                "task": "review high-dead pre-signal shapes",
                "target": ",".join(str(item) for item in survival.get("tighten_shapes") or [])[:120],
                "why": "dead-rate learning should tune watch priority without killing soft discovery",
            }
        )
    if survival.get("promote_watch_shapes"):
        tasks.append(
            {
                "priority": "P1",
                "layer": "signal",
                "task": "track promoted watch shapes for forward-clean conversion",
                "target": ",".join(str(item) for item in survival.get("promote_watch_shapes") or [])[:120],
                "why": "surviving watch shapes are the best candidates for the next clean pre-move signal",
            }
        )
    if safe_int(strategy.get("paper_live_rehearsal")):
        tasks.append(
            {
                "priority": "P1",
                "layer": "strategy",
                "task": "close quote/exit coverage for rehearsal strategies",
                "target": "YES/printed-lag/Bucket Flip",
                "why": "paper-live rehearsal must close cleanly before money promotion",
            }
        )
    if safe_int(money.get("manual_package_review")):
        tasks.append(
            {
                "priority": "P1",
                "layer": "money",
                "task": "prepare manual micro packages for top pairs",
                "target": ",".join(str(row.get("icao") or "") for row in money.get("top_money_pairs") or [] if row.get("action") == "manual_package_review")[:120],
                "why": "$1 review package is the next controlled money step, not auto-live",
            }
        )
    return tasks


def build_closure_gates(
    source: Mapping[str, Any],
    signal: Mapping[str, Any],
    strategy: Mapping[str, Any],
    strategy_exec: Mapping[str, Any],
    money: Mapping[str, Any],
) -> list[dict[str, Any]]:
    source_blocked = safe_int(source.get("still_blocked"))
    forward_clean = safe_int(signal.get("forward_quality_total"))
    pre_rehearsal = safe_int(signal.get("pre_helicopter_rehearsal"))
    fresh_missing = safe_int(strategy_exec.get("fresh_missing_quote_rows"))
    manual_packages = safe_int(money.get("manual_package_review"))
    auto_micro = safe_int(money.get("auto_micro_ready"))
    return [
        {
            "gate": "source_runtime_clean",
            "status": "pass" if source_blocked == 0 else "open",
            "remaining": source_blocked,
            "target": "0 still-blocked source rows",
            "why": "dirty source/runtime rows cannot be used for money-quality decisions",
        },
        {
            "gate": "pre_signal_exists",
            "status": "pass" if pre_rehearsal > 0 else "open",
            "remaining": 0 if pre_rehearsal > 0 else 1,
            "target": "at least 1 pre-helicopter rehearsal candidate",
            "why": "the model must see a candidate before the move",
        },
        {
            "gate": "forward_clean_exists",
            "status": "pass" if forward_clean > 0 else "open",
            "remaining": 0 if forward_clean > 0 else 1,
            "target": "at least 1 forward_clean candidate",
            "why": "quality needs proof that the signal happened before repricing; money still needs separate ladder gates",
        },
        {
            "gate": "fresh_quote_capture_clean",
            "status": "pass" if fresh_missing == 0 else "open",
            "remaining": fresh_missing,
            "target": "0 fresh missing quote rows",
            "why": "fresh quote holes would corrupt paper/live rehearsal stats",
        },
        {
            "gate": "manual_micro_package_ready",
            "status": "pass" if manual_packages > 0 else "open",
            "remaining": 0 if manual_packages > 0 else 1,
            "target": "at least 1 manual micro package",
            "why": "manual $1 review is the first controlled money step",
        },
        {
            "gate": "auto_micro_ready",
            "status": "optional" if auto_micro == 0 else "pass",
            "remaining": 0 if auto_micro > 0 else 1,
            "target": "auto_micro_ready can remain 0 until forward_clean is proven",
            "why": "quality can close before auto-money; auto is the next topic",
        },
    ]


def summarize_closure(gates: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    required = [gate for gate in gates if gate.get("status") != "optional"]
    passed = [gate for gate in required if gate.get("status") == "pass"]
    open_required = [gate for gate in required if gate.get("status") != "pass"]
    return {
        "required_gates": len(required),
        "passed_required_gates": len(passed),
        "open_required_gates": len(open_required),
        "quality_close_percent": round((len(passed) / len(required)) * 100.0, 1) if required else 100.0,
        "open_gate_names": [gate.get("gate") for gate in open_required],
        "remaining_units": {
            str(gate.get("gate")): gate.get("remaining")
            for gate in open_required
        },
    }


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    source = summarize_source(read_json(SOURCE_PROGRESS_JSON))
    signal = summarize_signal(read_json(PRE_HELICOPTER_JSON), read_json(FORWARD_JSON))
    survival = summarize_survival(read_json(SURVIVAL_JSON))
    strategy = summarize_strategy(read_json(STRATEGY_REGISTRY_JSON), read_json(STRATEGY_PROMOTION_JSON))
    strategy_exec = summarize_strategy_execution(read_json(STRATEGY_EXECUTION_JSON))
    money = summarize_money(read_json(MONEY_ACTION_JSON), read_json(CITY_MONEY_JSON))
    stake = summarize_stake_readiness(read_json(STAKE_READINESS_JSON))
    tasks = build_quality_tasks(source, signal, survival, strategy, money)
    closure_gates = build_closure_gates(source, signal, strategy, strategy_exec, money)
    closure = summarize_closure(closure_gates)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "polymeteo_quality_command_center",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "source_still_blocked": source.get("still_blocked"),
            "source_ready_to_clear": source.get("ready_to_clear"),
            "pre_helicopter_rehearsal": signal.get("pre_helicopter_rehearsal"),
            "pre_helicopter_watch": signal.get("pre_helicopter_watch"),
            "forward_clean": signal.get("forward_clean"),
            "forward_clean_evidence": signal.get("forward_clean_evidence"),
            "forward_quality_total": signal.get("forward_quality_total"),
            "signal_survival_rows": survival.get("rows"),
            "signal_promote_watch_shapes": len(survival.get("promote_watch_shapes") or []),
            "signal_tighten_shapes": len(survival.get("tighten_shapes") or []),
            "strategy_live_ready": strategy.get("live_ready"),
            "strategy_paper_live_rehearsal": strategy.get("paper_live_rehearsal"),
            "money_manual_package_review": money.get("manual_package_review"),
            "money_auto_micro_ready": money.get("auto_micro_ready"),
            "stake_ready_review": stake.get("stake_ready_review"),
            "near_stake_watch": stake.get("near_stake_watch"),
            "review_only": stake.get("review_only"),
            "quality_tasks": len(tasks),
            "quality_close_percent": closure.get("quality_close_percent"),
            "quality_open_required_gates": closure.get("open_required_gates"),
        },
        "source_quality": source,
        "signal_quality": signal,
        "signal_survival_quality": survival,
        "strategy_quality": strategy,
        "strategy_execution_quality": strategy_exec,
        "money_quality": money,
        "current_stake_readiness": stake,
        "quality_closure": closure,
        "quality_closure_gates": closure_gates,
        "quality_tasks": tasks,
        "source_paths": {
            "source_progress": str(SOURCE_PROGRESS_JSON),
            "pre_helicopter": str(PRE_HELICOPTER_JSON),
            "forward": str(FORWARD_JSON),
            "signal_survival": str(SURVIVAL_JSON),
            "strategy_registry": str(STRATEGY_REGISTRY_JSON),
            "strategy_promotion": str(STRATEGY_PROMOTION_JSON),
            "money_action": str(MONEY_ACTION_JSON),
            "stake_readiness": str(STAKE_READINESS_JSON),
            "city_money": str(CITY_MONEY_JSON),
            "strategy_execution": str(STRATEGY_EXECUTION_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo Quality Command Center",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Source still blocked: **{s.get('source_still_blocked')}**; ready to clear: **{s.get('source_ready_to_clear')}**",
        f"- Signal: pre rehearsal **{s.get('pre_helicopter_rehearsal')}**, pre watch **{s.get('pre_helicopter_watch')}**, forward clean **{s.get('forward_clean')}**",
        f"- Forward evidence: **{s.get('forward_clean_evidence')}**, forward quality total **{s.get('forward_quality_total')}**",
        f"- Signal survival: rows **{s.get('signal_survival_rows')}**, promote watch **{s.get('signal_promote_watch_shapes')}**, tighten **{s.get('signal_tighten_shapes')}**",
        f"- Strategy: live ready **{s.get('strategy_live_ready')}**, paper-live rehearsal **{s.get('strategy_paper_live_rehearsal')}**",
        f"- Money: manual package **{s.get('money_manual_package_review')}**, auto micro **{s.get('money_auto_micro_ready')}**",
        f"- Current stake: stake-ready **{s.get('stake_ready_review')}**, near **{s.get('near_stake_watch')}**, review-only **{s.get('review_only')}**",
        f"- Quality closure: **{s.get('quality_close_percent')}%**, open required gates **{s.get('quality_open_required_gates')}**",
        "",
        "## Closure Gates",
        "",
        "| Gate | Status | Remaining | Target | Why |",
        "|---|---|---:|---|---|",
    ]
    for row in payload.get("quality_closure_gates") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('gate')} | {row.get('status')} | {row.get('remaining')} | {row.get('target')} | {row.get('why')} |"
            )
    lines.extend([
        "",
        "## Quality Tasks",
        "",
        "| Priority | Layer | Task | Target | Why |",
        "|---|---|---|---|---|",
    ])
    for row in payload.get("quality_tasks") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('priority')} | {row.get('layer')} | {row.get('task')} | `{row.get('target')}` | {row.get('why')} |"
            )
    lines.extend(["", "## Signal Survival", "", "| Action | Score | ICAO | Strategy | Side | Survival | Died | Heli | Forward |", "|---|---:|---:|---|---:|---:|---:|---:|---:|"])
    survival = payload.get("signal_survival_quality") if isinstance(payload.get("signal_survival_quality"), Mapping) else {}
    for row in survival.get("top_learning") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {action} | {score} | `{icao}` | {strategy} | {side} | {survival} | {died} | {heli} | {forward} |".format(
                    action=row.get("action"),
                    score=row.get("score"),
                    icao=row.get("icao"),
                    strategy=row.get("strategy"),
                    side=row.get("side"),
                    survival=row.get("survival_rate"),
                    died=row.get("died"),
                    heli=row.get("helicopters"),
                    forward=row.get("forward_clean"),
                )
            )
    lines.extend(["", "## Top Money Pairs", "", "| Action | Score | ICAO | Strategy | Side | Bucket | Entry | PnL | Forward |", "|---|---:|---:|---|---:|---:|---:|---:|---|"])
    money = payload.get("money_quality") if isinstance(payload.get("money_quality"), Mapping) else {}
    for row in money.get("top_money_pairs") or []:
        if isinstance(row, Mapping):
            lines.append(
                "| {action} | {score} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {pnl} | {forward} |".format(
                    action=row.get("action"),
                    score=row.get("score"),
                    icao=row.get("icao"),
                    strategy=row.get("strategy"),
                    side=row.get("side"),
                    bucket=row.get("bucket"),
                    entry=row.get("entry"),
                    pnl=row.get("pnl"),
                    forward=row.get("forward_status"),
                )
            )
    return "\n".join(lines) + "\n"


CSV_FIELDS = ["priority", "layer", "task", "target", "why"]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("quality_tasks") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_quality_command_center(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_quality_command_center()
    s = payload["summary"]
    print(
        "polymeteo_quality_command_center "
        f"source_blocked={s['source_still_blocked']} "
        f"pre_rehearsal={s['pre_helicopter_rehearsal']} "
        f"manual={s['money_manual_package_review']} "
        f"auto_micro={s['money_auto_micro_ready']}"
    )


if __name__ == "__main__":
    main()
