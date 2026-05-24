#!/usr/bin/env python3
"""Explain why thermal-core candidates did not become live orders.

Read-only operator report: no orders, no live flag edits.  This turns the
low-level corridor blockers into a short action map: earlier entry, review path,
mechanics, closeout, or keep shadow.
"""

from __future__ import annotations

import csv
import json
import math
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
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
EARLY_ENTRY_JSON = ANALYSIS_DIR / "thermal_core_early_entry_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_blocker_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_blocker_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_blocker_audit.csv"

POST_PEAK_NO_LIVE_CAP = 0.22
A_PLUS_POST_PEAK_NO_LIVE_CAP = 0.30
NEAR_MISS_NO_CAP = 0.35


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


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def side_price(row: Mapping[str, Any]) -> Optional[float]:
    side = str(row.get("side") or "").strip().upper()
    if side == "NO":
        return safe_float(
            row.get("thermal_core_corridor_price"),
            safe_float(row.get("fresh_no_price"), safe_float(row.get("no_price"), safe_float(row.get("price")))),
        )
    if side == "YES":
        return safe_float(
            row.get("thermal_core_corridor_price"),
            safe_float(row.get("fresh_yes_price"), safe_float(row.get("yes_probability"), safe_float(row.get("price")))),
        )
    return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("price")))


def blocker_group(row: Mapping[str, Any]) -> str:
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").strip().upper()
    decision = str(row.get("thermal_core_corridor_decision") or "")
    timing = str(row.get("opportunity_timing") or "")
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]

    if decision == "pass_live_corridor":
        return "live_ready"
    if any(item.startswith("missing_side_token_id") for item in blockers):
        return "mechanics_missing_token"
    if any(item.startswith("missing_side_price") or item.startswith("quote_not_ok") for item in blockers):
        return "mechanics_missing_quote"
    if any("source_conflict" in item for item in blockers):
        return "source_conflict"
    if any(item.startswith("actual_temp_stale_for_live") for item in blockers):
        return "stale_actual_temperature"
    if timing == "missed_repricing_too_late" or any(item.startswith("price_below_tick") for item in blockers):
        return "missed_repricing_too_late"
    if any(
        item.startswith(("no_price_above_live_cap", "pre_peak_no_price_above_shadow_cap"))
        for item in blockers
    ):
        return "no_price_too_expensive"
    if any(item.startswith("review_verdict_not_operator_review") for item in blockers):
        return "review_path_shadow"
    if any(item.startswith("score_below_live_floor") for item in blockers):
        return "score_too_low"
    if label == "fast_warm_breakout":
        return "fast_warm_touch_exit_not_live"
    if label == "yes_ladder_hot":
        return "yes_ladder_hot_shadow_not_live"
    if label == "printed_bucket_market_lag":
        return "printed_bucket_market_lag_shadow_not_live"
    if label == "pre_peak_stall_upper_NO":
        return "pre_peak_stall_shadow_not_live"
    if label == "confirmed_bucket_lag":
        return "confirmed_lag_shadow_not_live"
    if label == "wrong_bucket_NO_watch":
        return "wrong_bucket_watch_not_live"
    if side not in {"YES", "NO"}:
        return "not_trade_side"
    return "other_blocker"


def action_for_group(group: str) -> str:
    return {
        "live_ready": "allow_live_micro",
        "mechanics_missing_token": "fix_market_topology",
        "mechanics_missing_quote": "fix_quote_path",
        "source_conflict": "block_until_sources_agree",
        "stale_actual_temperature": "fix_source_freshness",
        "missed_repricing_too_late": "learn_earlier_entry",
        "no_price_too_expensive": "create_pre_peak_stall_detector",
        "review_path_shadow": "promote_review_path_if_closeout_supports",
        "score_too_low": "keep_shadow_until_stronger",
        "fast_warm_touch_exit_not_live": "build_touch_exit_before_live",
        "yes_ladder_hot_shadow_not_live": "build_yes_ladder_exit_before_live",
        "printed_bucket_market_lag_shadow_not_live": "build_printed_bucket_exit_before_live",
        "pre_peak_stall_shadow_not_live": "collect_pre_peak_stall_closeout",
        "confirmed_lag_shadow_not_live": "collect_closeout_before_live",
        "wrong_bucket_watch_not_live": "collect_more_shadow",
        "not_trade_side": "ignore_for_live",
    }.get(group, "inspect_manually")


def urgency_for(row: Mapping[str, Any], group: str, price: Optional[float]) -> str:
    label = str(row.get("thermal_core_label") or "")
    side = str(row.get("side") or "").strip().upper()
    if group == "live_ready":
        return "now"
    if label == "post_peak_upper_NO" and side == "NO":
        if group == "no_price_too_expensive" and price is not None and price <= NEAR_MISS_NO_CAP:
            return "near_miss"
        if group in {"review_path_shadow", "score_too_low"} and price is not None and price <= NEAR_MISS_NO_CAP:
            return "near_miss"
        if group in {"mechanics_missing_token", "mechanics_missing_quote", "stale_actual_temperature"}:
            return "urgent_fix"
    if label == "pre_peak_stall_upper_NO" and side == "NO":
        if group in {"mechanics_missing_token", "mechanics_missing_quote", "stale_actual_temperature"}:
            return "urgent_fix"
        if group == "no_price_too_expensive" and price is not None and price <= 0.55:
            return "near_miss"
    if group == "missed_repricing_too_late":
        return "tomorrow_earlier"
    if group in {
        "fast_warm_touch_exit_not_live",
        "yes_ladder_hot_shadow_not_live",
        "printed_bucket_market_lag_shadow_not_live",
        "confirmed_lag_shadow_not_live",
        "pre_peak_stall_shadow_not_live",
    }:
        return "shadow"
    return "normal"


def audit_rows(corridor_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    for row in corridor_rows:
        if not isinstance(row, Mapping):
            continue
        price = side_price(row)
        group = blocker_group(row)
        action = action_for_group(group)
        urgency = urgency_for(row, group, price)
        rows.append(
            {
                "city": row.get("city"),
                "icao": str(row.get("icao") or "").upper(),
                "local_date": row.get("local_date"),
                "thermal_core_label": row.get("thermal_core_label"),
                "side": str(row.get("side") or "").strip().upper(),
                "bucket_c": row.get("bucket_c"),
                "price": price,
                "live_cap": (
                    row.get("thermal_core_live_price_cap")
                    if row.get("thermal_core_label") == "post_peak_upper_NO"
                    else None
                )
                or (POST_PEAK_NO_LIVE_CAP if row.get("thermal_core_label") == "post_peak_upper_NO" else None),
                "live_cap_tier": row.get("thermal_core_live_price_cap_tier"),
                "score": row.get("thermal_core_corridor_score") or row.get("thermal_core_live_review_score"),
                "opportunity_timing": row.get("opportunity_timing"),
                "corridor_decision": row.get("thermal_core_corridor_decision"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "blocker_group": group,
                "operator_action": action,
                "urgency": urgency,
                "blockers": [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])],
                "reason": row.get("thermal_core_corridor_reason"),
                "polymarket_url": row.get("polymarket_url"),
                "fresh_yes_price": row.get("fresh_yes_price"),
                "fresh_no_price": row.get("fresh_no_price"),
                "candidate_side_price": row.get("candidate_side_price"),
                "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
                "quote_status": row.get("quote_status"),
                "quote_error": row.get("quote_error"),
                "token_bridge_status": row.get("token_bridge_status"),
                "token_bridge_error": row.get("token_bridge_error"),
            }
        )
    rank = {
        "now": 0,
        "urgent_fix": 1,
        "near_miss": 2,
        "tomorrow_earlier": 3,
        "normal": 4,
        "shadow": 5,
    }
    rows.sort(
        key=lambda item: (
            rank.get(str(item.get("urgency")), 9),
            str(item.get("blocker_group") or ""),
            float(item.get("price") if item.get("price") is not None else 99.0),
            -float(item.get("score") or 0.0),
        )
    )
    return rows


def summarize(rows: Sequence[Mapping[str, Any]], corridor_summary: Mapping[str, Any]) -> dict[str, Any]:
    groups = Counter(str(row.get("blocker_group") or "unknown") for row in rows)
    actions = Counter(str(row.get("operator_action") or "unknown") for row in rows)
    urgency = Counter(str(row.get("urgency") or "unknown") for row in rows)
    labels = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    post_peak_rows = [
        row for row in rows
        if row.get("thermal_core_label") == "post_peak_upper_NO" and row.get("side") == "NO"
    ]
    pre_peak_rows = [
        row for row in rows
        if row.get("thermal_core_label") == "pre_peak_stall_upper_NO" and row.get("side") == "NO"
    ]
    near_miss = [row for row in rows if row.get("urgency") == "near_miss"]
    return {
        "rows": len(rows),
        "live_pass": groups.get("live_ready", 0),
        "near_miss": len(near_miss),
        "post_peak_upper_no_rows": len(post_peak_rows),
        "pre_peak_stall_upper_no_rows": len(pre_peak_rows),
        "pre_peak_stall_shadow_rows": groups.get("pre_peak_stall_shadow_not_live", 0),
        "too_expensive_post_peak_no": sum(1 for row in post_peak_rows if row.get("blocker_group") == "no_price_too_expensive"),
        "review_path_blocks": groups.get("review_path_shadow", 0),
        "mechanics_blocks": sum(groups.get(name, 0) for name in ("mechanics_missing_token", "mechanics_missing_quote")),
        "source_freshness_blocks": groups.get("stale_actual_temperature", 0) + groups.get("source_conflict", 0),
        "missed_repricing_too_late": groups.get("missed_repricing_too_late", 0),
        "by_blocker_group": dict(groups),
        "by_operator_action": dict(actions),
        "by_urgency": dict(urgency),
        "by_label": dict(labels),
        "corridor_summary": dict(corridor_summary),
        "next_focus": next_focus(groups, near_miss),
    }


def next_focus(groups: Counter[str], near_miss: Sequence[Mapping[str, Any]]) -> list[str]:
    focus: list[str] = []
    if groups.get("live_ready", 0):
        focus.append("execute only pass_live_corridor rows through micro-live guard")
    if near_miss:
        focus.append("inspect near_miss rows: they are closest to live and should drive threshold/review fixes")
    if groups.get("no_price_too_expensive", 0):
        focus.append("build pre_peak_stall_upper_NO so we see post-peak NO before price runs away")
    if groups.get("review_path_shadow", 0):
        focus.append("fix review promotion path only after closeout supports the class")
    if groups.get("missed_repricing_too_late", 0):
        focus.append("increase quote refresh/early alerting; do not loosen live gate after repricing")
    if groups.get("fast_warm_touch_exit_not_live", 0):
        focus.append("keep fast_warm in shadow until touch-exit sell/convert mechanics exist")
    if groups.get("yes_ladder_hot_shadow_not_live", 0):
        focus.append("track YES_ladder_hot repricing exits; promote only after target/stop proof")
    if groups.get("printed_bucket_market_lag_shadow_not_live", 0):
        focus.append("track printed_bucket_market_lag exits from operator lessons; this is the next YES-LP promotion class")
    if groups.get("pre_peak_stall_shadow_not_live", 0):
        focus.append("track pre_peak_stall_upper_NO closeouts; this is the candidate class for earlier live entries")
    if not focus:
        focus.append("collect more thermal-core rows; no actionable blocker concentration yet")
    return focus[:5]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Blocker Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only operator blocker audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Live pass: **{summary.get('live_pass')}**",
        f"- Near miss: **{summary.get('near_miss')}**",
        f"- Post-peak upper NO rows: **{summary.get('post_peak_upper_no_rows')}**",
        f"- Pre-peak stall upper NO rows: **{summary.get('pre_peak_stall_upper_no_rows')}**",
        f"- Too expensive post-peak NO: **{summary.get('too_expensive_post_peak_no')}**",
        f"- Review path blocks: **{summary.get('review_path_blocks')}**",
        f"- Mechanics blocks: **{summary.get('mechanics_blocks')}**",
        f"- Source/freshness blocks: **{summary.get('source_freshness_blocks')}**",
        f"- Missed repricing too late: **{summary.get('missed_repricing_too_late')}**",
        "",
        "## Next Focus",
        "",
    ]
    for item in summary.get("next_focus") or []:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Rows",
            "",
            "| Urgency | Blocker group | Action | Class | Side | City | Bucket | Price | Score | Reason |",
            "|---|---|---|---|---|---|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            "| {urgency} | {group} | {action} | {label} | {side} | {city}/{icao} | {bucket} | {price} | {score} | {reason} |".format(
                urgency=row.get("urgency"),
                group=row.get("blocker_group"),
                action=row.get("operator_action"),
                label=row.get("thermal_core_label"),
                side=row.get("side"),
                city=row.get("city"),
                icao=row.get("icao"),
                bucket=row.get("bucket_c"),
                price=row.get("price"),
                score=row.get("score"),
                reason=row.get("reason"),
            )
        )
    if not payload.get("rows"):
        lines.append("| normal | none | collect_more | - | - | - | - | - | - | No thermal-core rows |")
    lines.extend(
        [
            "",
            "## Rule",
            "",
            "- Live is allowed only for `live_ready` rows.",
            "- `no_price_too_expensive` means the answer is earlier detection, not looser caps.",
            "- `fast_warm_touch_exit_not_live` stays shadow until there is an exit mechanic.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "urgency",
        "blocker_group",
        "operator_action",
        "thermal_core_label",
        "side",
        "city",
        "icao",
        "local_date",
        "bucket_c",
        "price",
        "live_cap",
        "score",
        "opportunity_timing",
        "corridor_decision",
        "corridor_permission",
        "reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) for field in fields})


def build_payload(
    *,
    corridor_json: Path = CORRIDOR_JSON,
    early_entry_json: Path = EARLY_ENTRY_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    corridor = read_json(corridor_json, {})
    early_entry = read_json(early_entry_json, {})
    corridor_rows = corridor.get("rows") if isinstance(corridor.get("rows"), list) else []
    rows = audit_rows(corridor_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_blocker_audit_read_only",
        "source_paths": {
            "thermal_core_live_corridor": str(corridor_json),
            "thermal_core_early_entry_audit": str(early_entry_json),
        },
        "summary": summarize(
            rows,
            corridor.get("summary") if isinstance(corridor.get("summary"), Mapping) else {},
        ),
        "early_entry_summary": (
            early_entry.get("summary") if isinstance(early_entry.get("summary"), Mapping) else {}
        ),
        "rows": rows,
    }


def run_thermal_core_blocker_audit(
    *,
    corridor_json: Path = CORRIDOR_JSON,
    early_entry_json: Path = EARLY_ENTRY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_entry_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_blocker_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_blocker_audit "
        f"rows={summary.get('rows')} "
        f"live_pass={summary.get('live_pass')} "
        f"near_miss={summary.get('near_miss')} "
        f"too_expensive={summary.get('too_expensive_post_peak_no')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
