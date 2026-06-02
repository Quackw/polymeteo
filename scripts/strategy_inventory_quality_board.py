#!/usr/bin/env python3
"""Unified strategy inventory and quality board.

This report answers: which strategies are real candidates, which are still
learning, and which are just noisy support/research. It joins registry status,
watch/helicopter evidence, pre-signal survival, money ladder, quote/exit bridge,
and strategy-quality actions.

Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
REGISTRY_JSON = ANALYSIS_DIR / "strategy_registry_status.json"
WATCH_QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PROMOTION_MATRIX_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
PRE_SIGNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
SURVIVAL_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
QUOTE_BRIDGE_JSON = ANALYSIS_DIR / "thermal_core_quote_exit_bridge_audit.json"
STRATEGY_QUALITY_JSON = ANALYSIS_DIR / "strategy_quality_execution_board.json"
PRINTED_V2_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "strategy_inventory_quality_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_inventory_quality_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_inventory_quality_board.csv"


CORE_STRATEGIES = {
    "printed_bucket_market_lag_v2",
    "printed_bucket_market_lag",
    "post_peak_upper_NO",
    "pre_peak_stall_upper_NO",
    "yes_ladder_hot",
    "confirmed_bucket_lag",
    "bucket_flip_printed_YES",
    "bucket_flip_upper_NO",
    "yes_lp_confirmed_bucket_repricing",
    "yes_lp_ladder_hot_repricing",
}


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


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def strategy_name(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or row.get("thermal_core_label") or row.get("family") or "").strip()


def add_counter(target: dict[str, Counter], strategy: str, field: str, amount: int = 1) -> None:
    if strategy:
        target[strategy][field] += amount


def aggregate_watch(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for row in rows(payload):
        strategy = strategy_name(row)
        if not strategy:
            continue
        out[strategy]["watch_rows"] += 1
        outcome = str(row.get("outcome") or "")
        if outcome == "helicopter":
            out[strategy]["helicopters"] += 1
        elif outcome == "died":
            out[strategy]["died"] += 1
        elif outcome in {"pending_quote_path", "developing_or_partial"}:
            out[strategy]["pending_or_developing"] += 1
    return out


def aggregate_pre(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for row in rows(payload):
        strategy = strategy_name(row)
        if not strategy:
            continue
        out[strategy]["pre_signal_rows"] += 1
        outcome = str(row.get("outcome") or "")
        if outcome == "proven_pre_helicopter":
            out[strategy]["proven_pre_helicopter"] += 1
        elif outcome == "died":
            out[strategy]["pre_signal_died"] += 1
        elif outcome in {"pending_quote_path", "developing_or_partial"}:
            out[strategy]["pre_signal_pending_or_developing"] += 1
    return out


def aggregate_survival(payload: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {"quality_actions": Counter(), "scores": [], "top_icaos": []})
    for row in rows(payload):
        strategy = strategy_name(row)
        if not strategy:
            continue
        item = grouped[strategy]
        item["quality_actions"][str(row.get("quality_action") or "unknown")] += 1
        score = safe_float(row.get("quality_score"))
        if score is not None:
            item["scores"].append(score)
        icao = str(row.get("icao") or "")
        if icao and len(item["top_icaos"]) < 8:
            item["top_icaos"].append(icao)
    out = {}
    for strategy, item in grouped.items():
        scores = item["scores"]
        out[strategy] = {
            "quality_actions": dict(item["quality_actions"]),
            "avg_quality_score": round(sum(scores) / len(scores), 3) if scores else None,
            "top_icaos": item["top_icaos"],
        }
    return out


def aggregate_ladder(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for row in rows(payload):
        strategy = strategy_name(row)
        if not strategy:
            continue
        ladder = str(row.get("ladder") or "unknown")
        out[strategy][f"ladder_{ladder}"] += 1
    return out


def aggregate_actions(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = defaultdict(Counter)
    for row in rows(payload):
        strategy = strategy_name(row)
        if not strategy:
            continue
        action = str(row.get("action") or "unknown")
        out[strategy][f"action_{action}"] += 1
    return out


def bridge_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        strategy = strategy_name(row)
        if strategy:
            out[strategy] = row
    return out


def registry_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        strategy = strategy_name(row)
        if strategy:
            out[strategy] = row
        family = str(row.get("family") or "")
        if family and family not in out:
            out[family] = row
    return out


def collect_strategies(*payloads: Mapping[str, Any]) -> set[str]:
    names = set(CORE_STRATEGIES)
    for payload in payloads:
        for row in rows(payload):
            name = strategy_name(row)
            if name:
                names.add(name)
    return names


def classify_strategy(row: Mapping[str, Any]) -> tuple[str, str, list[str]]:
    helicopters = safe_int(row.get("helicopters"))
    forward_clean = safe_int(row.get("proven_pre_helicopter"))
    watch_rows = safe_int(row.get("watch_rows"))
    died = safe_int(row.get("died")) + safe_int(row.get("pre_signal_died"))
    manual_ready = safe_int(row.get("manual_micro_ready"))
    paper_rehearsal = safe_int(row.get("paper_live_rehearsal"))
    fresh_missing = safe_int(row.get("fresh_missing_quote_rows"))
    legacy_missing = safe_int(row.get("legacy_missing_quote_rows"))
    registry_status = str(row.get("registry_status") or "")
    blockers: list[str] = []

    if fresh_missing > 0:
        blockers.append("fresh_quote_capture_gap")
    if legacy_missing > 0:
        blockers.append("legacy_quote_backfill_or_quarantine")
    if registry_status in {"blocked", "research"}:
        blockers.append(f"registry:{registry_status}")
    if died >= max(3, helicopters + forward_clean + 2):
        blockers.append("too_many_dead_signals")

    if manual_ready > 0 or forward_clean > 0:
        if blockers:
            return "manual_review_with_blockers", "has forward/manual evidence but blockers must clear first", blockers
        return "manual_micro_candidate", "has forward/manual evidence worth operator review", blockers
    if paper_rehearsal > 0 or helicopters >= 3:
        return "paper_rehearsal", "has repeated helicopter/paper evidence; keep rehearsal and forward tracking", blockers
    if watch_rows > 0 or row.get("survival_actions"):
        return "watch_learning", "has learning evidence but not enough current forward proof", blockers
    if registry_status in {"support", "research", "blocked"}:
        return "support_or_research", "strategy is not a money lane right now", blockers
    return "no_evidence_yet", "no meaningful scored evidence in current boards", blockers


def score_strategy(row: Mapping[str, Any]) -> int:
    score = 0
    score += safe_int(row.get("helicopters")) * 8
    score += safe_int(row.get("proven_pre_helicopter")) * 18
    score += safe_int(row.get("manual_micro_ready")) * 25
    score += safe_int(row.get("paper_live_rehearsal")) * 10
    score += safe_int(row.get("watch_rows"))
    score -= safe_int(row.get("died")) * 3
    score -= safe_int(row.get("pre_signal_died")) * 3
    score -= safe_int(row.get("fresh_missing_quote_rows")) * 5
    score -= min(safe_int(row.get("legacy_missing_quote_rows")), 20)
    return max(score, 0)


def build_payload(
    *,
    registry_json: Path = REGISTRY_JSON,
    watch_queue_json: Path = WATCH_QUEUE_JSON,
    promotion_matrix_json: Path = PROMOTION_MATRIX_JSON,
    pre_signal_json: Path = PRE_SIGNAL_JSON,
    survival_json: Path = SURVIVAL_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    quote_bridge_json: Path = QUOTE_BRIDGE_JSON,
    strategy_quality_json: Path = STRATEGY_QUALITY_JSON,
    printed_v2_json: Path = PRINTED_V2_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    registry_payload = read_json(registry_json)
    watch_payload = read_json(watch_queue_json)
    promotion_payload = read_json(promotion_matrix_json)
    pre_payload = read_json(pre_signal_json)
    survival_payload = read_json(survival_json)
    ladder_payload = read_json(money_ladder_json)
    action_payload = read_json(money_action_json)
    bridge_payload = read_json(quote_bridge_json)
    quality_payload = read_json(strategy_quality_json)
    printed_payload = read_json(printed_v2_json)

    registry = registry_by_strategy(registry_payload)
    watch = aggregate_watch(watch_payload)
    pre = aggregate_pre(pre_payload)
    survival = aggregate_survival(survival_payload)
    ladder = aggregate_ladder(ladder_payload)
    actions = aggregate_actions(action_payload)
    bridge = bridge_by_strategy(bridge_payload)
    quality_bridge = bridge_by_strategy(quality_payload)

    strategy_names = collect_strategies(
        registry_payload,
        watch_payload,
        promotion_payload,
        pre_payload,
        survival_payload,
        ladder_payload,
        action_payload,
        bridge_payload,
        quality_payload,
        printed_payload,
    )

    out_rows: list[dict[str, Any]] = []
    for strategy in sorted(strategy_names):
        reg = registry.get(strategy, {})
        bridge_row = bridge.get(strategy) or quality_bridge.get(strategy) or {}
        survival_row = survival.get(strategy, {})
        counters = Counter()
        counters.update(watch.get(strategy, {}))
        counters.update(pre.get(strategy, {}))
        counters.update(ladder.get(strategy, {}))
        counters.update(actions.get(strategy, {}))
        row = {
            "strategy": strategy,
            "family": reg.get("family"),
            "side": reg.get("side"),
            "registry_status": reg.get("status"),
            "promotion_verdict": reg.get("promotion_verdict"),
            "intent": reg.get("intent"),
            "watch_rows": counters.get("watch_rows", 0),
            "helicopters": counters.get("helicopters", 0),
            "died": counters.get("died", 0),
            "pending_or_developing": counters.get("pending_or_developing", 0),
            "pre_signal_rows": counters.get("pre_signal_rows", 0),
            "proven_pre_helicopter": counters.get("proven_pre_helicopter", 0),
            "pre_signal_died": counters.get("pre_signal_died", 0),
            "pre_signal_pending_or_developing": counters.get("pre_signal_pending_or_developing", 0),
            "manual_micro_ready": counters.get("ladder_manual_micro_ready", 0),
            "auto_micro_ready": counters.get("ladder_auto_micro_ready", 0),
            "paper_live_rehearsal": counters.get("ladder_paper_live_rehearsal", 0),
            "money_blocked": counters.get("ladder_blocked", 0),
            "manual_package_review": counters.get("action_manual_package_review", 0),
            "wait_forward_signal": counters.get("action_wait_forward_signal", 0),
            "paper_rehearsal_action": counters.get("action_paper_rehearsal", 0),
            "blocked_repair_action": counters.get("action_blocked_repair", 0),
            "survival_actions": survival_row.get("quality_actions") or {},
            "avg_quality_score": survival_row.get("avg_quality_score"),
            "top_icaos": survival_row.get("top_icaos") or [],
            "closed_exits": bridge_row.get("closed"),
            "pending_exits": bridge_row.get("pending"),
            "wins": bridge_row.get("wins"),
            "losses_or_flat": bridge_row.get("losses_or_flat"),
            "paper_pnl_usd": bridge_row.get("paper_pnl_usd"),
            "win_rate_closed": bridge_row.get("win_rate_closed"),
            "fresh_missing_quote_rows": bridge_row.get("fresh_missing_quote_rows"),
            "legacy_missing_quote_rows": bridge_row.get("legacy_missing_quote_rows"),
            "bridge_action": bridge_row.get("bridge_action") or bridge_row.get("action"),
            "bridge_reason": bridge_row.get("bridge_reason") or bridge_row.get("action_detail"),
            "money_allowed_by_this_report": False,
        }
        status, reason, blockers = classify_strategy(row)
        row["strategy_quality_status"] = status
        row["quality_reason"] = reason
        row["blockers"] = blockers
        row["strategy_score"] = score_strategy(row)
        out_rows.append(row)

    order = {
        "manual_micro_candidate": 0,
        "manual_review_with_blockers": 1,
        "paper_rehearsal": 2,
        "watch_learning": 3,
        "support_or_research": 4,
        "no_evidence_yet": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("strategy_quality_status")), 9), -safe_int(row.get("strategy_score")), str(row.get("strategy"))))
    by_status = Counter(str(row.get("strategy_quality_status")) for row in out_rows)
    by_registry = Counter(str(row.get("registry_status") or "unknown") for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_inventory_quality_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "strategies": len(out_rows),
            "by_strategy_quality_status": dict(by_status),
            "by_registry_status": dict(by_registry),
            "manual_micro_candidates": [row["strategy"] for row in out_rows if row.get("strategy_quality_status") == "manual_micro_candidate"],
            "paper_rehearsal_strategies": [row["strategy"] for row in out_rows if row.get("strategy_quality_status") == "paper_rehearsal"],
            "watch_learning_strategies": [row["strategy"] for row in out_rows if row.get("strategy_quality_status") == "watch_learning"],
            "top_money_path": [
                {
                    "strategy": row.get("strategy"),
                    "status": row.get("strategy_quality_status"),
                    "score": row.get("strategy_score"),
                    "helicopters": row.get("helicopters"),
                    "forward_clean": row.get("proven_pre_helicopter"),
                    "manual_ready": row.get("manual_micro_ready"),
                    "blockers": row.get("blockers"),
                }
                for row in out_rows[:8]
            ],
            "money_allowed_by_this_report": False,
        },
        "rows": out_rows,
        "source_paths": {
            "registry_json": str(registry_json),
            "watch_queue_json": str(watch_queue_json),
            "promotion_matrix_json": str(promotion_matrix_json),
            "pre_signal_json": str(pre_signal_json),
            "survival_json": str(survival_json),
            "money_ladder_json": str(money_ladder_json),
            "money_action_json": str(money_action_json),
            "quote_bridge_json": str(quote_bridge_json),
            "strategy_quality_json": str(strategy_quality_json),
            "printed_v2_json": str(printed_v2_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Strategy Inventory Quality Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only strategy inventory**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Strategies: **{s.get('strategies')}**",
        f"- By status: `{s.get('by_strategy_quality_status')}`",
        f"- Manual micro candidates: `{s.get('manual_micro_candidates')}`",
        f"- Paper rehearsal strategies: `{s.get('paper_rehearsal_strategies')}`",
        "",
        "| Status | Strategy | Score | Registry | Watch | Helicopters | Pre-clean | Manual | Paper | Died | Bridge | Blockers |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows(payload):
        lines.append(
            "| {status} | `{strategy}` | {score} | {registry} | {watch} | {heli} | {pre} | {manual} | {paper} | {died} | {bridge} | `{blockers}` |".format(
                status=row.get("strategy_quality_status"),
                strategy=row.get("strategy"),
                score=row.get("strategy_score"),
                registry=row.get("registry_status") or "—",
                watch=row.get("watch_rows"),
                heli=row.get("helicopters"),
                pre=row.get("proven_pre_helicopter"),
                manual=row.get("manual_micro_ready"),
                paper=row.get("paper_live_rehearsal"),
                died=safe_int(row.get("died")) + safe_int(row.get("pre_signal_died")),
                bridge=row.get("bridge_action") or "—",
                blockers=row.get("blockers"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "strategy_quality_status",
    "strategy",
    "strategy_score",
    "registry_status",
    "promotion_verdict",
    "watch_rows",
    "helicopters",
    "died",
    "pre_signal_rows",
    "proven_pre_helicopter",
    "pre_signal_died",
    "manual_micro_ready",
    "auto_micro_ready",
    "paper_live_rehearsal",
    "manual_package_review",
    "wait_forward_signal",
    "fresh_missing_quote_rows",
    "legacy_missing_quote_rows",
    "paper_pnl_usd",
    "blockers",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows(payload):
            flat = dict(row)
            flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
            writer.writerow(flat)


def run_strategy_inventory_quality_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_strategy_inventory_quality_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
