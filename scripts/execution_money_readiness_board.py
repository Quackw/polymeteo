#!/usr/bin/env python3
"""Current execution/money-readiness board.

This is the practical bridge from simulation to a possible tiny manual
micro-review. It joins the current strategy decision board with core/strategy
alignment, forward monitoring, and city/source money status.

Read-only: it never enables live trading, changes limits, or sends orders.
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
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
CORE_ALIGNMENT_JSON = ANALYSIS_DIR / "core_strategy_city_alignment_board.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "execution_money_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "execution_money_readiness_board.csv"


MONEY_STATUS_ORDER = {
    "manual_micro_ready": 0,
    "manual_micro_review": 1,
    "paper_rehearsal": 2,
    "watch_only": 3,
    "lesson_only": 4,
    "blocked": 5,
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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_of(row: Mapping[str, Any]) -> float | None:
    value = safe_float(row.get("bucket") or row.get("bucket_c") or row.get("sample_bucket_c"))
    return round(value, 6) if value is not None else None


def signal_key(row: Mapping[str, Any]) -> tuple[str, str, str, float | None]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
        bucket_of(row),
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def unique_list(values: Sequence[Any], limit: int | None = None) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = str(value)
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
        if limit is not None and len(out) >= limit:
            break
    return out


def index_by_signal(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    out: dict[tuple[str, str, str, float | None], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = signal_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def index_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        key = pair_key(row)
        if key[0] and key[1] and key[2]:
            out[key] = row
    return out


def city_index(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def timing_heating_late_or_spent(
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
) -> bool:
    temp_phase = str((temp_core or {}).get("temperature_phase") or "").lower()
    thermal_class = str((temp_core or {}).get("thermal_class") or "").lower()
    core_verdict = str((temp_core or {}).get("core_verdict") or "")
    heating_state = str((heating_path or {}).get("heating_path") or "")
    heating_blockers = listify((heating_path or {}).get("blockers"))
    hours_to_peak = safe_float((heating_path or {}).get("hours_to_peak"))
    near_peak_bucket_hold_window = (
        heating_state == "peak_locked"
        and hours_to_peak is not None
        and 0 < hours_to_peak <= 1.5
        and temp_phase not in {"past_peak", "closing_day"}
        and "post_peak_stall" not in thermal_class
    )
    if near_peak_bucket_hold_window:
        heating_blockers = [
            blocker
            for blocker in heating_blockers
            if "after_peak_or_closeout" not in blocker
        ]
    return (
        (core_verdict == "blocked_late" and not near_peak_bucket_hold_window)
        or temp_phase in {"past_peak", "closing_day"}
        or "post_peak_stall" in thermal_class
        or (heating_state in {"peak_locked", "stalling"} and not near_peak_bucket_hold_window)
        or any("after_peak_or_closeout" in blocker for blocker in heating_blockers)
    )


def match_row(
    row: Mapping[str, Any],
    exact: Mapping[tuple[str, str, str, float | None], Mapping[str, Any]],
    pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    return exact.get(signal_key(row)) or pair.get(pair_key(row))


def pre_by_signal(payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float | None], Mapping[str, Any]]:
    return index_by_signal(payload)


def base_status(decision: Mapping[str, Any]) -> str:
    name = str(decision.get("decision") or "")
    if name == "manual_micro_candidate":
        return "manual_micro_review"
    if name == "paper_rehearsal":
        return "paper_rehearsal"
    if name == "watch_only":
        return "watch_only"
    if name == "lesson_only":
        return "lesson_only"
    return "blocked"


def classify_money_status(
    decision: Mapping[str, Any],
    alignment: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    city_money: Mapping[str, Any] | None,
    pre_signal: Mapping[str, Any] | None,
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
) -> tuple[str, str, list[str]]:
    blockers = listify(decision.get("blockers"))
    decision_name = str(decision.get("decision") or "")
    alignment_name = str((alignment or {}).get("alignment") or "missing_core_alignment")
    forward_status = str((forward or {}).get("monitor_status") or "missing_forward_signal")
    city_status = str((city_money or {}).get("money_status") or (city_money or {}).get("status") or "")
    price = safe_float(decision.get("price") or decision.get("strategy_price") or (pre_signal or {}).get("price"))
    city_source_blocked = city_status in {"blocked_repair", "source_repair", "excluded", "not_for_live"}
    if not city_source_blocked and decision_name.startswith("blocked_by_source"):
        decision_name = "watch_only"
        blockers.append("stale_source_strategy_block_cleared")

    blockers.extend(listify((alignment or {}).get("blockers")))
    blockers.extend(f"forward:{item}" for item in listify((forward or {}).get("blockers")))
    if not city_source_blocked:
        blockers = [
            blocker
            for blocker in blockers
            if not (
                blocker.startswith("city_money_status:")
                or blocker.startswith("city_repair_lane:")
                or blocker.startswith("source_blocks_alignment")
            )
        ]

    if city_source_blocked:
        blockers.append(f"city_money_status:{city_status}")
        return "blocked", "city/source layer blocks money work", blockers
    if (decision_name.startswith("blocked_by_source") or alignment_name == "source_blocks_alignment") and city_source_blocked:
        blockers.append("source_blocks_alignment")
        return "blocked", "source/city layer blocks this signal", blockers
    if decision_name == "blocked_by_late_price" or alignment_name == "late_or_after_fact" or forward_status == "too_late_after_fact":
        blockers.append("late_or_after_fact")
        return "lesson_only", "price/signal is after-fact; learning only", blockers
    if decision_name == "lesson_only" or timing_heating_late_or_spent(temp_core, heating_path):
        blockers.append("timing_heating_late_or_spent")
        if decision_name == "lesson_only":
            blockers.append("strategy_decision:lesson_only")
        return "lesson_only", "timing/heating path is late or spent; record closeout lesson only", blockers
    if decision_name.startswith("blocked"):
        blockers.append(f"strategy_decision:{decision_name}")
        return "blocked", "strategy decision blocks money work", blockers
    if alignment_name == "core_conflicts_strategy":
        blockers.append("core_conflicts_strategy")
        return "blocked", "weather core conflicts with strategy thesis", blockers
    if alignment_name in {"strategy_without_bucket_core_link", "strategy_without_core", "missing_core_alignment"}:
        blockers.append(alignment_name)
        if base_status(decision) == "manual_micro_review":
            return "manual_micro_review", "manual package candidate, but no concrete core confirmation for ready status", blockers
        if base_status(decision) == "paper_rehearsal":
            return "paper_rehearsal", "simulation allowed, but no concrete core confirmation for money", blockers
        return "watch_only", "watch only until bucket/core link is concrete", blockers
    if forward_status == "forward_clean_candidate":
        if alignment_name == "core_strategy_aligned" and price is not None and price <= 0.25:
            return "manual_micro_ready", "forward-clean current signal with core alignment and cheap entry; manual review only", blockers
        return "manual_micro_review", "forward-clean signal exists, but core/price still needs manual review", blockers
    if decision_name == "manual_micro_candidate":
        blockers.append(f"forward_status:{forward_status}")
        return "manual_micro_review", "manual package candidate, but not enough for ready status", blockers
    if alignment_name in {"core_strategy_aligned", "core_supports_needs_market_confirmation", "core_supports_stall_watch"}:
        if base_status(decision) == "paper_rehearsal":
            return "paper_rehearsal", "core supports thesis; keep simulation and closeout tracking", blockers
        return "watch_only", "core supports, but decision is not a paper/manual package", blockers
    if str((pre_signal or {}).get("verdict") or "") == "pre_helicopter_rehearsal_candidate":
        return "paper_rehearsal", "early pre-signal exists; keep in paper until forward-clean", blockers
    return base_status(decision), "default money readiness from strategy decision", blockers


def next_action_for(status: str) -> str:
    if status == "manual_micro_ready":
        return "prepare $1 manual micro package review; still no automatic order"
    if status == "manual_micro_review":
        return "build/review manual package; wait for missing confirmations"
    if status == "paper_rehearsal":
        return "simulate/paper and close out outcome"
    if status == "watch_only":
        return "watch quote path and collect evidence"
    if status == "lesson_only":
        return "record closeout/graph lesson only; do not count as simulated entry"
    return "do not trade; repair blockers first"


def build_row(
    decision: Mapping[str, Any],
    *,
    alignment: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
    city_money: Mapping[str, Any] | None,
    pre_signal: Mapping[str, Any] | None,
    temp_core: Mapping[str, Any] | None,
    heating_path: Mapping[str, Any] | None,
) -> dict[str, Any]:
    status, reason, blockers = classify_money_status(decision, alignment, forward, city_money, pre_signal, temp_core, heating_path)
    return {
        "money_status": status,
        "money_reason": reason,
        "next_action": next_action_for(status),
        "icao": str(decision.get("icao") or "").upper(),
        "city": decision.get("city") or (alignment or {}).get("city") or (city_money or {}).get("city"),
        "strategy": decision.get("strategy"),
        "side": decision.get("side"),
        "bucket": decision.get("bucket"),
        "price": decision.get("price") or decision.get("strategy_price") or (pre_signal or {}).get("price"),
        "strategy_decision": decision.get("decision"),
        "core_alignment": (alignment or {}).get("alignment"),
        "core_alignment_reason": (alignment or {}).get("alignment_reason"),
        "core_probability": (alignment or {}).get("core_probability"),
        "core_market_verdict": (alignment or {}).get("core_market_verdict"),
        "forward_status": (forward or {}).get("monitor_status"),
        "forward_move": (forward or {}).get("move_from_entry_to_max"),
        "forward_current_price": (forward or {}).get("current_price"),
        "pre_signal_verdict": (pre_signal or {}).get("verdict"),
        "pre_signal_priority": (pre_signal or {}).get("priority"),
        "core_verdict": (temp_core or {}).get("core_verdict"),
        "temperature_phase": (temp_core or {}).get("temperature_phase"),
        "thermal_class": (temp_core or {}).get("thermal_class"),
        "heating_path": (heating_path or {}).get("heating_path"),
        "early_signal_verdict": (heating_path or {}).get("early_signal_verdict"),
        "source_city_money_status": (city_money or {}).get("money_status") or (city_money or {}).get("status"),
        "source_city_rating": (city_money or {}).get("rating"),
        "blockers": unique_list(blockers, limit=12),
        "recommended_stake_usd": 1 if status == "manual_micro_ready" else 0,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("money_status")) for row in out_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in out_rows)
    by_alignment = Counter(str(row.get("core_alignment")) for row in out_rows)
    ready = [row for row in out_rows if row.get("money_status") == "manual_micro_ready"]
    review = [row for row in out_rows if row.get("money_status") == "manual_micro_review"]
    paper = [row for row in out_rows if row.get("money_status") == "paper_rehearsal"]
    lessons = [row for row in out_rows if row.get("money_status") == "lesson_only"]
    focus_icaos = {"RJTT", "CYYZ", "WSSS", "ZGSZ", "ZHHH"}
    focus_rows = [row for row in out_rows if str(row.get("icao") or "").upper() in focus_icaos]
    return {
        "rows": len(out_rows),
        "by_money_status": dict(by_status),
        "by_strategy": dict(by_strategy),
        "by_core_alignment": dict(by_alignment),
        "manual_micro_ready": by_status.get("manual_micro_ready", 0),
        "manual_micro_review": by_status.get("manual_micro_review", 0),
        "paper_rehearsal": by_status.get("paper_rehearsal", 0),
        "watch_only": by_status.get("watch_only", 0),
        "lesson_only": by_status.get("lesson_only", 0),
        "blocked": by_status.get("blocked", 0),
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "top_manual_micro_ready": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "price": row.get("price"),
                "reason": row.get("money_reason"),
            }
            for row in ready[:8]
        ],
        "top_manual_micro_review": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "price": row.get("price"),
                "forward_status": row.get("forward_status"),
                "core_alignment": row.get("core_alignment"),
            }
            for row in review[:8]
        ],
        "top_paper_rehearsal": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "core_alignment": row.get("core_alignment"),
            }
            for row in paper[:8]
        ],
        "top_lesson_only": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "core_verdict": row.get("core_verdict"),
                "heating_path": row.get("heating_path"),
                "reason": row.get("money_reason"),
            }
            for row in lessons[:8]
        ],
        "focus_cases": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "money_status": row.get("money_status"),
                "price": row.get("price"),
                "core_alignment": row.get("core_alignment"),
                "forward_status": row.get("forward_status"),
                "blockers": row.get("blockers"),
            }
            for row in focus_rows[:16]
        ],
    }


def build_payload(
    *,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    core_alignment_json: Path = CORE_ALIGNMENT_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    decision_payload = read_json(strategy_decision_json)
    alignment_payload = read_json(core_alignment_json)
    forward_payload = read_json(forward_monitor_json)
    city_payload = read_json(city_money_json)
    pre_payload = read_json(pre_helicopter_json)
    temp_payload = read_json(temperature_core_json)
    heating_payload = read_json(heating_path_json)

    alignment_exact = index_by_signal(alignment_payload)
    alignment_pair = index_by_pair(alignment_payload)
    forward_exact = index_by_signal(forward_payload)
    forward_pair = index_by_pair(forward_payload)
    city_by_icao = city_index(city_payload)
    pre_exact = pre_by_signal(pre_payload)
    pre_pair = index_by_pair(pre_payload)
    temp_by_icao = city_index(temp_payload)
    heating_by_icao = city_index(heating_payload)

    out_rows: list[dict[str, Any]] = []
    for decision in rows(decision_payload):
        icao = str(decision.get("icao") or "").upper()
        if not icao:
            continue
        alignment = match_row(decision, alignment_exact, alignment_pair)
        forward = match_row(decision, forward_exact, forward_pair)
        pre_signal = match_row(decision, pre_exact, pre_pair)
        out_rows.append(
            build_row(
                decision,
                alignment=alignment,
                forward=forward,
                city_money=city_by_icao.get(icao),
                pre_signal=pre_signal,
                temp_core=temp_by_icao.get(icao),
                heating_path=heating_by_icao.get(icao),
            )
        )

    out_rows.sort(
        key=lambda row: (
            MONEY_STATUS_ORDER.get(str(row.get("money_status")), 99),
            str(row.get("strategy") or ""),
            str(row.get("icao") or ""),
            safe_float(row.get("bucket"), 9999) or 9999,
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_execution_money_readiness",
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "source_paths": {
            "strategy_decision": str(strategy_decision_json),
            "core_alignment": str(core_alignment_json),
            "forward_monitor": str(forward_monitor_json),
            "city_money": str(city_money_json),
            "pre_helicopter": str(pre_helicopter_json),
            "temperature_core": str(temperature_core_json),
            "heating_path": str(heating_path_json),
        },
    }


def write_outputs(payload: Mapping[str, Any]) -> None:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    out_rows = rows(payload)
    if out_rows:
        with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(out_rows[0].keys()))
            writer.writeheader()
            writer.writerows(out_rows)
    summary = payload.get("summary", {})
    lines = [
        "# Execution Money Readiness Board",
        "",
        f"Generated: {payload.get('generated_at_utc')}",
        "",
        "Read-only: no live flags, no risk-limit changes, no orders.",
        "",
        "## Summary",
        "",
        f"- rows: {summary.get('rows')}",
        f"- manual_micro_ready: {summary.get('manual_micro_ready')}",
        f"- manual_micro_review: {summary.get('manual_micro_review')}",
        f"- paper_rehearsal: {summary.get('paper_rehearsal')}",
        f"- watch_only: {summary.get('watch_only')}",
        f"- lesson_only: {summary.get('lesson_only')}",
        f"- blocked: {summary.get('blocked')}",
        "",
        "## Top Manual Review",
        "",
    ]
    for item in summary.get("top_manual_micro_ready", []):
        lines.append(
            f"- READY {item.get('icao')} {item.get('strategy')} {item.get('side')} "
            f"{item.get('bucket')} price={item.get('price')}: {item.get('reason')}"
        )
    for item in summary.get("top_manual_micro_review", []):
        lines.append(
            f"- REVIEW {item.get('icao')} {item.get('strategy')} {item.get('side')} "
            f"{item.get('bucket')} price={item.get('price')} "
            f"forward={item.get('forward_status')} core={item.get('core_alignment')}"
        )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    payload = build_payload()
    write_outputs(payload)
    summary = payload["summary"]
    print(
        "execution_money_readiness_board "
        f"rows={summary['rows']} ready={summary['manual_micro_ready']} "
        f"review={summary['manual_micro_review']} paper={summary['paper_rehearsal']} "
        f"blocked={summary['blocked']}"
    )


if __name__ == "__main__":
    main()
