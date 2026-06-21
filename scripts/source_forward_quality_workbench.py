#!/usr/bin/env python3
"""Joint workbench for source tails and forward-clean signal quality.

Read-only. This is the operator bridge for the current quality phase:

- keep FACT/RPLL/SBGR/KBKF source tails explicit;
- keep RKSI/RCSS/RKPK style pre-helicopter candidates visible;
- explain what must happen before a signal can count as forward-clean.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_TAIL_JSON = ANALYSIS_DIR / "source_tail_evidence_board.json"
SOURCE_DRILLDOWN_JSON = ANALYSIS_DIR / "source_runtime_tail_drilldown.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
SIGNAL_JSON = ANALYSIS_DIR / "signal_quality_execution_board.json"
FORWARD_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
P2_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_forward_quality_workbench.json"
OUTPUT_MD = ANALYSIS_DIR / "source_forward_quality_workbench.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_forward_quality_workbench.csv"

TARGET_SOURCE_TAILS = {"FACT", "RPLL", "SBGR", "KBKF"}
TARGET_FORWARD_ICAOS = {"RKSI", "RCSS", "RKPK"}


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [item for item in str(value).replace(";", "|").split("|") if item]


def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def source_action(row: Mapping[str, Any], drill: Mapping[str, Any] | None) -> tuple[str, str, str]:
    icao = str(row.get("icao") or "").upper()
    lane = str(row.get("evidence_lane") or "")
    repair_lane = str(row.get("repair_lane") or "")
    blockers = set(as_list(row.get("sample_blockers")))
    grade = str(row.get("runtime_source_grade") or "")
    if lane == "ready_for_clear_review":
        return "source_ready_review", "medium", "review once more, then normal watch/simulation only"
    if "hard_conflict_not_advisory" in blockers:
        return (
            "resolve_hard_conflict",
            "high",
            "compare settlement fact vs runtime/nowcast; block money until conflict becomes advisory or disappears",
        )
    if "runtime_grade_not_AB" in blockers or grade == "D":
        return (
            "repair_runtime_grade",
            "high" if icao in TARGET_SOURCE_TAILS else "medium",
            "fresh actual plus runtime grade A/B for clean cycles; keep money blocked",
        )
    if repair_lane == "source_c_evidence_upgrade" or lane == "collect_closeout_evidence":
        return (
            "source_c_evidence_upgrade",
            "high" if icao not in TARGET_SOURCE_TAILS else "medium",
            str((drill or {}).get("next_action") or row.get("evidence_needed") or "collect closeout/source-C proof before money review"),
        )
    if lane == "collect_clean_samples":
        left = row.get("remaining_clean_samples")
        return "collect_clean_samples", "medium", f"keep collecting clean source samples; remaining={left}"
    cause = str((drill or {}).get("root_cause") or "")
    if cause:
        return "review_source_cause", "medium", str((drill or {}).get("next_action") or cause)
    return "monitor_source_tail", "low", "keep source evidence journal running"


def signal_action(row: Mapping[str, Any]) -> tuple[str, str, str]:
    action = str(row.get("action") or "")
    blockers = as_list(row.get("blockers"))
    price = safe_float(row.get("current_price"))
    if action == "forward_clean_candidate":
        return "forward_clean", "high", "can count for paper-live rehearsal, not auto-money by itself"
    if action == "ladder_shape_review":
        return (
            "wait_ladder_shape",
            "high",
            "price is low, but neighbor bucket ladder is not local yet; keep quote path and lift watch active",
        )
    if action == "wait_for_lift_confirmation":
        return "wait_lift_confirmation", "medium", "cheap bucket, but movement is not confirmed yet"
    if action == "repair_source_before_signal":
        return "repair_source_before_forward", "high", "source/city layer blocks this from counting as forward-clean"
    if action == "price_too_high":
        return "price_too_high", "low", "training/watch only; entry band already too expensive"
    if action == "too_late_after_fact":
        return "after_fact_learning", "low", "move already repriced; keep as learning evidence"
    if price is not None and price < 0.01:
        return "below_entry_floor", "medium", "too cheap/illiquid to count yet; watch for first real lift above floor"
    if blockers:
        return "blocked_signal_review", "medium", "; ".join(blockers[:3])
    return "monitor_signal", "medium", "keep collecting pre-signal evidence"


def p2_source_validation_action(row: Mapping[str, Any]) -> tuple[str, str, str]:
    action = str(row.get("current_repair") or row.get("next_action") or "")
    timing = str(row.get("operator_timing_state") or "")
    if "validate_source_advisory_against_next_truth" not in action:
        return "", "", ""
    urgency = "high" if timing == "repair_ready" else "medium"
    detail = str(
        row.get("next_action")
        or "validate source advisory against next truth before any promotion"
    )
    return "validate_source_advisory_against_next_truth", urgency, detail


def build_payload(generated_at_utc: str | None = None) -> dict[str, Any]:
    source_rows = rows(read_json(SOURCE_TAIL_JSON))
    drill_map = by_icao(read_json(SOURCE_DRILLDOWN_JSON))
    signal_rows = rows(read_json(SIGNAL_JSON))
    pre_map = by_icao(read_json(PRE_JSON))
    forward_map = by_icao(read_json(FORWARD_JSON))
    p2_rows = rows(read_json(P2_REPAIR_JSON))

    out_rows: list[dict[str, Any]] = []
    for row in source_rows:
        icao = str(row.get("icao") or "").upper()
        if icao not in TARGET_SOURCE_TAILS and row.get("repair_status") not in {"still_blocked", "collecting_clean_samples"}:
            continue
        action, urgency, detail = source_action(row, drill_map.get(icao))
        out_rows.append(
            {
                "layer": "source",
                "icao": icao,
                "city": row.get("city"),
                "urgency": urgency,
                "work_action": action,
                "detail": detail,
                "status": row.get("repair_status"),
                "grade": row.get("runtime_source_grade"),
                "price": None,
                "score": None,
                "strategy": None,
                "side": None,
                "bucket": None,
                "blockers": row.get("sample_blockers") or [],
                "money_allowed_by_this_report": False,
            }
        )

    # Always keep the named forward targets visible even if the pre detector is
    # temporarily missing them, because these are the current proof candidates.
    signal_by_icao = by_icao({"rows": signal_rows})
    for icao in sorted(TARGET_FORWARD_ICAOS | set(signal_by_icao)):
        row = signal_by_icao.get(icao) or pre_map.get(icao) or forward_map.get(icao)
        if not row:
            out_rows.append(
                {
                    "layer": "signal",
                    "icao": icao,
                    "city": None,
                    "urgency": "medium",
                    "work_action": "missing_current_pre_signal",
                    "detail": "target is not in the current pre-helicopter detector; keep quote/history collection running",
                    "status": "missing",
                    "grade": None,
                    "price": None,
                    "score": None,
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket": None,
                    "blockers": ["missing_current_pre_helicopter_signal"],
                    "money_allowed_by_this_report": False,
                }
            )
            continue
        action, urgency, detail = signal_action(row)
        out_rows.append(
            {
                "layer": "signal",
                "icao": icao,
                "city": row.get("city"),
                "urgency": urgency,
                "work_action": action,
                "detail": detail,
                "status": row.get("action") or row.get("verdict") or row.get("status"),
                "grade": row.get("source_grade"),
                "price": row.get("current_price") or row.get("pre_price"),
                "score": row.get("score") or row.get("pre_score"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket") or row.get("bucket_c"),
                "blockers": row.get("blockers") or [],
                "money_allowed_by_this_report": False,
            }
        )

    for row in p2_rows:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        action, urgency, detail = p2_source_validation_action(row)
        if not action:
            continue
        out_rows.append(
            {
                "layer": "source_validation",
                "icao": icao,
                "city": row.get("city"),
                "urgency": urgency,
                "work_action": action,
                "detail": detail,
                "status": row.get("operator_timing_state"),
                "grade": row.get("source_quality_grade"),
                "price": row.get("candidate_market_yes_price"),
                "score": row.get("repair_rank_score"),
                "strategy": None,
                "side": None,
                "bucket": row.get("candidate_bucket"),
                "blockers": row.get("gaps") or [],
                "source_quality_reason": row.get("source_quality_reason"),
                "source_conflict_flags": row.get("source_conflict_flags") or [],
                "stale_flags": row.get("stale_flags") or [],
                "next_truth_required": True,
                "money_allowed_by_this_report": False,
            }
        )

    urgency_order = {"high": 0, "medium": 1, "low": 2}
    layer_order = {"source": 0, "source_validation": 1, "signal": 2}
    out_rows.sort(key=lambda item: (urgency_order.get(str(item.get("urgency")), 9), layer_order.get(str(item.get("layer")), 9), str(item.get("icao"))))
    by_action = Counter(str(row.get("work_action")) for row in out_rows)
    by_layer = Counter(str(row.get("layer")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "source_forward_quality_workbench",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_layer": dict(by_layer),
            "by_action": dict(by_action),
            "high_urgency_rows": sum(1 for row in out_rows if row.get("urgency") == "high"),
            "source_targets": sorted(TARGET_SOURCE_TAILS),
            "forward_targets": sorted(TARGET_FORWARD_ICAOS),
            "p2_source_validation_targets": sorted(
                {
                    str(row.get("icao"))
                    for row in out_rows
                    if row.get("layer") == "source_validation"
                }
            ),
            "top_next": [
                {
                    "layer": row.get("layer"),
                    "icao": row.get("icao"),
                    "action": row.get("work_action"),
                    "detail": row.get("detail"),
                }
                for row in out_rows[:6]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "source_tail_json": str(SOURCE_TAIL_JSON),
            "source_drilldown_json": str(SOURCE_DRILLDOWN_JSON),
            "pre_json": str(PRE_JSON),
            "signal_json": str(SIGNAL_JSON),
            "forward_json": str(FORWARD_JSON),
            "p2_repair_json": str(P2_REPAIR_JSON),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source + Forward Quality Workbench",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By layer: `{summary.get('by_layer')}`",
        f"- By action: `{summary.get('by_action')}`",
        f"- High urgency: **{summary.get('high_urgency_rows')}**",
        "",
        "| Layer | Urgency | ICAO | City | Action | Price | Score | Blockers | Detail |",
        "|---|---|---:|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {layer} | {urgency} | `{icao}` | {city} | {action} | {price} | {score} | {blockers} | {detail} |".format(
                layer=row.get("layer"),
                urgency=row.get("urgency"),
                icao=row.get("icao"),
                city=row.get("city"),
                action=row.get("work_action"),
                price=row.get("price"),
                score=row.get("score"),
                blockers=blockers,
                detail=row.get("detail"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "layer",
    "urgency",
    "icao",
    "city",
    "work_action",
    "status",
    "grade",
    "price",
    "score",
    "strategy",
    "side",
    "bucket",
    "blockers",
    "detail",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
                writer.writerow(flat)


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, OUTPUT_CSV)


def run_source_forward_quality_workbench() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> None:
    payload = run_source_forward_quality_workbench()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
