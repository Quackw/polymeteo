#!/usr/bin/env python3
"""Drilldown for pre_peak_stall_upper_NO manual-micro readiness.

This is a read-only operator board for the first strategy-level money path.
It explains which city/bucket links are closest to manual micro review, which
are still paper/rehearsal, and what blocks them from stake-ready status.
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
TARGET_STRATEGY = "pre_peak_stall_upper_NO"
TARGET_SIDE = "NO"

STRATEGY_INVENTORY_JSON = ANALYSIS_DIR / "strategy_inventory_quality_board.json"
SURVIVAL_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
MANUAL_PACKAGE_JSON = ANALYSIS_DIR / "weather_core_manual_micro_package.json"
PROMOTION_AUDIT_JSON = ANALYSIS_DIR / "thermal_core_pre_peak_stall_promotion_audit.json"
PRE_SIGNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"

OUTPUT_JSON = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.json"
OUTPUT_MD = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.md"
OUTPUT_CSV = ANALYSIS_DIR / "pre_peak_stall_upper_no_drilldown.csv"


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


def is_target(row: Mapping[str, Any]) -> bool:
    return str(row.get("strategy") or row.get("label") or row.get("thermal_core_label") or "") == TARGET_STRATEGY and str(row.get("side") or TARGET_SIDE).upper() == TARGET_SIDE


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or TARGET_STRATEGY),
        str(row.get("side") or TARGET_SIDE).upper(),
    )


def latest_by_pair(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        if not is_target(row):
            continue
        key = pair_key(row)
        if key[0]:
            out[key] = row
    return out


def survival_pairs(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    return latest_by_pair(payload)


def all_target_pairs(*payloads: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    for payload in payloads:
        for row in rows(payload):
            if is_target(row):
                key = pair_key(row)
                if key[0]:
                    out.add(key)
    return out


def classify(row: Mapping[str, Any]) -> tuple[str, str, list[str], int]:
    ladder = str(row.get("ladder") or "")
    action = str(row.get("action") or "")
    review_status = str(row.get("review_status") or "")
    forward_clean = safe_int(row.get("forward_clean"))
    helicopters = safe_int(row.get("helicopters"))
    died = safe_int(row.get("died"))
    survival_rate = safe_float(row.get("survival_rate"), 0.0) or 0.0
    blockers = [str(item) for item in row.get("blockers") or []]
    score = safe_int(row.get("score")) or safe_int(row.get("quality_score"))

    if review_status == "current_forward_clean_review" or safe_int(row.get("recommended_stake_usd")) == 1:
        return "stake_ready_review", "current forward-clean package exists; operator may review $1, no auto-live", blockers, score + 120
    if ladder == "manual_micro_ready" or action == "manual_package_review":
        extra = []
        if forward_clean <= 0:
            extra.append("missing_current_forward_clean")
        return "manual_review_only", "historical/manual evidence exists, but current stake-ready signal is not clean", blockers + extra, score + 80
    if forward_clean > 0:
        return "forward_evidence_watch", "has proven pre-signal evidence; needs ladder/manual package alignment", blockers, score + 70
    if helicopters >= 3 or survival_rate >= 0.45:
        return "paper_rehearsal_watch", "shape has useful survival/helicopter evidence; keep rehearsal and city filters", blockers, score + 40
    if died >= max(3, helicopters + 2):
        return "tighten_filters", "too many dead outcomes; tighten city/hour/bucket/weather filters", blockers + ["too_many_dead_signals"], max(score, 0)
    return "collect_more_evidence", "not enough decisive evidence for this city/shape", blockers, max(score, 0)


def build_payload(
    *,
    strategy_inventory_json: Path = STRATEGY_INVENTORY_JSON,
    survival_json: Path = SURVIVAL_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    manual_package_json: Path = MANUAL_PACKAGE_JSON,
    promotion_audit_json: Path = PROMOTION_AUDIT_JSON,
    pre_signal_json: Path = PRE_SIGNAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    inventory = read_json(strategy_inventory_json)
    survival = read_json(survival_json)
    ladder = read_json(money_ladder_json)
    action = read_json(money_action_json)
    manual = read_json(manual_package_json)
    audit = read_json(promotion_audit_json)
    pre_signal = read_json(pre_signal_json)

    survival_map = survival_pairs(survival)
    ladder_map = latest_by_pair(ladder)
    action_map = latest_by_pair(action)
    manual_map = latest_by_pair(manual)
    pre_map = latest_by_pair(pre_signal)
    pairs = all_target_pairs(survival, ladder, action, manual, pre_signal)

    out_rows: list[dict[str, Any]] = []
    for key in sorted(pairs):
        surv = survival_map.get(key, {})
        lad = ladder_map.get(key, {})
        act = action_map.get(key, {})
        man = manual_map.get(key, {})
        pre = pre_map.get(key, {})
        merged: dict[str, Any] = {
            "icao": key[0],
            "strategy": TARGET_STRATEGY,
            "side": TARGET_SIDE,
            "city": surv.get("city") or lad.get("city") or act.get("city") or man.get("city") or pre.get("city"),
            "bucket": lad.get("sample_bucket_c") or man.get("bucket") or pre.get("bucket_c"),
            "source_grade": surv.get("source_grade") or lad.get("source_grade") or act.get("source_grade") or pre.get("source_grade"),
            "helicopters": surv.get("helicopters", 0),
            "forward_clean": surv.get("forward_clean", 0),
            "died": surv.get("died", 0),
            "pending_or_developing": surv.get("pending_or_developing", 0),
            "survival_rate": surv.get("survival_rate"),
            "dead_rate": surv.get("dead_rate"),
            "quality_score": surv.get("quality_score"),
            "quality_action": surv.get("quality_action"),
            "quality_reason": surv.get("quality_reason"),
            "ladder": lad.get("ladder"),
            "score": lad.get("score") or act.get("score") or man.get("score"),
            "entry_reference": lad.get("best_entry") or act.get("entry_reference") or man.get("entry_reference"),
            "paper_pnl_usd": lad.get("paper_pnl_usd") or act.get("paper_pnl_usd") or man.get("paper_pnl_usd"),
            "win_rate": lad.get("win_rate") or man.get("win_rate"),
            "action": act.get("action"),
            "forward_status": act.get("forward_status") or man.get("forward_status"),
            "review_status": act.get("review_status") or man.get("review_status"),
            "recommended_stake_usd": man.get("recommended_stake_usd") or act.get("recommended_stake_usd"),
            "pre_signal_outcome": pre.get("outcome"),
            "pre_entry": pre.get("entry_price_used") or pre.get("entry_price"),
            "pre_max_future_price": pre.get("max_future_price"),
            "pre_move": pre.get("move_from_entry_to_max"),
            "blockers": [],
            "money_allowed_by_this_report": False,
        }
        blockers = []
        for source in (lad, act, man):
            blockers.extend(str(item) for item in source.get("blockers") or source.get("forward_blockers") or [])
        merged["blockers"] = blockers
        status, reason, blockers, score = classify(merged)
        merged["drilldown_status"] = status
        merged["drilldown_reason"] = reason
        merged["blockers"] = blockers
        merged["drilldown_score"] = score
        out_rows.append(merged)

    order = {
        "stake_ready_review": 0,
        "manual_review_only": 1,
        "forward_evidence_watch": 2,
        "paper_rehearsal_watch": 3,
        "tighten_filters": 4,
        "collect_more_evidence": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("drilldown_status")), 9), -safe_int(row.get("drilldown_score")), str(row.get("icao"))))
    by_status = Counter(str(row.get("drilldown_status")) for row in out_rows)
    inv_target = next((row for row in rows(inventory) if row.get("strategy") == TARGET_STRATEGY), {})
    audit_summary = summary(audit)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "pre_peak_stall_upper_no_drilldown",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "strategy": TARGET_STRATEGY,
            "rows": len(out_rows),
            "by_status": dict(by_status),
            "stake_ready_review": by_status.get("stake_ready_review", 0),
            "manual_review_only": by_status.get("manual_review_only", 0),
            "paper_rehearsal_watch": by_status.get("paper_rehearsal_watch", 0),
            "top3": [
                {
                    "icao": row.get("icao"),
                    "status": row.get("drilldown_status"),
                    "score": row.get("drilldown_score"),
                    "bucket": row.get("bucket"),
                    "entry": row.get("entry_reference"),
                    "blockers": row.get("blockers"),
                }
                for row in out_rows[:3]
            ],
            "inventory_status": inv_target.get("strategy_quality_status"),
            "inventory_score": inv_target.get("strategy_score"),
            "promotion_audit_verdict": audit_summary.get("promotion_verdict"),
            "promotion_audit_reason": audit_summary.get("promotion_reason"),
            "money_allowed_by_this_report": False,
        },
        "rows": out_rows,
        "source_paths": {
            "strategy_inventory_json": str(strategy_inventory_json),
            "survival_json": str(survival_json),
            "money_ladder_json": str(money_ladder_json),
            "money_action_json": str(money_action_json),
            "manual_package_json": str(manual_package_json),
            "promotion_audit_json": str(promotion_audit_json),
            "pre_signal_json": str(pre_signal_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Pre-Peak Stall Upper NO Drilldown",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only strategy drilldown**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Strategy: **{s.get('strategy')}**",
        f"- Rows: **{s.get('rows')}**",
        f"- By status: `{s.get('by_status')}`",
        f"- Inventory status: **{s.get('inventory_status')}** score `{s.get('inventory_score')}`",
        f"- Promotion audit: **{s.get('promotion_audit_verdict')}** — {s.get('promotion_audit_reason')}",
        f"- Top-3: `{s.get('top3')}`",
        "",
        "| Status | ICAO | Score | Bucket | Entry | Survival | Heli | Died | Forward | Ladder | Action | Stake | Blockers |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|---:|---|",
    ]
    for row in rows(payload):
        lines.append(
            "| {status} | `{icao}` | {score} | {bucket} | {entry} | {survival} | {heli} | {died} | {forward} | {ladder} | {action} | {stake} | `{blockers}` |".format(
                status=row.get("drilldown_status"),
                icao=row.get("icao"),
                score=row.get("drilldown_score"),
                bucket=row.get("bucket"),
                entry=row.get("entry_reference") or row.get("pre_entry"),
                survival=row.get("survival_rate"),
                heli=row.get("helicopters"),
                died=row.get("died"),
                forward=row.get("forward_status") or row.get("pre_signal_outcome"),
                ladder=row.get("ladder"),
                action=row.get("action"),
                stake=row.get("recommended_stake_usd"),
                blockers=row.get("blockers"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "drilldown_status",
    "icao",
    "city",
    "bucket",
    "drilldown_score",
    "entry_reference",
    "recommended_stake_usd",
    "survival_rate",
    "helicopters",
    "forward_clean",
    "died",
    "ladder",
    "action",
    "forward_status",
    "review_status",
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


def run_pre_peak_stall_upper_no_drilldown() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_pre_peak_stall_upper_no_drilldown()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
