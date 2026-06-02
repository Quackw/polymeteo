#!/usr/bin/env python3
"""Read-only practical playbooks for the main strategy families.

The strategy boards say what is ready or noisy. This playbook board says what
we actually buy, what blocks the trade, and what must be true before paper,
manual micro, or auto micro is even reviewed. It never places orders, changes
live flags, or touches risk limits.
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

MONEY_READINESS_JSON = ANALYSIS_DIR / "strategy_money_readiness_board.json"
TASK_JSON = ANALYSIS_DIR / "strategy_task_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
TIGHTENING_JSON = ANALYSIS_DIR / "strategy_filter_tightening_board.json"
PRE_PEAK_DRILLDOWN_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.json"
PRINTED_NOISE_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "strategy_playbook_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_playbook_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_playbook_board.csv"

PRINTED_OUTPUT_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_playbook.json"
PRINTED_OUTPUT_MD = ANALYSIS_DIR / "printed_bucket_market_lag_v2_playbook.md"
PRE_PEAK_OUTPUT_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_NO_playbook.json"
PRE_PEAK_OUTPUT_MD = ANALYSIS_DIR / "pre_peak_stall_upper_NO_playbook.md"

PRINTED_STRATEGY = "printed_bucket_market_lag_v2"
PRE_PEAK_STRATEGY = "pre_peak_stall_upper_NO"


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


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def strategy_of(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or row.get("label") or row.get("thermal_core_label") or "")


def side_of(row: Mapping[str, Any]) -> str:
    return str(row.get("side") or "").upper()


def is_strategy(row: Mapping[str, Any], strategy: str) -> bool:
    return strategy_of(row) == strategy


def best_rows(payload: Mapping[str, Any], strategy: str, limit: int = 6) -> list[Mapping[str, Any]]:
    relevant = [row for row in rows(payload) if is_strategy(row, strategy) and str(row.get("icao") or "").strip()]
    relevant.sort(
        key=lambda row: (
            -safe_int(row.get("strategy_money_score") or row.get("drilldown_score") or row.get("score")),
            str(row.get("icao") or ""),
        )
    )
    return relevant[:limit]


def collect_tasks(task_payload: Mapping[str, Any], strategy: str) -> list[dict[str, Any]]:
    out = []
    for row in rows(task_payload):
        if not is_strategy(row, strategy):
            continue
        out.append(
            {
                "priority": row.get("priority"),
                "task": row.get("task"),
                "reason": row.get("reason"),
                "next_action": row.get("next_action"),
                "examples": row.get("examples"),
            }
        )
    out.sort(key=lambda row: (str(row.get("priority") or "P9"), str(row.get("task") or "")))
    return out[:10]


def collect_tightening(tightening_payload: Mapping[str, Any], strategy: str) -> list[dict[str, Any]]:
    out = []
    for row in rows(tightening_payload):
        if not is_strategy(row, strategy):
            continue
        out.append(
            {
                "priority": row.get("priority"),
                "action": row.get("tightening_action"),
                "icao": row.get("icao"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "rule": row.get("recommended_rule"),
                "reason": row.get("reason"),
            }
        )
    out.sort(key=lambda row: (str(row.get("priority") or "P9"), str(row.get("icao") or "")))
    return out[:12]


def collect_forward(forward_payload: Mapping[str, Any], strategy: str) -> list[dict[str, Any]]:
    out = []
    for row in rows(forward_payload):
        if not is_strategy(row, strategy):
            continue
        out.append(
            {
                "status": row.get("monitor_status"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "price": row.get("current_price"),
                "score": row.get("score"),
                "outcome": row.get("journal_outcome"),
                "move": row.get("move_from_entry_to_max"),
                "next_action": row.get("next_action"),
            }
        )
    status_order = {
        "still_watching": 0,
        "partial_lift_watch": 1,
        "forward_clean_candidate": 2,
        "forward_clean_evidence_review": 3,
        "died_or_blocked": 4,
        "too_late_after_fact": 5,
    }
    out.sort(key=lambda row: (status_order.get(str(row.get("status")), 9), -safe_int(row.get("score")), str(row.get("icao"))))
    return out[:10]


def count_status(payload: Mapping[str, Any], strategy: str, field: str) -> dict[str, int]:
    counter = Counter(str(row.get(field) or "unknown") for row in rows(payload) if is_strategy(row, strategy))
    return dict(counter)


def printed_playbook(
    *,
    money: Mapping[str, Any],
    tasks: Mapping[str, Any],
    forward: Mapping[str, Any],
    tightening: Mapping[str, Any],
    noise: Mapping[str, Any],
) -> dict[str, Any]:
    money_rows = best_rows(money, PRINTED_STRATEGY)
    top_candidates = [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "status": row.get("strategy_money_status"),
            "score": row.get("strategy_money_score"),
            "side": row.get("side"),
            "bucket": row.get("bucket") or row.get("sample_bucket_c"),
            "entry_reference": row.get("entry_reference") or row.get("best_entry"),
            "blockers": row.get("strategy_money_blockers") or row.get("blockers"),
        }
        for row in money_rows
    ]
    return {
        "strategy": PRINTED_STRATEGY,
        "side": "YES",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "thesis": "Buy YES on a printed/confirmed bucket while the market still lags the weather proof and has not repriced yet.",
        "what_we_buy": "Exact bucket YES, not a broad upper-tail chase.",
        "entry_rules": [
            "A current pre-helicopter or forward-clean candidate exists before the price move.",
            "Entry price is still low and tradable: target <=0.25, review <=0.35, reject after-fact >=0.80.",
            "Weather/core confirms the bucket focus and neighboring buckets do not contradict the shape.",
            "Source/runtime is A/B, or C is restricted to watch/paper evidence only.",
            "Local ladder/lift confirmation is present; no dead/no-lift P0 tightening for the same city/bucket.",
            "Quote path is fresh enough to prove this is before repricing, not a screenshot after the move.",
        ],
        "do_not_trade_rules": [
            "Do not buy after-fact price >=0.80 even if the historical evidence is good.",
            "Do not buy died/no-lift shapes until the city/bucket passes a new clean quote path.",
            "Do not promote if ladder money readiness is missing.",
            "Do not promote if current/proven forward signal is missing.",
            "Do not use repair/dirty-source cities for money; keep them in simulation/watch.",
        ],
        "exit_rules": [
            "Take profit or mark closeout when the bucket reprices into helicopter range.",
            "Mark dead if the price path does not lift and the bucket probability fades.",
            "Invalidate the trade if source/settlement proof conflicts with the printed bucket.",
        ],
        "paper_condition": "Paper/watch is allowed for current pre-signals, blocked/repaired cities, and historical evidence lessons.",
        "manual_micro_condition": "Requires current forward-clean or active urgent pre-signal, source A/B, no P0 tightening, and a manual package; this report still does not place orders.",
        "auto_micro_condition": "Blocked until repeated current forward-clean samples prove lift before movement and dead/no-lift rate is controlled.",
        "current_status": "manual_review_with_blockers",
        "top_candidates": top_candidates,
        "forward_monitor": collect_forward(forward, PRINTED_STRATEGY),
        "tightening_rules": collect_tightening(tightening, PRINTED_STRATEGY),
        "strategy_tasks": collect_tasks(tasks, PRINTED_STRATEGY),
        "noise_summary": summary(noise),
        "status_counts": {
            "money": count_status(money, PRINTED_STRATEGY, "strategy_money_status"),
            "forward": count_status(forward, PRINTED_STRATEGY, "monitor_status"),
            "tightening": count_status(tightening, PRINTED_STRATEGY, "tightening_action"),
        },
        "next_practical_step": "Keep current pre-signals in forward monitor and reject late/dead shapes before manual package work.",
    }


def pre_peak_playbook(
    *,
    money: Mapping[str, Any],
    tasks: Mapping[str, Any],
    forward: Mapping[str, Any],
    tightening: Mapping[str, Any],
    drilldown: Mapping[str, Any],
) -> dict[str, Any]:
    drill_rows = best_rows(drilldown, PRE_PEAK_STRATEGY)
    top_candidates = [
        {
            "icao": row.get("icao"),
            "city": row.get("city"),
            "status": row.get("drilldown_status"),
            "score": row.get("drilldown_score"),
            "side": row.get("side"),
            "bucket": row.get("bucket"),
            "entry_reference": row.get("entry_reference"),
            "blockers": row.get("blockers"),
        }
        for row in drill_rows
    ]
    return {
        "strategy": PRE_PEAK_STRATEGY,
        "side": "NO",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "thesis": "Buy NO on an upper bucket when the city is near peak and the heating path is stalling before that upper bucket becomes realistic.",
        "what_we_buy": "Upper bucket NO only when weather says the remaining heat path is weak.",
        "entry_rules": [
            "Heating path is stalling, fragile, or peak-locked, not accelerating/building.",
            "Remaining-to-bucket is meaningful and time-to-peak is too short for a clean reach.",
            "Weather variables confirm stall: weaker solar/heating rate, clouds/rain/wind/humidity pressure, or spent day shape.",
            "Market still prices upper bucket too high relative to core probability.",
            "Source/runtime is A/B; advisory/source C remains paper/watch.",
            "A current forward-clean or urgent pre-signal exists; historical evidence alone is not a money trigger.",
        ],
        "do_not_trade_rules": [
            "Do not buy NO while the city is still accelerating or the heat path is building.",
            "Do not buy from historical readiness alone; require current signal.",
            "Do not buy if source/runtime is in repair or conflicts with settlement proof.",
            "Do not buy if the strategy drilldown has no stake_ready_review/manual package.",
            "Do not buy if neighboring buckets imply a higher peak path is still alive.",
        ],
        "exit_rules": [
            "Take profit after peak lock or when upper bucket price collapses.",
            "Cut/mark failed if actual temperature resumes heating toward the upper bucket.",
            "Invalidate if source/settlement closeout contradicts the stall thesis.",
        ],
        "paper_condition": "Paper rehearsal is allowed for stall shapes with source/watch proof and closeout tracking.",
        "manual_micro_condition": "Requires stake_ready_review/current forward-clean plus clean source and explicit operator review; this report still does not place orders.",
        "auto_micro_condition": "Blocked until multiple current stall signals close out cleanly with stable source and quote coverage.",
        "current_status": "paper_or_manual_review_with_blockers",
        "top_candidates": top_candidates,
        "forward_monitor": collect_forward(forward, PRE_PEAK_STRATEGY),
        "tightening_rules": collect_tightening(tightening, PRE_PEAK_STRATEGY),
        "strategy_tasks": collect_tasks(tasks, PRE_PEAK_STRATEGY),
        "drilldown_summary": summary(drilldown),
        "status_counts": {
            "money": count_status(money, PRE_PEAK_STRATEGY, "strategy_money_status"),
            "drilldown": count_status(drilldown, PRE_PEAK_STRATEGY, "drilldown_status"),
            "forward": count_status(forward, PRE_PEAK_STRATEGY, "monitor_status"),
        },
        "next_practical_step": "Collect stake-ready current stall signals; keep historical readiness in paper/manual review only.",
    }


def build_payload(
    *,
    money_readiness_json: Path = MONEY_READINESS_JSON,
    task_json: Path = TASK_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    tightening_json: Path = TIGHTENING_JSON,
    pre_peak_drilldown_json: Path = PRE_PEAK_DRILLDOWN_JSON,
    printed_noise_json: Path = PRINTED_NOISE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    money = read_json(money_readiness_json)
    tasks = read_json(task_json)
    forward = read_json(forward_monitor_json)
    tightening = read_json(tightening_json)
    drilldown = read_json(pre_peak_drilldown_json)
    noise = read_json(printed_noise_json)

    playbooks = [
        printed_playbook(money=money, tasks=tasks, forward=forward, tightening=tightening, noise=noise),
        pre_peak_playbook(money=money, tasks=tasks, forward=forward, tightening=tightening, drilldown=drilldown),
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_playbook_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "playbooks": len(playbooks),
            "strategies": [row["strategy"] for row in playbooks],
            "manual_micro_review_paths": [
                {
                    "strategy": row["strategy"],
                    "condition": row["manual_micro_condition"],
                    "current_status": row["current_status"],
                }
                for row in playbooks
            ],
            "auto_micro_allowed": 0,
            "top_next_steps": [
                {"strategy": row["strategy"], "next": row["next_practical_step"]} for row in playbooks
            ],
        },
        "rows": playbooks,
        "source_paths": {
            "money_readiness_json": str(money_readiness_json),
            "task_json": str(task_json),
            "forward_monitor_json": str(forward_monitor_json),
            "tightening_json": str(tightening_json),
            "pre_peak_drilldown_json": str(pre_peak_drilldown_json),
            "printed_noise_json": str(printed_noise_json),
        },
    }


def render_playbook_markdown(playbook: Mapping[str, Any]) -> str:
    def bullets(items: Sequence[Any]) -> list[str]:
        return [f"- {item}" for item in items]

    lines = [
        f"# {playbook.get('strategy')} Playbook",
        "",
        f"Side: **{playbook.get('side')}**",
        "",
        "Mode: **read-only playbook**. No orders, no live flags, no risk-limit changes.",
        "",
        f"Thesis: {playbook.get('thesis')}",
        "",
        f"What we buy: {playbook.get('what_we_buy')}",
        "",
        "## Entry Rules",
        *bullets(playbook.get("entry_rules") or []),
        "",
        "## Do Not Trade Rules",
        *bullets(playbook.get("do_not_trade_rules") or []),
        "",
        "## Exit Rules",
        *bullets(playbook.get("exit_rules") or []),
        "",
        "## Promotion Rules",
        f"- Paper: {playbook.get('paper_condition')}",
        f"- Manual micro: {playbook.get('manual_micro_condition')}",
        f"- Auto micro: {playbook.get('auto_micro_condition')}",
        "",
        "## Current Top Candidates",
        "| ICAO | City | Status | Side | Bucket | Entry | Score | Blockers |",
        "|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in playbook.get("top_candidates") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in listify(row.get("blockers"))[:4])
        lines.append(
            "| {icao} | {city} | {status} | {side} | {bucket} | {entry} | {score} | {blockers} |".format(
                icao=row.get("icao"),
                city=row.get("city") or "",
                status=row.get("status"),
                side=row.get("side") or playbook.get("side"),
                bucket=row.get("bucket"),
                entry=row.get("entry_reference"),
                score=row.get("score"),
                blockers=blockers,
            )
        )
    lines.extend(["", f"Next practical step: {playbook.get('next_practical_step')}", ""])
    return "\n".join(lines)


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary_payload = summary(payload)
    lines = [
        "# Strategy Playbook Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only practical strategy playbooks**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Playbooks: **{summary_payload.get('playbooks')}**",
        f"- Strategies: `{summary_payload.get('strategies')}`",
        f"- Auto micro allowed by this board: **{summary_payload.get('auto_micro_allowed')}**",
        "",
    ]
    for playbook in payload.get("rows") or []:
        if isinstance(playbook, Mapping):
            lines.append(render_playbook_markdown(playbook))
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "strategy",
    "side",
    "current_status",
    "what_we_buy",
    "paper_condition",
    "manual_micro_condition",
    "auto_micro_condition",
    "next_practical_step",
    "money_allowed_by_this_report",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def write_individual_playbooks(payload: Mapping[str, Any]) -> None:
    by_strategy = {str(row.get("strategy")): row for row in payload.get("rows") or [] if isinstance(row, Mapping)}
    printed = by_strategy.get(PRINTED_STRATEGY)
    pre_peak = by_strategy.get(PRE_PEAK_STRATEGY)
    if printed:
        PRINTED_OUTPUT_JSON.write_text(json.dumps(printed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        PRINTED_OUTPUT_MD.write_text(render_playbook_markdown(printed), encoding="utf-8")
    if pre_peak:
        PRE_PEAK_OUTPUT_JSON.write_text(json.dumps(pre_peak, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        PRE_PEAK_OUTPUT_MD.write_text(render_playbook_markdown(pre_peak), encoding="utf-8")


def run_strategy_playbook_board(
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
    write_individual_playbooks(payload)
    return payload


def main() -> None:
    payload = run_strategy_playbook_board()
    summary_payload = payload["summary"]
    print(
        "strategy_playbook_board "
        f"playbooks={summary_payload['playbooks']} "
        f"strategies={summary_payload['strategies']} "
        f"auto_micro_allowed={summary_payload['auto_micro_allowed']}"
    )


if __name__ == "__main__":
    main()
