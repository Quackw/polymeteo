#!/usr/bin/env python3
"""Track focused source-repair and forward-clean targets across cycles.

Read-only. This report adds memory to the quality workbench. It watches the
current target set:

- source repair: FACT, RPLL, SBGR, KBKF;
- forward-clean proof: RKSI, RCSS, RKPK.
- P2 source-validation proof: current repair-ready rows from the workbench.

The output explains what changed since the last cycle and which target is
closest to becoming useful. It never enables live, changes limits, or places
orders.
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
WORKBENCH_JSON = ANALYSIS_DIR / "source_forward_quality_workbench.json"
OUTPUT_JSON = ANALYSIS_DIR / "source_forward_target_tracker.json"
OUTPUT_MD = ANALYSIS_DIR / "source_forward_target_tracker.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_forward_target_tracker.csv"
STATE_JSON = ANALYSIS_DIR / "source_forward_target_tracker_state.json"
JOURNAL_JSONL = ANALYSIS_DIR / "source_forward_target_tracker.jsonl"

SOURCE_TARGETS = {"FACT", "RPLL", "SBGR", "KBKF"}
FORWARD_TARGETS = {"RKSI", "RCSS", "RKPK"}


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


def as_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [item for item in str(value).replace(";", "|").split("|") if item]


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def target_key(row: Mapping[str, Any]) -> str:
    return f"{row.get('layer')}|{str(row.get('icao') or '').upper()}"


def target_score(row: Mapping[str, Any]) -> int:
    """Higher means closer to a useful quality state."""
    layer = str(row.get("layer") or "")
    action = str(row.get("work_action") or "")
    blockers = as_list(row.get("blockers"))
    price = safe_float(row.get("price"))
    if layer == "source":
        if action == "source_ready_review":
            return 95
        if action == "collect_clean_samples":
            return 75
        if action == "repair_runtime_grade":
            return 40
        if action == "resolve_hard_conflict":
            return 25
        return 50
    if layer == "source_validation":
        if action == "validate_source_advisory_against_next_truth":
            if str(row.get("urgency") or "") == "high":
                return 82
            return 58
        return 45
    if action == "forward_clean":
        return 100
    if action == "wait_lift_confirmation":
        return 78
    if action == "wait_ladder_shape":
        if price is not None and price >= 0.01:
            return 70
        return 62
    if action == "repair_source_before_forward":
        return 35
    if action == "missing_current_pre_signal":
        return 20
    if action in {"price_too_high", "after_fact_learning"}:
        return 10
    return max(30, 60 - len(blockers) * 5)


def next_milestone(row: Mapping[str, Any]) -> str:
    action = str(row.get("work_action") or "")
    blockers = as_list(row.get("blockers"))
    if action == "resolve_hard_conflict":
        return "hard conflict must become advisory/absent; then collect clean samples"
    if action == "repair_runtime_grade":
        return "runtime grade must become A/B and stale/weak flags must disappear"
    if action == "collect_clean_samples":
        return str(row.get("detail") or "continue clean samples")
    if action == "wait_ladder_shape":
        return "need local neighbor ladder plus first lift above entry floor"
    if action == "wait_lift_confirmation":
        return "need price lift confirmation while still inside entry band"
    if action == "repair_source_before_forward":
        return "source/city layer must clear before this signal can count"
    if action == "validate_source_advisory_against_next_truth":
        return "next truth must confirm or reject the source advisory before promotion"
    if action == "forward_clean":
        return "eligible for paper-live rehearsal review; still no auto-money permission"
    if blockers:
        return "; ".join(blockers[:3])
    return str(row.get("detail") or "continue tracking")


def build_payload(
    *,
    workbench_json: Path = WORKBENCH_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    workbench_rows = rows(read_json(workbench_json))
    previous = read_json(state_json)
    previous_rows = previous.get("by_target") if isinstance(previous.get("by_target"), Mapping) else {}

    out_rows: list[dict[str, Any]] = []
    next_state: dict[str, Any] = {}
    for row in workbench_rows:
        icao = str(row.get("icao") or "").upper()
        layer = str(row.get("layer") or "")
        if not (
            (layer == "source" and icao)
            or (layer == "signal" and icao in FORWARD_TARGETS)
            or (layer == "source_validation" and icao)
        ):
            continue
        key = target_key(row)
        score = target_score(row)
        price = safe_float(row.get("price"))
        blockers = as_list(row.get("blockers"))
        prev = previous_rows.get(key) if isinstance(previous_rows.get(key), Mapping) else {}
        prev_score = safe_float(prev.get("quality_score"), 0.0) or 0.0
        prev_price = safe_float(prev.get("price"))
        prev_blockers = set(as_list(prev.get("blockers")))
        blocker_set = set(blockers)
        changes = []
        if score != prev_score:
            changes.append(f"score:{int(prev_score)}->{score}")
        if price is not None and prev_price is not None and abs(price - prev_price) >= 0.005:
            changes.append(f"price:{prev_price:.4f}->{price:.4f}")
        removed = sorted(prev_blockers - blocker_set)
        added = sorted(blocker_set - prev_blockers)
        if removed:
            changes.append("removed_blockers:" + ",".join(removed[:3]))
        if added:
            changes.append("added_blockers:" + ",".join(added[:3]))
        out = {
            "target_key": key,
            "layer": row.get("layer"),
            "icao": icao,
            "city": row.get("city"),
            "urgency": row.get("urgency"),
            "work_action": row.get("work_action"),
            "quality_score": score,
            "score_delta": score - int(prev_score),
            "price": price,
            "previous_price": prev_price,
            "score": row.get("score"),
            "strategy": row.get("strategy"),
            "side": row.get("side"),
            "bucket": row.get("bucket"),
            "blockers": blockers,
            "changes": changes,
            "next_milestone": next_milestone(row),
            "money_allowed_by_this_report": False,
        }
        out_rows.append(out)
        next_state[key] = {
            "quality_score": score,
            "price": price,
            "blockers": blockers,
            "work_action": row.get("work_action"),
            "last_seen_at_utc": generated,
        }

    # Keep a placeholder if a target drops out of the workbench entirely.
    present_keys = {(str(row.get("layer")), str(row.get("icao"))) for row in out_rows}
    missing_source = {("source", icao) for icao in SOURCE_TARGETS} - present_keys
    missing_signal = {("signal", icao) for icao in FORWARD_TARGETS} - present_keys
    for layer, icao in sorted(missing_source | missing_signal):
        key = f"{layer}|{icao}"
        missing_source_target = layer == "source"
        action = "source_target_clear_or_idle" if missing_source_target else "missing_from_workbench"
        blockers = [
            "source_target_not_currently_in_workbench"
            if missing_source_target
            else "missing_from_source_forward_quality_workbench"
        ]
        prev = previous_rows.get(key) if isinstance(previous_rows.get(key), Mapping) else {}
        prev_action = str(prev.get("work_action") or "")
        prev_blockers = set(as_list(prev.get("blockers")))
        blocker_set = set(blockers)
        changes = []
        if prev_action != action:
            changes.append(action)
        removed = sorted(prev_blockers - blocker_set)
        added = sorted(blocker_set - prev_blockers)
        if removed:
            changes.append("removed_blockers:" + ",".join(removed[:3]))
        if added:
            changes.append("added_blockers:" + ",".join(added[:3]))
        out_rows.append(
            {
                "target_key": key,
                "layer": layer,
                "icao": icao,
                "city": None,
                "urgency": "medium",
                "work_action": action,
                "quality_score": 0,
                "score_delta": 0,
                "price": None,
                "previous_price": safe_float(prev.get("price")) if isinstance(prev, Mapping) else None,
                "score": None,
                "strategy": "printed_bucket_market_lag_v2" if layer == "signal" else None,
                "side": "YES" if layer == "signal" else None,
                "bucket": None,
                "blockers": blockers,
                "changes": changes,
                "next_milestone": (
                    "no current source repair row; keep watching the workbench"
                    if missing_source_target
                    else "restore target row in workbench"
                ),
                "money_allowed_by_this_report": False,
            }
        )
        next_state[key] = {
            "quality_score": 0,
            "price": None,
            "blockers": blockers,
            "work_action": action,
            "last_seen_at_utc": generated,
        }

    out_rows.sort(key=lambda item: (-int(item.get("quality_score") or 0), str(item.get("layer")), str(item.get("icao"))))
    by_layer = Counter(str(row.get("layer")) for row in out_rows)
    by_action = Counter(str(row.get("work_action")) for row in out_rows)
    changed = [row for row in out_rows if row.get("changes")]
    forward_clean = [row for row in out_rows if row.get("work_action") == "forward_clean"]
    source_validation = [row for row in out_rows if row.get("layer") == "source_validation"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "source_forward_target_tracker",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_layer": dict(by_layer),
            "by_action": dict(by_action),
            "changed_rows": len(changed),
            "forward_clean_targets": [row.get("icao") for row in forward_clean],
            "source_validation_targets": sorted(str(row.get("icao")) for row in source_validation if row.get("icao")),
            "top_targets": [
                {
                    "icao": row.get("icao"),
                    "layer": row.get("layer"),
                    "action": row.get("work_action"),
                    "quality_score": row.get("quality_score"),
                    "price": row.get("price"),
                    "changes": row.get("changes"),
                }
                for row in out_rows[:5]
            ],
        },
        "rows": out_rows,
        "state": {"by_target": next_state},
        "source_paths": {
            "workbench_json": str(workbench_json),
            "state_json": str(state_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Source + Forward Target Tracker",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only target tracker**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Changed rows: **{summary.get('changed_rows')}**",
        f"- By layer: `{summary.get('by_layer')}`",
        f"- Forward-clean targets: `{summary.get('forward_clean_targets')}`",
        f"- Source-validation targets: `{summary.get('source_validation_targets')}`",
        f"- By action: `{summary.get('by_action')}`",
        "",
        "| Layer | ICAO | Action | Quality | Price | Changes | Next milestone |",
        "|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        changes = ", ".join(str(item) for item in row.get("changes") or []) or "—"
        lines.append(
            "| {layer} | `{icao}` | {action} | {quality} | {price} | {changes} | {milestone} |".format(
                layer=row.get("layer"),
                icao=row.get("icao"),
                action=row.get("work_action"),
                quality=row.get("quality_score"),
                price=row.get("price"),
                changes=changes,
                milestone=row.get("next_milestone"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "layer",
    "icao",
    "city",
    "urgency",
    "work_action",
    "quality_score",
    "score_delta",
    "price",
    "previous_price",
    "score",
    "strategy",
    "side",
    "bucket",
    "blockers",
    "changes",
    "next_milestone",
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
                flat["changes"] = ";".join(str(item) for item in row.get("changes") or [])
                writer.writerow(flat)


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, OUTPUT_CSV)
    STATE_JSON.write_text(json.dumps(payload.get("state", {}), ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with JOURNAL_JSONL.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"generated_at_utc": payload.get("generated_at_utc"), "summary": payload.get("summary")}, ensure_ascii=False, sort_keys=True) + "\n")


def run_source_forward_target_tracker() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> None:
    payload = run_source_forward_target_tracker()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
