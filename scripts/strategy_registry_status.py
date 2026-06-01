#!/usr/bin/env python3
"""Registry of all thermal-core strategy lanes and their current status.

Read-only. The purpose is to make dormant, merged, research, and blocked
strategies visible so the dispatcher does not look smaller than the product.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ROUTER_JSON = ANALYSIS_DIR / "thermal_core_strategy_router.json"
PROMOTION_JSON = ANALYSIS_DIR / "thermal_core_strategy_promotion_audit.json"
PATTERN_JSON = ANALYSIS_DIR / "thermal_core_pattern_inventory_audit.json"
BUCKET_FLIP_SIM_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_simulator.json"
BUCKET_FLIP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
HELICOPTER_PROMOTION_GATE_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.json"
PRE_PEAK_JSON = ANALYSIS_DIR / "thermal_core_pre_peak_stall_promotion_audit.json"
YES_LP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_yes_lp_exit_monitor.json"
PRINTED_EARLY_EXIT_JSON = ANALYSIS_DIR / "thermal_core_printed_bucket_early_exit_monitor.json"
UPPER_NO_GAP_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_evidence_gap.json"
CITY_UPGRADE_JSON = ANALYSIS_DIR / "city_upgrade_path.json"
OUTPUT_JSON = ANALYSIS_DIR / "strategy_registry_status.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_registry_status.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_registry_status.csv"


REGISTRY = [
    {
        "strategy": "post_peak_upper_NO",
        "family": "upper_no",
        "side": "NO",
        "intent": "after peak/stall, buy upper bucket NO when day has likely exhausted",
        "canonical_status": "shadow",
    },
    {
        "strategy": "pre_peak_stall_upper_NO",
        "family": "upper_no",
        "side": "NO",
        "intent": "earlier NO when warming stalls before full post-peak confirmation",
        "canonical_status": "paper",
    },
    {
        "strategy": "confirmed_bucket_lag",
        "family": "yes_lag",
        "side": "YES",
        "intent": "actual bucket is already confirmed while market lags",
        "canonical_status": "merged",
        "merged_into": "printed_bucket_market_lag / yes_ladder_hot repricing lane",
    },
    {
        "strategy": "printed_bucket_market_lag",
        "family": "yes_lag",
        "side": "YES",
        "intent": "printed/current bucket market lag repricing",
        "canonical_status": "shadow",
    },
    {
        "strategy": "printed_bucket_market_lag_v2",
        "family": "yes_lag",
        "side": "YES",
        "intent": "pre-helicopter printed bucket lag v2 using quote path and local bucket ladder evidence",
        "canonical_status": "paper",
    },
    {
        "strategy": "printed_bucket_market_lag_early",
        "family": "yes_lag",
        "side": "YES",
        "intent": "early printed bucket lag entry with explicit exit monitor",
        "canonical_status": "paper",
        "merged_into": "printed_bucket_market_lag",
    },
    {
        "strategy": "yes_ladder_hot",
        "family": "yes_ladder",
        "side": "YES",
        "intent": "ladder-style YES repricing during hot/warming setups",
        "canonical_status": "shadow",
    },
    {
        "strategy": "fast_warm_breakout",
        "family": "fast_warm",
        "side": "YES",
        "intent": "rapid warming touch/scalp, not hold-to-settlement",
        "canonical_status": "research",
    },
    {
        "strategy": "fast_warm_breakout_touch",
        "family": "fast_warm",
        "side": "YES",
        "intent": "touch-exit variant of fast_warm_breakout",
        "canonical_status": "research",
        "merged_into": "fast_warm_breakout",
    },
    {
        "strategy": "bucket_flip_printed_YES",
        "family": "bucket_flip",
        "side": "YES",
        "intent": "bucket flip printed YES entry after market reprices violently",
        "canonical_status": "research",
    },
    {
        "strategy": "neighbor_bucket_flip",
        "family": "bucket_flip",
        "side": "YES",
        "intent": "local bucket ladder repricing where a neighboring false leader gives way to the thermal-core target bucket",
        "canonical_status": "research",
    },
    {
        "strategy": "bucket_flip_upper_NO",
        "family": "bucket_flip",
        "side": "NO",
        "intent": "bucket flip upper NO entry after wrong upper bucket spike",
        "canonical_status": "research",
    },
    {
        "strategy": "touch_exit_repricing",
        "family": "exit",
        "side": "YES/NO",
        "intent": "exit/repricing support layer, not a standalone live entry",
        "canonical_status": "support",
    },
]

STATUS_ORDER = {
    "live_ready": 0,
    "paper_live_rehearsal": 1,
    "active_dispatcher": 2,
    "shadow": 3,
    "paper": 4,
    "research": 5,
    "merged": 6,
    "support": 7,
    "blocked": 8,
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping):
        return payload["summary"]
    return {}


def gap_summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("gap_summary"), Mapping):
        return payload["gap_summary"]
    return {}


def router_counts(router_payload: Mapping[str, Any]) -> tuple[Counter[str], Counter[str]]:
    selected = Counter()
    active = Counter()
    for row in rows(router_payload):
        strategy = str(row.get("selected_strategy") or "")
        if not strategy:
            continue
        selected[strategy] += 1
        if str(row.get("permission") or "") in {"shadow", "manual_review", "live_candidate"}:
            active[strategy] += 1
    return selected, active


def promotion_rows(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("class") or row.get("strategy") or ""): row for row in rows(payload)}


def pattern_rows(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("pattern") or row.get("class") or ""): row for row in rows(payload)}


def rehearsal_counts(payload: Mapping[str, Any]) -> Counter[str]:
    counts: Counter[str] = Counter()
    gate_summary = summary(payload)
    ready_by_strategy = gate_summary.get("ready_by_strategy")
    if isinstance(ready_by_strategy, Mapping):
        for strategy, count in ready_by_strategy.items():
            try:
                counts[str(strategy)] += int(count)
            except (TypeError, ValueError):
                continue
    for row in rows(payload):
        if str(row.get("verdict") or "") == "paper_live_rehearsal":
            strategy = str(row.get("strategy") or "")
            if strategy and not ready_by_strategy:
                counts[strategy] += 1
    return counts


def live_ready(strategy: str, upper_no_gap: Mapping[str, Any], promotion: Mapping[str, Any]) -> bool:
    if strategy == "post_peak_upper_NO":
        return int(upper_no_gap.get("needed_clean_closes") or 0) == 0 and not upper_no_gap.get("non_evidence_blockers")
    return str(promotion.get("promotion_verdict") or "") == "eligible_for_operator_live_review"


def status_for(
    item: Mapping[str, Any],
    *,
    selected_count: int,
    active_count: int,
    promotion: Mapping[str, Any],
    pattern: Mapping[str, Any],
    upper_no_gap: Mapping[str, Any],
    rehearsal_count: int,
) -> str:
    strategy = str(item["strategy"])
    if live_ready(strategy, upper_no_gap, promotion):
        return "live_ready"
    if rehearsal_count > 0:
        return "paper_live_rehearsal"
    if active_count > 0:
        return "active_dispatcher"
    verdict = str(promotion.get("promotion_verdict") or "")
    if verdict == "collect_quote_coverage":
        return "blocked"
    if selected_count > 0:
        return "shadow"
    if pattern:
        status = str(pattern.get("status") or "")
        if status in {"active_collect_exits", "promising_collect_more"}:
            return "paper"
        if status in {"needs_quote_coverage"}:
            return "blocked"
    return str(item.get("canonical_status") or "research")


def reason_for(
    item: Mapping[str, Any],
    *,
    status: str,
    selected_count: int,
    active_count: int,
    promotion: Mapping[str, Any],
    pattern: Mapping[str, Any],
    upper_no_gap: Mapping[str, Any],
    bucket_flip_exit: Mapping[str, Any],
    rehearsal_count: int,
) -> str:
    strategy = str(item["strategy"])
    if status == "live_ready":
        return "evidence and gates allow manual live review; still no auto-live"
    if status == "paper_live_rehearsal":
        return f"{rehearsal_count} pair(s) passed helicopter/entry paper-live rehearsal gate; still no real-money permission"
    if active_count:
        return f"selected by dispatcher with actionable shadow/manual/live permission in {active_count} cities"
    if selected_count:
        return f"visible in dispatcher in {selected_count} cities but blocked by corridor/proof"
    if strategy == "post_peak_upper_NO":
        return f"needs {upper_no_gap.get('needed_clean_closes')} more clean strict cap closeouts"
    if promotion:
        return str(promotion.get("promotion_reason") or promotion.get("promotion_verdict") or "promotion evidence pending")
    if strategy.startswith("bucket_flip"):
        by_strategy = summary(bucket_flip_exit).get("performance_by_strategy") or {}
        perf = by_strategy.get(strategy) if isinstance(by_strategy, Mapping) else None
        if isinstance(perf, Mapping):
            return f"research performance: wins={perf.get('wins')} losses={perf.get('losses_or_flat')} pnl={perf.get('paper_pnl_usd')}"
        return "bucket flip research simulator/exit monitor active, not validated for live"
    if pattern:
        return str(pattern.get("status") or "pattern tracked")
    return str(item.get("intent") or "tracked strategy")


def next_action_for(status: str, item: Mapping[str, Any], reason: str) -> str:
    strategy = str(item["strategy"])
    if status == "live_ready":
        return "prepare manual $1 review package; do not enable auto-live"
    if status == "paper_live_rehearsal":
        return "run paper-live rehearsal and collect forward closeout before any real-money promotion"
    if status == "active_dispatcher":
        return "collect shadow closeout and keep strict gates"
    if status == "shadow":
        return "keep in dispatcher shadow until proof and live corridor pass"
    if status == "paper":
        return "continue paper entries and closeout monitor"
    if status == "blocked":
        return "repair quote/source/exit proof before promotion"
    if status == "merged":
        return f"track through merged lane: {item.get('merged_into')}"
    if status == "support":
        return "use as exit/repricing support, not standalone live entry"
    if strategy.startswith("bucket_flip"):
        return "keep research; improve filters before any shadow promotion"
    return "keep research and add evidence if it becomes useful"


def build_payload(
    *,
    router_json: Path = ROUTER_JSON,
    promotion_json: Path = PROMOTION_JSON,
    pattern_json: Path = PATTERN_JSON,
    bucket_flip_sim_json: Path = BUCKET_FLIP_SIM_JSON,
    bucket_flip_exit_json: Path = BUCKET_FLIP_EXIT_JSON,
    helicopter_promotion_gate_json: Path = HELICOPTER_PROMOTION_GATE_JSON,
    pre_peak_json: Path = PRE_PEAK_JSON,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    printed_early_exit_json: Path = PRINTED_EARLY_EXIT_JSON,
    upper_no_gap_json: Path = UPPER_NO_GAP_JSON,
    city_upgrade_json: Path = CITY_UPGRADE_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    router_payload = read_json(router_json, {})
    promotion_payload = read_json(promotion_json, {})
    pattern_payload = read_json(pattern_json, {})
    bucket_flip_sim_payload = read_json(bucket_flip_sim_json, {})
    bucket_flip_exit_payload = read_json(bucket_flip_exit_json, {})
    helicopter_gate_payload = read_json(helicopter_promotion_gate_json, {})
    pre_peak_payload = read_json(pre_peak_json, {})
    yes_lp_exit_payload = read_json(yes_lp_exit_json, {})
    printed_early_payload = read_json(printed_early_exit_json, {})
    upper_no_gap_payload = read_json(upper_no_gap_json, {})
    city_upgrade_payload = read_json(city_upgrade_json, {})

    selected, active = router_counts(router_payload if isinstance(router_payload, Mapping) else {})
    promotions = promotion_rows(promotion_payload if isinstance(promotion_payload, Mapping) else {})
    patterns = pattern_rows(pattern_payload if isinstance(pattern_payload, Mapping) else {})
    rehearsal_by_strategy = rehearsal_counts(helicopter_gate_payload if isinstance(helicopter_gate_payload, Mapping) else {})
    gap = gap_summary(upper_no_gap_payload if isinstance(upper_no_gap_payload, Mapping) else {})

    output_rows: list[Dict[str, Any]] = []
    for item in REGISTRY:
        strategy = str(item["strategy"])
        promotion = promotions.get(strategy) or promotions.get(item.get("merged_into", "")) or {}
        if strategy == "pre_peak_stall_upper_NO":
            promotion = {"promotion_verdict": summary(pre_peak_payload).get("promotion_verdict"), "promotion_reason": summary(pre_peak_payload).get("promotion_reason")}
        pattern = patterns.get(strategy, {})
        status = status_for(
            item,
            selected_count=selected.get(strategy, 0),
            active_count=active.get(strategy, 0),
            promotion=promotion,
            pattern=pattern,
            upper_no_gap=gap,
            rehearsal_count=rehearsal_by_strategy.get(strategy, 0),
        )
        reason = reason_for(
            item,
            status=status,
            selected_count=selected.get(strategy, 0),
            active_count=active.get(strategy, 0),
            promotion=promotion,
            pattern=pattern,
            upper_no_gap=gap,
            bucket_flip_exit=bucket_flip_exit_payload if isinstance(bucket_flip_exit_payload, Mapping) else {},
            rehearsal_count=rehearsal_by_strategy.get(strategy, 0),
        )
        output_rows.append(
            {
                "strategy": strategy,
                "family": item.get("family"),
                "side": item.get("side"),
                "status": status,
                "dispatcher_selected_cities": selected.get(strategy, 0),
                "dispatcher_active_cities": active.get(strategy, 0),
                "paper_live_rehearsal_pairs": rehearsal_by_strategy.get(strategy, 0),
                "promotion_verdict": promotion.get("promotion_verdict"),
                "pattern_status": pattern.get("status"),
                "merged_into": item.get("merged_into"),
                "intent": item.get("intent"),
                "reason": reason,
                "next_action": next_action_for(status, item, reason),
            }
        )
    output_rows.sort(key=lambda row: (STATUS_ORDER.get(str(row["status"]), 99), str(row["family"]), str(row["strategy"])))
    status_counts = Counter(str(row["status"]) for row in output_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_registry_status",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "thermal_core_strategy_router": str(router_json),
            "thermal_core_strategy_promotion_audit": str(promotion_json),
            "thermal_core_pattern_inventory_audit": str(pattern_json),
            "thermal_core_bucket_flip_strategy_simulator": str(bucket_flip_sim_json),
            "thermal_core_bucket_flip_exit_monitor": str(bucket_flip_exit_json),
            "weather_core_helicopter_promotion_gate": str(helicopter_promotion_gate_json),
            "thermal_core_pre_peak_stall_promotion_audit": str(pre_peak_json),
            "thermal_core_yes_lp_exit_monitor": str(yes_lp_exit_json),
            "thermal_core_printed_bucket_early_exit_monitor": str(printed_early_exit_json),
            "thermal_core_upper_no_micro_live_evidence_gap": str(upper_no_gap_json),
            "city_upgrade_path": str(city_upgrade_json),
        },
        "context": {
            "router_summary": summary(router_payload),
            "promotion_summary": summary(promotion_payload),
            "bucket_flip_summary": summary(bucket_flip_sim_payload),
            "yes_lp_exit_summary": summary(yes_lp_exit_payload),
            "printed_early_exit_summary": summary(printed_early_payload),
            "upper_no_gap_summary": gap,
            "city_upgrade_summary": summary(city_upgrade_payload),
        },
        "summary": {
            "strategies": len(output_rows),
            "by_status": dict(status_counts),
            "dispatcher_selected_total": sum(selected.values()),
            "dispatcher_active_total": sum(active.values()),
            "live_ready": status_counts.get("live_ready", 0),
            "paper_live_rehearsal": status_counts.get("paper_live_rehearsal", 0),
            "paper_live_rehearsal_pairs": sum(rehearsal_by_strategy.values()),
            "active_dispatcher": status_counts.get("active_dispatcher", 0),
        },
        "rows": output_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_value = summary(payload)
    lines = [
        "# Strategy Registry Status",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only strategy registry. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Strategies: **{summary_value.get('strategies')}**",
        f"- By status: `{summary_value.get('by_status')}`",
        f"- Dispatcher selected total: **{summary_value.get('dispatcher_selected_total')}**",
        f"- Dispatcher active total: **{summary_value.get('dispatcher_active_total')}**",
        "",
        "| Status | Strategy | Family | Side | Selected | Active | Rehearsal Pairs | Merged Into | Reason | Next Action |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('status')} | `{row.get('strategy')}` | {row.get('family')} | {row.get('side')} | "
            f"{row.get('dispatcher_selected_cities')} | {row.get('dispatcher_active_cities')} | "
            f"{row.get('paper_live_rehearsal_pairs')} | "
            f"{row.get('merged_into') or ''} | {row.get('reason')} | {row.get('next_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


FIELDNAMES = [
    "strategy",
    "family",
    "side",
    "status",
    "dispatcher_selected_cities",
    "dispatcher_active_cities",
    "paper_live_rehearsal_pairs",
    "promotion_verdict",
    "pattern_status",
    "merged_into",
    "intent",
    "reason",
    "next_action",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, output_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for row in output_rows:
            writer.writerow(dict(row))


def run_strategy_registry_status(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_strategy_registry_status()
    summary_value = payload.get("summary") or {}
    print(
        "strategy_registry_status "
        f"strategies={summary_value.get('strategies')} "
        f"statuses={summary_value.get('by_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
