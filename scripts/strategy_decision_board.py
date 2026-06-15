#!/usr/bin/env python3
"""Read-only decision board for current strategy signals.

Playbooks define the rules. This board applies those rules to current and
recent strategy rows and produces a practical operator decision:

- manual_micro_candidate: review package can be prepared; still no order
- paper_rehearsal: useful training signal, no money
- lesson_only: closeout/research evidence only, not a simulated entry
- watch_only: observe quote path
- blocked_by_late_price/source/filter/strategy_rule: do not trade

It never places orders, changes live flags, or edits risk limits.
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
PLAYBOOK_JSON = ANALYSIS_DIR / "strategy_playbook_board.json"
STAKE_JSON = ANALYSIS_DIR / "current_stake_readiness_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
TIGHTENING_JSON = ANALYSIS_DIR / "strategy_filter_tightening_board.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
PRE_PEAK_DRILLDOWN_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.json"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
OUTPUT_MD = ANALYSIS_DIR / "strategy_decision_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "strategy_decision_board.csv"

TARGET_STRATEGIES = {"printed_bucket_market_lag_v2", "pre_peak_stall_upper_NO"}
AFTER_FACT_PRICE = 0.80
CITY_LEVEL_QUARANTINE_ICAOS = {"EDDM", "HKO", "ZUUU"}
SHADOW_ONLY_STRATEGIES = {"printed_bucket_market_lag_v2"}
NEAR_PEAK_BUCKET_HOLD_MAX_HOURS = 1.5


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


def bucket_of(row: Mapping[str, Any]) -> float | None:
    return safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))


def signal_key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    bucket = bucket_of(row)
    return (
        str(row.get("icao") or "").upper(),
        strategy_of(row),
        str(row.get("side") or "").upper(),
        round(bucket, 6) if bucket is not None else None,
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        strategy_of(row),
        str(row.get("side") or "").upper(),
    )


def latest_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] in TARGET_STRATEGIES and key[2]:
            out[key] = row
    return out


def latest_by_signal(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] and key[1] in TARGET_STRATEGIES and key[2]:
            out[key] = row
    return out


def playbook_by_strategy(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {strategy_of(row): row for row in rows(payload) if strategy_of(row)}


def tightening_by_signal(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], list[Mapping[str, Any]]]:
    out: dict[tuple[str, str, str, float | None], list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] and key[1] in TARGET_STRATEGIES and key[2]:
            out.setdefault(key, []).append(row)
    return out


def latest_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def collect_candidate_keys(*payloads: Mapping[str, Any]) -> set[tuple[str, str, str, float | None]]:
    keys: set[tuple[str, str, str, float | None]] = set()
    for payload in payloads:
        for row in rows(payload):
            key = signal_key(row)
            if key[0] and key[1] in TARGET_STRATEGIES and key[2]:
                keys.add(key)
    return keys


def sort_key(key: tuple[str, str, str, float | None]) -> tuple[str, str, str, float]:
    bucket = key[3]
    return (key[0], key[1], key[2], bucket if bucket is not None else -999.0)


def price_from(*items: Mapping[str, Any] | None) -> float | None:
    for item in items:
        if not item:
            continue
        price = safe_float(item.get("current_price") or item.get("pre_price") or item.get("price") or item.get("entry_reference"))
        if price is not None:
            return price
    return None


def near_peak_bucket_hold_window(
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
) -> bool:
    temp_phase = str((temp_core or {}).get("temperature_phase") or "").lower()
    thermal_class = str((temp_core or {}).get("thermal_class") or "").lower()
    heating_state = str((heating_path or {}).get("heating_path") or "")
    hours_to_peak = safe_float((heating_path or {}).get("hours_to_peak"))

    return (
        heating_state == "peak_locked"
        and hours_to_peak is not None
        and 0 < hours_to_peak <= NEAR_PEAK_BUCKET_HOLD_MAX_HOURS
        and temp_phase not in {"past_peak", "closing_day"}
        and "post_peak_stall" not in thermal_class
    )


def source_blockers(*items: Mapping[str, Any] | None) -> list[str]:
    blockers: list[str] = []
    for item in items:
        if not item:
            continue
        blockers.extend(listify(item.get("blockers")))
        grade = str(item.get("source_grade") or "").upper()
        if grade in {"C", "D"}:
            blockers.append(f"source_grade:{grade}")
        money_status = str(item.get("city_money_status") or "")
        if money_status == "blocked_repair":
            blockers.append("city_money_status:blocked_repair")
    return blockers


def decision_for(
    *,
    strategy: str,
    price: float | None,
    stake: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    money_action: Mapping[str, Any] | None,
    drilldown: Mapping[str, Any] | None,
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
    tighten_rows: Sequence[Mapping[str, Any]],
) -> tuple[str, str, list[str], int]:
    blockers = source_blockers(stake, forward, pre, money_action, drilldown)
    blockers.extend(str(row.get("tightening_action")) for row in tighten_rows if row.get("priority") == "P0")
    temp_phase = str((temp_core or {}).get("temperature_phase") or "").lower()
    thermal_class = str((temp_core or {}).get("thermal_class") or "").lower()
    core_verdict = str((temp_core or {}).get("core_verdict") or "")
    heating_state = str((heating_path or {}).get("heating_path") or "")
    heating_blockers = listify((heating_path or {}).get("blockers"))

    if price is not None and price >= AFTER_FACT_PRICE:
        return "blocked_by_late_price", "price is already after-fact; learning only", blockers, 15
    if near_peak_bucket_hold_window(temp_core, heating_path):
        heating_blockers = [
            blocker
            for blocker in heating_blockers
            if "after_peak_or_closeout" not in blocker
        ]
    if (
        (core_verdict == "blocked_late" and not near_peak_bucket_hold_window(temp_core, heating_path))
        or temp_phase in {"past_peak", "closing_day"}
        or "post_peak_stall" in thermal_class
        or (heating_state in {"peak_locked", "stalling"} and not near_peak_bucket_hold_window(temp_core, heating_path))
        or any("after_peak_or_closeout" in blocker for blocker in heating_blockers)
    ):
        blockers.append("timing_heating_late_or_spent")
        return "lesson_only", "local timing/heating path is late or spent; keep closeout evidence only", blockers, 18
    if any(blocker in {"city_money_status:blocked_repair"} or blocker.startswith("source_grade:D") for blocker in blockers):
        return "blocked_by_source", "source/city layer blocks money; keep simulation only", blockers, 20
    if any(blocker in {"tighten_late_price", "tighten_no_lift"} for blocker in blockers):
        return "blocked_by_filter", "strategy filter has P0 late/no-lift tightening for this shape", blockers, 25

    stake_status = str((stake or {}).get("readiness_status") or "")
    forward_status = str((forward or {}).get("monitor_status") or "")
    pre_verdict = str((pre or {}).get("verdict") or "")
    pre_priority = str((pre or {}).get("priority") or "")
    action = str((money_action or {}).get("action") or "")
    drill_status = str((drilldown or {}).get("drilldown_status") or "")

    if stake_status == "stake_ready_review":
        return "manual_micro_candidate", "stake board says current forward signal is clean; prepare review only", blockers, 95
    if forward_status == "forward_clean_candidate":
        return "manual_micro_candidate", "forward monitor has a current clean candidate; prepare review only", blockers, 90
    if pre_verdict == "pre_helicopter_rehearsal_candidate" and pre_priority == "urgent":
        return "paper_rehearsal", "urgent pre-signal exists; watch quote path until lift/death", blockers, 72
    if forward_status in {"partial_lift_watch", "still_watching"}:
        return "watch_only", "signal is active but not clean enough for money review", blockers, 65
    if action == "paper_rehearsal" or drill_status == "paper_rehearsal_watch":
        return "paper_rehearsal", "strategy is useful for training and closeout, not money", blockers, 45
    if forward_status == "forward_clean_evidence_review":
        return "blocked_by_late_price", "historical forward proof exists, but current price is no-entry", blockers, 35
    if forward_status in {"died_or_blocked", "too_late_after_fact"}:
        return "blocked_by_filter", "forward monitor says this signal died, is blocked, or is too late", blockers, 30
    if strategy == "pre_peak_stall_upper_NO" and drill_status:
        return "watch_only", "pre-peak stall has evidence, but no current stake-ready signal", blockers, 50
    return "blocked_by_strategy_rule", "playbook requires current signal, clean source, ladder/lift, and package alignment", blockers, 25


def operational_policy_override(
    *,
    icao: str,
    strategy: str,
    decision: str,
) -> tuple[str, str]:
    if decision not in {"manual_micro_candidate", "paper_rehearsal", "watch_only"}:
        return decision, ""
    if icao in CITY_LEVEL_QUARANTINE_ICAOS:
        return "review_only_city_quarantine", f"city_quarantine:{icao}"
    if strategy in SHADOW_ONLY_STRATEGIES:
        return "shadow_only_strategy_policy", f"shadow_only_strategy:{strategy}"
    return decision, ""


def build_row(
    key: tuple[str, str, str, float | None],
    *,
    playbook: Mapping[str, Any] | None,
    stake: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    pre: Mapping[str, Any] | None,
    money_action: Mapping[str, Any] | None,
    drilldown: Mapping[str, Any] | None,
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
    tighten_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    icao, strategy, side, bucket = key
    price = price_from(forward, pre, stake, money_action, drilldown)
    decision, reason, blockers, score = decision_for(
        strategy=strategy,
        price=price,
        stake=stake,
        forward=forward,
        pre=pre,
        money_action=money_action,
        drilldown=drilldown,
        temp_core=temp_core,
        heating_path=heating_path,
        tighten_rows=tighten_rows,
    )
    final_decision, policy_reason = operational_policy_override(icao=icao, strategy=strategy, decision=decision)
    return {
        "decision": final_decision,
        "base_decision": decision,
        "decision_reason": reason,
        "decision_score": score,
        "icao": icao,
        "city": (forward or pre or stake or money_action or drilldown or {}).get("city"),
        "strategy": strategy,
        "side": side,
        "bucket": bucket,
        "price": price,
        "what_we_buy": (playbook or {}).get("what_we_buy"),
        "stake_status": (stake or {}).get("readiness_status"),
        "forward_status": (forward or {}).get("monitor_status"),
        "pre_verdict": (pre or {}).get("verdict"),
        "pre_priority": (pre or {}).get("priority"),
        "money_action": (money_action or {}).get("action"),
        "drilldown_status": (drilldown or {}).get("drilldown_status"),
        "core_verdict": (temp_core or {}).get("core_verdict"),
        "temperature_phase": (temp_core or {}).get("temperature_phase"),
        "thermal_class": (temp_core or {}).get("thermal_class"),
        "heating_path": (heating_path or {}).get("heating_path"),
        "early_signal_verdict": (heating_path or {}).get("early_signal_verdict"),
        "tightening_actions": [row.get("tightening_action") for row in tighten_rows],
        "operational_policy_reason": policy_reason or None,
        "blockers": blockers,
        "next_action": next_action_for(final_decision),
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def next_action_for(decision: str) -> str:
    if decision == "manual_micro_candidate":
        return "prepare manual package review; no automatic order"
    if decision == "review_only_city_quarantine":
        return "keep city in quarantine; review evidence only and do not promote to money lane"
    if decision == "shadow_only_strategy_policy":
        return "keep strategy shadow-only; collect paper/closeout evidence without money promotion"
    if decision == "paper_rehearsal":
        return "simulate/paper and close out outcome"
    if decision == "lesson_only":
        return "record closeout/graph lesson only; do not count as simulated entry"
    if decision == "watch_only":
        return "watch quote path until lift/death/forward_clean"
    if decision == "blocked_by_late_price":
        return "record as after-fact lesson; no entry"
    if decision == "blocked_by_source":
        return "repair/source evidence before money review"
    if decision == "blocked_by_filter":
        return "feed into tightening filters and wait for a cleaner shape"
    return "keep blocked by playbook until current clean signal appears"


def build_payload(
    *,
    playbook_json: Path = PLAYBOOK_JSON,
    stake_json: Path = STAKE_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    tightening_json: Path = TIGHTENING_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    pre_peak_drilldown_json: Path = PRE_PEAK_DRILLDOWN_JSON,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    playbooks = playbook_by_strategy(read_json(playbook_json))
    stake_payload = read_json(stake_json)
    forward_payload = read_json(forward_monitor_json)
    pre_payload = read_json(pre_helicopter_json)
    tightening_payload = read_json(tightening_json)
    money_action_payload = read_json(money_action_json)
    drilldown_payload = read_json(pre_peak_drilldown_json)
    temp_core_payload = read_json(temperature_core_json)
    heating_payload = read_json(heating_path_json)

    stake_by_pair = latest_by_pair(stake_payload)
    forward_by_signal = latest_by_signal(forward_payload)
    pre_by_signal = latest_by_signal(pre_payload)
    money_by_pair = latest_by_pair(money_action_payload)
    drill_by_pair = latest_by_pair(drilldown_payload)
    temp_by_icao = latest_by_icao(temp_core_payload)
    heating_by_icao = latest_by_icao(heating_payload)
    tight_by_signal = tightening_by_signal(tightening_payload)
    keys = collect_candidate_keys(stake_payload, forward_payload, pre_payload, money_action_payload, drilldown_payload, tightening_payload)

    out_rows: list[dict[str, Any]] = []
    for key in sorted(keys, key=sort_key):
        pair = key[:3]
        out_rows.append(
            build_row(
                key,
                playbook=playbooks.get(key[1]),
                stake=stake_by_pair.get(pair),
                forward=forward_by_signal.get(key),
                pre=pre_by_signal.get(key),
                money_action=money_by_pair.get(pair),
                drilldown=drill_by_pair.get(pair),
                temp_core=temp_by_icao.get(key[0]),
                heating_path=heating_by_icao.get(key[0]),
                tighten_rows=tight_by_signal.get(key, []),
            )
        )

    order = {
        "manual_micro_candidate": 0,
        "review_only_city_quarantine": 1,
        "shadow_only_strategy_policy": 2,
        "paper_rehearsal": 3,
        "watch_only": 4,
        "lesson_only": 5,
        "blocked_by_late_price": 6,
        "blocked_by_source": 7,
        "blocked_by_filter": 8,
        "blocked_by_strategy_rule": 9,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("decision")), 9), -safe_int(row.get("decision_score")), str(row.get("icao"))))
    by_decision = Counter(str(row.get("decision")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "strategy_decision_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": {
            "rows": len(out_rows),
            "by_decision": dict(by_decision),
            "manual_micro_candidate": by_decision.get("manual_micro_candidate", 0),
            "review_only_city_quarantine": by_decision.get("review_only_city_quarantine", 0),
            "shadow_only_strategy_policy": by_decision.get("shadow_only_strategy_policy", 0),
            "paper_rehearsal": by_decision.get("paper_rehearsal", 0),
            "lesson_only": by_decision.get("lesson_only", 0),
            "watch_only": by_decision.get("watch_only", 0),
            "blocked": sum(count for key, count in by_decision.items() if key.startswith("blocked_")),
            "policy_overrides": dict(
                Counter(str(row.get("operational_policy_reason")) for row in out_rows if row.get("operational_policy_reason"))
            ),
            "top_actions": [
                {
                    "decision": row.get("decision"),
                    "base_decision": row.get("base_decision"),
                    "icao": row.get("icao"),
                    "strategy": row.get("strategy"),
                    "side": row.get("side"),
                    "bucket": row.get("bucket"),
                    "price": row.get("price"),
                    "operational_policy_reason": row.get("operational_policy_reason"),
                    "next_action": row.get("next_action"),
                }
                for row in out_rows[:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "playbook_json": str(playbook_json),
            "stake_json": str(stake_json),
            "forward_monitor_json": str(forward_monitor_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "tightening_json": str(tightening_json),
            "money_action_json": str(money_action_json),
            "pre_peak_drilldown_json": str(pre_peak_drilldown_json),
            "temperature_core_json": str(temperature_core_json),
            "heating_path_json": str(heating_path_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Strategy Decision Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only current strategy decisions**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Decisions: `{summary.get('by_decision')}`",
        f"- Manual micro candidates: **{summary.get('manual_micro_candidate')}**",
        f"- Shadow/review-only policy rows: **{summary.get('shadow_only_strategy_policy', 0) + summary.get('review_only_city_quarantine', 0)}**",
        "",
        "| Decision | ICAO | City | Strategy | Side | Bucket | Price | Score | Next action |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {decision} | `{icao}` | {city} | `{strategy}` | {side} | {bucket} | {price} | {score} | {next_action} |".format(
                decision=row.get("decision"),
                icao=row.get("icao"),
                city=row.get("city") or "",
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                price=row.get("price"),
                score=row.get("decision_score"),
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "decision",
    "base_decision",
    "decision_reason",
    "decision_score",
    "icao",
    "city",
    "strategy",
    "side",
    "bucket",
    "price",
    "stake_status",
    "forward_status",
    "pre_verdict",
    "pre_priority",
    "money_action",
    "drilldown_status",
    "core_verdict",
    "temperature_phase",
    "thermal_class",
    "heating_path",
    "early_signal_verdict",
    "operational_policy_reason",
    "next_action",
    "blockers",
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
            flat["blockers"] = json.dumps(row.get("blockers") or [], ensure_ascii=False)
            writer.writerow(flat)


def run_strategy_decision_board(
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
    payload = run_strategy_decision_board()
    summary = payload["summary"]
    print(
        "strategy_decision_board "
        f"rows={summary['rows']} "
        f"decisions={summary['by_decision']} "
        f"manual_micro_candidate={summary['manual_micro_candidate']}"
    )


if __name__ == "__main__":
    main()
