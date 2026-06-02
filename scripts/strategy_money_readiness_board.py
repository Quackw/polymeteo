#!/usr/bin/env python3
"""Practical money-readiness board for strategy work.

This is the operator-facing strategy map. It joins strategy inventory, current
stake readiness, money actions, pre-peak drilldown, and printed v2 noise
filtering into one read-only queue:

- which strategy is closest to manual micro review;
- which cities are the practical candidates;
- what blocks the strategy from money;
- what to do next.

It never enables live trading, changes limits, or sends orders.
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
STRATEGY_INVENTORY_JSON = ANALYSIS_DIR / "strategy_inventory_quality_board.json"
CURRENT_STAKE_JSON = ANALYSIS_DIR / "current_stake_readiness_board.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
PRE_PEAK_DRILLDOWN_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.json"
PRINTED_V2_NOISE_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.json"
STRATEGY_EXECUTION_JSON = ANALYSIS_DIR / "strategy_quality_execution_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_money_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_money_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_money_readiness_board.csv"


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


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def strategy_name(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or row.get("thermal_core_label") or row.get("family") or "").strip()


def add_top_candidate(target: list[dict[str, Any]], row: Mapping[str, Any], *, status_field: str, score_field: str) -> None:
    icao = str(row.get("icao") or "").upper()
    if not icao:
        return
    target.append(
        {
            "icao": icao,
            "city": row.get("city"),
            "side": row.get("side"),
            "bucket": row.get("bucket") or row.get("sample_bucket_c"),
            "status": row.get(status_field),
            "score": row.get(score_field),
            "entry": row.get("entry_reference") or row.get("best_entry"),
            "blockers": listify(row.get("blockers")) or listify(row.get("noise_filter_blockers")),
        }
    )


def classify(row: Mapping[str, Any]) -> tuple[str, str, list[str]]:
    stake_ready = safe_int(row.get("stake_ready_review"))
    near_stake = safe_int(row.get("near_stake_watch"))
    review_only = safe_int(row.get("review_only"))
    manual_micro = safe_int(row.get("manual_micro_ready"))
    manual_package = safe_int(row.get("manual_package_review"))
    wait_forward = safe_int(row.get("wait_forward_signal"))
    paper_rehearsal = safe_int(row.get("paper_live_rehearsal"))
    helicopters = safe_int(row.get("helicopters"))
    forward_clean = safe_int(row.get("proven_pre_helicopter"))
    tighten = safe_int(row.get("tighten_segments"))
    blockers = listify(row.get("blockers"))

    if stake_ready > 0:
        return "stake_ready_review", "current forward-clean package exists; manual operator review only", blockers
    if near_stake > 0:
        return "near_stake_watch", "current pre-signal exists, but forward/ladder confirmation still blocks stake", blockers
    if manual_micro > 0 or manual_package > 0 or review_only > 0:
        if blockers:
            return "manual_review_with_blockers", "manual/review evidence exists, but blockers must clear first", blockers
        return "manual_review_candidate", "historical/manual package exists; wait for clean current forward signal", blockers
    if forward_clean > 0 or wait_forward > 0:
        return "wait_forward_signal", "evidence exists; next practical need is current clean forward signal", blockers
    if paper_rehearsal > 0 or helicopters >= 3:
        return "paper_rehearsal", "strategy has useful historical evidence; keep rehearsal and closeout tracking", blockers
    if tighten > 0:
        return "tighten_filters", "too many noisy/dead segments; tighten city/hour/bucket/weather filters", blockers
    return "research_or_learning", "not enough practical money-path evidence yet", blockers


def strategy_score(row: Mapping[str, Any]) -> int:
    score = 0
    score += safe_int(row.get("stake_ready_review")) * 120
    score += safe_int(row.get("near_stake_watch")) * 80
    score += safe_int(row.get("manual_micro_ready")) * 45
    score += safe_int(row.get("manual_package_review")) * 35
    score += safe_int(row.get("review_only")) * 25
    score += safe_int(row.get("proven_pre_helicopter")) * 30
    score += safe_int(row.get("helicopters")) * 7
    score += safe_int(row.get("paper_live_rehearsal")) * 10
    score -= safe_int(row.get("died")) * 4
    score -= safe_int(row.get("tighten_segments")) * 12
    return max(score, 0)


def build_payload(
    *,
    strategy_inventory_json: Path = STRATEGY_INVENTORY_JSON,
    current_stake_json: Path = CURRENT_STAKE_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    pre_peak_drilldown_json: Path = PRE_PEAK_DRILLDOWN_JSON,
    printed_v2_noise_json: Path = PRINTED_V2_NOISE_JSON,
    strategy_execution_json: Path = STRATEGY_EXECUTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    inventory_rows = rows(read_json(strategy_inventory_json))
    stake_rows = rows(read_json(current_stake_json))
    action_rows = rows(read_json(money_action_json))
    pre_peak_rows = rows(read_json(pre_peak_drilldown_json))
    printed_rows = rows(read_json(printed_v2_noise_json))
    execution_rows = rows(read_json(strategy_execution_json))

    grouped: dict[str, dict[str, Any]] = defaultdict(lambda: {"counters": Counter(), "blockers": Counter(), "candidates": []})
    strategy_names = {strategy_name(row) for row in inventory_rows if strategy_name(row)}
    strategy_names.update(strategy_name(row) for row in stake_rows if strategy_name(row))
    strategy_names.update(strategy_name(row) for row in action_rows if strategy_name(row))
    strategy_names.update(strategy_name(row) for row in pre_peak_rows if strategy_name(row))
    strategy_names.update(strategy_name(row) for row in printed_rows if strategy_name(row))
    strategy_names.update(strategy_name(row) for row in execution_rows if strategy_name(row))

    for row in inventory_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        item = grouped[strategy]
        for field in [
            "helicopters",
            "died",
            "pending_or_developing",
            "proven_pre_helicopter",
            "manual_micro_ready",
            "auto_micro_ready",
            "paper_live_rehearsal",
            "money_blocked",
            "manual_package_review",
            "wait_forward_signal",
        ]:
            item["counters"][field] += safe_int(row.get(field))
        item["registry_status"] = row.get("registry_status")
        item["promotion_verdict"] = row.get("promotion_verdict")
        item["inventory_status"] = row.get("strategy_quality_status")
        for blocker in listify(row.get("blockers")):
            item["blockers"][blocker] += 1

    for row in stake_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        status = str(row.get("readiness_status") or "")
        grouped[strategy]["counters"][status] += 1
        if status == "stake_ready_review":
            grouped[strategy]["counters"]["stake_ready_review"] += 1
        elif status == "near_stake_watch":
            grouped[strategy]["counters"]["near_stake_watch"] += 1
        elif status.startswith("review_only") or status == "too_late_after_fact":
            grouped[strategy]["counters"]["review_only"] += 1
        for blocker in listify(row.get("blockers")):
            grouped[strategy]["blockers"][blocker] += 1
        add_top_candidate(grouped[strategy]["candidates"], row, status_field="readiness_status", score_field="readiness_score")

    for row in action_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        action = str(row.get("action") or "unknown")
        grouped[strategy]["counters"][action] += 1
        for blocker in listify(row.get("blockers")):
            grouped[strategy]["blockers"][blocker] += 1

    for row in pre_peak_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        status = str(row.get("drilldown_status") or "unknown")
        grouped[strategy]["counters"][f"pre_peak_{status}"] += 1
        if status == "stake_ready_review":
            grouped[strategy]["counters"]["stake_ready_review"] += 1
        elif status == "manual_review_only":
            grouped[strategy]["counters"]["review_only"] += 1
        elif status == "tighten_filters":
            grouped[strategy]["counters"]["tighten_segments"] += 1
        for blocker in listify(row.get("blockers")):
            grouped[strategy]["blockers"][blocker] += 1
        add_top_candidate(grouped[strategy]["candidates"], row, status_field="drilldown_status", score_field="drilldown_score")

    for row in printed_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        status = str(row.get("noise_filter_status") or "unknown")
        grouped[strategy]["counters"][f"printed_v2_{status}"] += 1
        if status == "candidate_filter_allowlist":
            grouped[strategy]["counters"]["allowlist_segments"] += 1
        elif status == "manual_review_with_noise":
            grouped[strategy]["counters"]["review_only"] += 1
        elif status == "tighten_or_deprioritize":
            grouped[strategy]["counters"]["tighten_segments"] += 1
        for blocker in listify(row.get("noise_filter_blockers")):
            grouped[strategy]["blockers"][blocker] += 1
        add_top_candidate(grouped[strategy]["candidates"], row, status_field="noise_filter_status", score_field="noise_filter_score")

    for row in execution_rows:
        strategy = strategy_name(row)
        if not strategy:
            continue
        action = str(row.get("action") or "unknown")
        grouped[strategy]["counters"][f"execution_{action}"] += 1
        if action in {"repair_live_quote_capture", "quarantine_legacy_or_backfill"}:
            grouped[strategy]["blockers"][action] += 1

    out_rows: list[dict[str, Any]] = []
    for strategy in sorted(strategy_names):
        item = grouped[strategy]
        counters: Counter[str] = item["counters"]
        blockers = dict(item["blockers"].most_common(8))
        candidate_rows = sorted(
            item["candidates"],
            key=lambda row: (-safe_int(row.get("score")), str(row.get("icao") or "")),
        )[:6]
        row = {
            "strategy": strategy,
            "registry_status": item.get("registry_status"),
            "promotion_verdict": item.get("promotion_verdict"),
            "inventory_status": item.get("inventory_status"),
            "helicopters": counters.get("helicopters", 0),
            "died": counters.get("died", 0),
            "pending_or_developing": counters.get("pending_or_developing", 0),
            "proven_pre_helicopter": counters.get("proven_pre_helicopter", 0),
            "manual_micro_ready": counters.get("manual_micro_ready", 0),
            "auto_micro_ready": counters.get("auto_micro_ready", 0),
            "paper_live_rehearsal": counters.get("paper_live_rehearsal", 0),
            "manual_package_review": counters.get("manual_package_review", 0),
            "wait_forward_signal": counters.get("wait_forward_signal", 0),
            "stake_ready_review": counters.get("stake_ready_review", 0),
            "near_stake_watch": counters.get("near_stake_watch", 0),
            "review_only": counters.get("review_only", 0),
            "allowlist_segments": counters.get("allowlist_segments", 0),
            "tighten_segments": counters.get("tighten_segments", 0),
            "top_candidates": candidate_rows,
            "blockers": list(blockers),
            "top_blockers": blockers,
            "money_allowed_by_this_report": False,
        }
        status, reason, status_blockers = classify(row)
        row["strategy_money_status"] = status
        row["strategy_money_reason"] = reason
        row["strategy_money_blockers"] = status_blockers
        row["strategy_money_score"] = strategy_score(row)
        if status == "stake_ready_review":
            row["next_action"] = "operator review package only; no auto-live"
        elif status == "near_stake_watch":
            row["next_action"] = "watch current pre-signal until forward_clean or death"
        elif status in {"manual_review_candidate", "manual_review_with_blockers", "wait_forward_signal"}:
            row["next_action"] = "wait for current forward_clean, then build manual micro package"
        elif status == "tighten_filters":
            row["next_action"] = "tighten city/hour/bucket/weather filters before money review"
        elif status == "paper_rehearsal":
            row["next_action"] = "keep paper rehearsal and closeout tracking"
        else:
            row["next_action"] = "keep in research/support until evidence appears"
        out_rows.append(row)

    order = {
        "stake_ready_review": 0,
        "near_stake_watch": 1,
        "manual_review_candidate": 2,
        "manual_review_with_blockers": 3,
        "wait_forward_signal": 4,
        "paper_rehearsal": 5,
        "tighten_filters": 6,
        "research_or_learning": 7,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("strategy_money_status")), 99), -safe_int(row.get("strategy_money_score")), str(row.get("strategy"))))
    by_status = Counter(str(row.get("strategy_money_status")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_money_readiness_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "strategies": len(out_rows),
            "by_strategy_money_status": dict(by_status),
            "stake_ready_strategies": [row["strategy"] for row in out_rows if row.get("strategy_money_status") == "stake_ready_review"],
            "near_stake_strategies": [row["strategy"] for row in out_rows if row.get("strategy_money_status") == "near_stake_watch"],
            "manual_review_strategies": [
                row["strategy"]
                for row in out_rows
                if row.get("strategy_money_status") in {"manual_review_candidate", "manual_review_with_blockers"}
            ],
            "tighten_strategies": [row["strategy"] for row in out_rows if row.get("strategy_money_status") == "tighten_filters"],
            "top_practical_path": [
                {
                    "strategy": row.get("strategy"),
                    "status": row.get("strategy_money_status"),
                    "score": row.get("strategy_money_score"),
                    "next_action": row.get("next_action"),
                    "top_candidates": row.get("top_candidates")[:3],
                    "blockers": row.get("strategy_money_blockers"),
                }
                for row in out_rows[:8]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "strategy_inventory_json": str(strategy_inventory_json),
            "current_stake_json": str(current_stake_json),
            "money_action_json": str(money_action_json),
            "pre_peak_drilldown_json": str(pre_peak_drilldown_json),
            "printed_v2_noise_json": str(printed_v2_noise_json),
            "strategy_execution_json": str(strategy_execution_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Money Readiness Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only practical strategy map**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Strategies: **{summary.get('strategies')}**",
        f"- Statuses: `{summary.get('by_strategy_money_status')}`",
        f"- Stake-ready strategies: `{summary.get('stake_ready_strategies')}`",
        f"- Near-stake strategies: `{summary.get('near_stake_strategies')}`",
        f"- Manual-review strategies: `{summary.get('manual_review_strategies')}`",
        f"- Tighten strategies: `{summary.get('tighten_strategies')}`",
        "",
        "| Status | Score | Strategy | Heli | Forward | Manual | Review | Allow | Tighten | Next action |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | {score} | `{strategy}` | {heli} | {forward} | {manual} | {review} | {allow} | {tighten} | {next_action} |".format(
                status=row.get("strategy_money_status"),
                score=row.get("strategy_money_score"),
                strategy=row.get("strategy"),
                heli=row.get("helicopters"),
                forward=row.get("proven_pre_helicopter"),
                manual=row.get("manual_micro_ready"),
                review=row.get("review_only"),
                allow=row.get("allowlist_segments"),
                tighten=row.get("tighten_segments"),
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "strategy_money_status",
    "strategy_money_score",
    "strategy",
    "registry_status",
    "inventory_status",
    "helicopters",
    "died",
    "proven_pre_helicopter",
    "manual_micro_ready",
    "paper_live_rehearsal",
    "manual_package_review",
    "wait_forward_signal",
    "stake_ready_review",
    "near_stake_watch",
    "review_only",
    "allowlist_segments",
    "tighten_segments",
    "next_action",
    "strategy_money_reason",
    "strategy_money_blockers",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["strategy_money_blockers"] = ";".join(str(item) for item in row.get("strategy_money_blockers") or [])
                writer.writerow(flat)


def run_strategy_money_readiness_board(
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
    payload = run_strategy_money_readiness_board()
    summary = payload["summary"]
    print(
        "strategy_money_readiness_board "
        f"strategies={summary['strategies']} "
        f"statuses={summary['by_strategy_money_status']} "
        f"stake_ready={summary['stake_ready_strategies']} "
        f"near={summary['near_stake_strategies']}"
    )


if __name__ == "__main__":
    main()
