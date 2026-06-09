#!/usr/bin/env python3
"""Focused execution lanes for the two primary strategy families.

This board keeps the two main strategies separate:

- printed_bucket_market_lag_v2: cheap YES before repricing.
- pre_peak_stall_upper_NO: overpriced upper NO when heating stalls.

It joins current decisions, helicopter evidence, promotion matrix, and current
pre-helicopter signals into a practical per-strategy lane. Read-only only:
no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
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
DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
PLAYBOOK_JSON = ANALYSIS_DIR / "strategy_playbook_board.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PROMOTION_MATRIX_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"

OUTPUT_JSON = ANALYSIS_DIR / "strategy_focus_execution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_focus_execution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_focus_execution_board.csv"

PRINTED_OUTPUT_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_execution_lane.json"
PRINTED_OUTPUT_MD = ANALYSIS_DIR / "printed_bucket_market_lag_v2_execution_lane.md"
PRE_PEAK_OUTPUT_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_NO_execution_lane.json"
PRE_PEAK_OUTPUT_MD = ANALYSIS_DIR / "pre_peak_stall_upper_NO_execution_lane.md"

PRINTED = "printed_bucket_market_lag_v2"
PRE_PEAK = "pre_peak_stall_upper_NO"
STRATEGIES = (PRINTED, PRE_PEAK)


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


def strategy_of(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or row.get("label") or row.get("thermal_core_label") or "")


def playbook_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {strategy_of(row): row for row in rows(payload) if strategy_of(row)}


def filter_strategy(payload: Mapping[str, Any], strategy: str) -> list[Mapping[str, Any]]:
    return [row for row in rows(payload) if strategy_of(row) == strategy]


def compact_decision(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "decision": row.get("decision"),
        "base_decision": row.get("base_decision"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "side": row.get("side"),
        "bucket": row.get("bucket"),
        "price": row.get("price"),
        "score": row.get("decision_score"),
        "reason": row.get("decision_reason"),
        "operational_policy_reason": row.get("operational_policy_reason"),
        "next_action": row.get("next_action"),
        "blockers": listify(row.get("blockers"))[:8],
    }


def compact_promotion(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "bucket": row.get("promotion_bucket"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "side": row.get("side"),
        "source_grade": row.get("source_grade"),
        "helicopters": row.get("helicopters"),
        "died": row.get("died"),
        "pending_or_developing": row.get("pending_or_developing"),
        "helicopter_rate": row.get("helicopter_rate"),
        "best_entry_price": row.get("best_entry_price"),
        "reason": row.get("promotion_reason"),
    }


def compact_pre(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "verdict": row.get("verdict"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "side": row.get("side"),
        "bucket": row.get("bucket_c") or row.get("bucket"),
        "price": row.get("current_price"),
        "priority": row.get("priority"),
        "score": row.get("score"),
        "recent_move": row.get("recent_move"),
        "blockers": listify(row.get("blockers"))[:8],
        "next_action": row.get("next_action"),
    }


def evidence_counts(queue_rows: Sequence[Mapping[str, Any]], strategy: str) -> dict[str, Any]:
    relevant = [row for row in queue_rows if strategy_of(row) == strategy]
    by_outcome = Counter(str(row.get("outcome") or "unknown") for row in relevant)
    by_icao = Counter(str(row.get("icao") or "") for row in relevant)
    return {
        "rows": len(relevant),
        "helicopters": by_outcome.get("helicopter", 0),
        "died": by_outcome.get("died", 0),
        "pending_or_developing": by_outcome.get("pending_quote_path", 0) + by_outcome.get("developing_or_partial", 0),
        "by_outcome": dict(by_outcome),
        "top_icaos": dict(by_icao.most_common(8)),
    }


def blocker_counts(decisions: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for row in decisions:
        for blocker in listify(row.get("blockers")):
            counter[blocker] += 1
    return dict(counter.most_common(10))


def lane_status(by_decision: Counter[str]) -> str:
    if by_decision.get("review_only_city_quarantine", 0):
        return "city_quarantine_review_lane"
    if by_decision.get("shadow_only_strategy_policy", 0):
        return "shadow_only_review_lane"
    if by_decision.get("manual_micro_candidate", 0):
        return "manual_micro_review_lane"
    if by_decision.get("paper_rehearsal", 0):
        return "paper_rehearsal_lane"
    if by_decision.get("watch_only", 0):
        return "watch_only_lane"
    return "blocked_learning_lane"


def next_repairs(strategy: str, by_decision: Counter[str], blockers: Mapping[str, int]) -> list[str]:
    repairs: list[str] = []
    if by_decision.get("review_only_city_quarantine", 0):
        repairs.append("keep quarantined cities review-only until city-level evidence and quality recover")
    if by_decision.get("shadow_only_strategy_policy", 0):
        repairs.append("keep this strategy shadow-only; do not treat current rows as manual candidates")
    if by_decision.get("blocked_by_late_price", 0):
        repairs.append("catch earlier: reject after-fact rows and require current cheap quote before package work")
    if by_decision.get("blocked_by_source", 0):
        repairs.append("repair source/city layer or keep those rows simulation-only")
    if by_decision.get("blocked_by_filter", 0):
        repairs.append("tighten ladder/lift confirmation for dead/no-lift shapes")
    if strategy == PRINTED:
        repairs.append("require exact bucket YES, local ladder, cheap price, and forward quote lift before manual micro")
    else:
        repairs.append("require stalling/peak-locked heating path plus current forward-clean upper-NO signal")
    if blockers.get("missing_current_pre_helicopter_signal") or blockers.get("missing_current_forward_clean"):
        repairs.append("collect current pre/forward evidence; historical wins are not enough")
    return repairs[:6]


def build_lane(
    strategy: str,
    *,
    playbook: Mapping[str, Any] | None,
    decisions: Sequence[Mapping[str, Any]],
    promotions: Sequence[Mapping[str, Any]],
    queue_rows: Sequence[Mapping[str, Any]],
    pre_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    by_decision = Counter(str(row.get("decision") or "unknown") for row in decisions)
    blocks = blocker_counts(decisions)
    decision_order = {
        "manual_micro_candidate": 0,
        "paper_rehearsal": 1,
        "watch_only": 2,
        "blocked_by_late_price": 3,
        "blocked_by_source": 4,
        "blocked_by_filter": 5,
        "blocked_by_strategy_rule": 6,
    }
    sorted_decisions = sorted(
        decisions,
        key=lambda row: (decision_order.get(str(row.get("decision")), 9), -safe_int(row.get("decision_score")), str(row.get("icao"))),
    )
    sorted_promotions = sorted(
        promotions,
        key=lambda row: (
            {"paper_first_candidate": 0, "watch_priority": 1, "watch_learning": 2}.get(str(row.get("promotion_bucket")), 9),
            -safe_int(row.get("helicopters")),
            str(row.get("icao")),
        ),
    )
    sorted_pre = sorted(pre_rows, key=lambda row: (-safe_int(row.get("score")), str(row.get("icao"))))
    return {
        "strategy": strategy,
        "side": "YES" if strategy == PRINTED else "NO",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "lane_status": lane_status(by_decision),
        "what_we_buy": (playbook or {}).get("what_we_buy"),
        "entry_summary": (playbook or {}).get("thesis"),
        "policy_overrides": dict(
            Counter(str(row.get("operational_policy_reason")) for row in decisions if row.get("operational_policy_reason"))
        ),
        "decision_counts": dict(by_decision),
        "evidence": evidence_counts(queue_rows, strategy),
        "current_pre_signals": [compact_pre(row) for row in sorted_pre[:8]],
        "top_decisions": [compact_decision(row) for row in sorted_decisions[:12]],
        "paper_first_or_watch_priority": [compact_promotion(row) for row in sorted_promotions[:12]],
        "top_blockers": blocks,
        "next_repairs": next_repairs(strategy, by_decision, blocks),
    }


def build_payload(
    *,
    decision_json: Path = DECISION_JSON,
    playbook_json: Path = PLAYBOOK_JSON,
    queue_json: Path = QUEUE_JSON,
    promotion_matrix_json: Path = PROMOTION_MATRIX_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    decision_payload = read_json(decision_json)
    playbook_payload = read_json(playbook_json)
    queue_payload = read_json(queue_json)
    promotion_payload = read_json(promotion_matrix_json)
    pre_payload = read_json(pre_helicopter_json)
    playbooks = playbook_by_strategy(playbook_payload)
    queue_rows = rows(queue_payload)

    lanes = [
        build_lane(
            strategy,
            playbook=playbooks.get(strategy),
            decisions=filter_strategy(decision_payload, strategy),
            promotions=filter_strategy(promotion_payload, strategy),
            queue_rows=queue_rows,
            pre_rows=filter_strategy(pre_payload, strategy),
        )
        for strategy in STRATEGIES
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_focus_execution_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "lanes": len(lanes),
            "manual_micro_candidate_total": sum(safe_int(lane.get("decision_counts", {}).get("manual_micro_candidate")) for lane in lanes),
            "paper_rehearsal_total": sum(safe_int(lane.get("decision_counts", {}).get("paper_rehearsal")) for lane in lanes),
            "watch_only_total": sum(safe_int(lane.get("decision_counts", {}).get("watch_only")) for lane in lanes),
            "lane_status": {str(lane.get("strategy")): lane.get("lane_status") for lane in lanes},
            "next_repairs": {str(lane.get("strategy")): lane.get("next_repairs") for lane in lanes},
        },
        "rows": lanes,
        "source_paths": {
            "decision_json": str(decision_json),
            "playbook_json": str(playbook_json),
            "queue_json": str(queue_json),
            "promotion_matrix_json": str(promotion_matrix_json),
            "pre_helicopter_json": str(pre_helicopter_json),
        },
    }


def render_lane_markdown(lane: Mapping[str, Any]) -> str:
    lines = [
        f"# {lane.get('strategy')} Execution Lane",
        "",
        f"Side: **{lane.get('side')}**",
        f"Status: **{lane.get('lane_status')}**",
        "",
        f"What we buy: {lane.get('what_we_buy')}",
        "",
        f"Evidence: `{lane.get('evidence')}`",
        "",
        "## Top Decisions",
        "| Decision | ICAO | City | Side | Bucket | Price | Score | Next |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in lane.get("top_decisions") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {decision} | `{icao}` | {city} | {side} | {bucket} | {price} | {score} | {next_action} |".format(
                decision=row.get("decision"),
                icao=row.get("icao"),
                city=row.get("city") or "",
                side=row.get("side"),
                bucket=row.get("bucket"),
                price=row.get("price"),
                score=row.get("score"),
                next_action=row.get("next_action"),
            )
        )
    lines.extend(["", "## Next Repairs"])
    for item in lane.get("next_repairs") or []:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Strategy Focus Execution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only focused strategy lanes**. No orders, no live flags, no risk-limit changes.",
        "",
        f"Summary: `{payload.get('summary')}`",
        "",
    ]
    for lane in payload.get("rows") or []:
        if isinstance(lane, Mapping):
            lines.append(render_lane_markdown(lane))
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "strategy",
    "side",
    "lane_status",
    "what_we_buy",
    "policy_overrides",
    "decision_counts",
    "evidence",
    "top_blockers",
    "next_repairs",
    "money_allowed_by_this_report",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            for field in ("policy_overrides", "decision_counts", "evidence", "top_blockers", "next_repairs"):
                flat[field] = json.dumps(row.get(field), ensure_ascii=False, sort_keys=True)
            writer.writerow(flat)


def write_individual_lanes(payload: Mapping[str, Any]) -> None:
    by_strategy = {str(row.get("strategy")): row for row in payload.get("rows") or [] if isinstance(row, Mapping)}
    printed = by_strategy.get(PRINTED)
    pre_peak = by_strategy.get(PRE_PEAK)
    if printed:
        PRINTED_OUTPUT_JSON.write_text(json.dumps(printed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        PRINTED_OUTPUT_MD.write_text(render_lane_markdown(printed), encoding="utf-8")
    if pre_peak:
        PRE_PEAK_OUTPUT_JSON.write_text(json.dumps(pre_peak, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        PRE_PEAK_OUTPUT_MD.write_text(render_lane_markdown(pre_peak), encoding="utf-8")


def run_strategy_focus_execution_board(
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
    write_individual_lanes(payload)
    return payload


def main() -> None:
    payload = run_strategy_focus_execution_board()
    summary = payload["summary"]
    print(
        "strategy_focus_execution_board "
        f"lanes={summary['lanes']} "
        f"manual={summary['manual_micro_candidate_total']} "
        f"paper={summary['paper_rehearsal_total']} "
        f"watch={summary['watch_only_total']}"
    )


if __name__ == "__main__":
    main()
