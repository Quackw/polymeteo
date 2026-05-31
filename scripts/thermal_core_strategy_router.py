#!/usr/bin/env python3
"""Choose one thermal-core strategy per city.

Read-only. This is the city-level dispatcher above the individual strategy
classes: it decides which lane deserves attention now and explains why the
city is observe/paper/shadow/manual/live.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from forecast.herbie_risk_filter import risk_context_for  # noqa: E402
from scripts.thermal_core_live_corridor import safe_float  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_strategy_router.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_strategy_router.md"
HERBIE_RISK_JSON = ANALYSIS_DIR / "polymeteo_2_0_herbie_risk_filter.json"

STRATEGY_PRIORITY = {
    "post_peak_upper_NO": 100,
    "pre_peak_stall_upper_NO": 90,
    "printed_bucket_market_lag": 75,
    "yes_ladder_hot": 70,
    "confirmed_bucket_lag": 65,
    "fast_warm_breakout": 45,
}
DECISION_PRIORITY = {
    "pass_live_corridor": 1000,
    "pass_shadow_corridor": 700,
    "pass_touch_exit_corridor": 650,
    "near_miss": 500,
    "block": 0,
}
PERMISSION_BY_DECISION = {
    "pass_live_corridor": "live_candidate",
    "pass_shadow_corridor": "shadow",
    "pass_touch_exit_corridor": "paper_exit_watch",
    "near_miss": "paper_near_miss",
    "block": "blocked",
}
HERBIE_CONFIRM_BONUS = 35.0
HERBIE_AGAINST_PENALTY = 25.0
HERBIE_WATCH_PENALTY = 8.0


def side_bucket(row: Mapping[str, Any]) -> tuple[str, Optional[int]]:
    side = str(row.get("side") or "").strip().upper()
    bucket = safe_float(row.get("bucket_c"))
    if bucket is None:
        return side, None
    return side, int(bucket + 0.5)


def herbie_soft_context(row: Mapping[str, Any], *, risk_json: Path = HERBIE_RISK_JSON) -> Dict[str, Any]:
    """Attach soft Herbie context without adding execution blockers.

    Herbie is deliberately advisory here: it can nudge router priority and explain
    risk, but it must not override live-corridor gates or create a hard block.
    """

    side, bucket = side_bucket(row)
    risk = risk_context_for(
        str(row.get("icao") or ""),
        str(row.get("local_date") or ""),
        target_bucket=bucket,
        current_market_probability=row.get("fresh_price"),
        risk_json=risk_json,
    )
    if not isinstance(risk, Mapping) or not risk.get("available"):
        return {
            "status": "no_herbie_confirmation",
            "score_adjustment": 0.0,
            "hard_block": False,
            "action": None,
            "severity": None,
            "reason": "Herbie missing, stale, or not comparable to the live price",
        }

    action = str(risk.get("action") or "")
    severity = str(risk.get("severity") or "")
    reason = str(risk.get("short_reason") or "")
    if side == "NO" and action == "NO_candidate_shadow":
        status = "herbie_confirms"
        score_adjustment = HERBIE_CONFIRM_BONUS
    elif side == "YES" and action == "avoid_yes":
        status = "herbie_against"
        score_adjustment = -HERBIE_AGAINST_PENALTY
    elif side == "YES" and action == "NO_candidate_shadow":
        status = "herbie_against"
        score_adjustment = -HERBIE_AGAINST_PENALTY
    elif action == "watch_only":
        status = "herbie_watch_only"
        score_adjustment = -HERBIE_WATCH_PENALTY
    else:
        status = "herbie_observes"
        score_adjustment = 0.0
    return {
        "status": status,
        "score_adjustment": score_adjustment,
        "hard_block": False,
        "action": action,
        "severity": severity or None,
        "reason": reason or "Herbie risk layer attached as soft context",
        "bucket_c": risk.get("bucket_c"),
        "risk_score": risk.get("risk_score"),
        "model_disagreement_status": risk.get("model_disagreement_status"),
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


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def row_key(row: Mapping[str, Any]) -> tuple[str, str, float, str, str]:
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        float(safe_float(row.get("bucket_c"), 0.0) or 0.0),
        str(row.get("side") or "").strip().upper(),
        str(row.get("thermal_core_label") or "").strip(),
    )


def merge_rows(
    quote_rows: Sequence[Mapping[str, Any]],
    corridor_rows: Sequence[Mapping[str, Any]],
) -> list[Dict[str, Any]]:
    merged = {row_key(row): dict(row) for row in quote_rows if isinstance(row, Mapping)}
    for row in corridor_rows:
        if not isinstance(row, Mapping):
            continue
        key = row_key(row)
        base = merged.get(key, {})
        base.update(row)
        merged[key] = base
    return [row for row in merged.values() if row.get("icao") and row.get("thermal_core_label")]


def phase_from_row(row: Mapping[str, Any]) -> str:
    klass = str(row.get("thermal_core_class") or "").lower()
    label = str(row.get("thermal_core_label") or "")
    if "post_peak_stall" in klass or label == "post_peak_upper_NO":
        return "post_peak_stall"
    if label == "pre_peak_stall_upper_NO":
        return "pre_peak_stall"
    if label in {"printed_bucket_market_lag", "yes_ladder_hot", "confirmed_bucket_lag"}:
        return "bucket_repricing"
    if "fast_warm" in klass or label == "fast_warm_breakout":
        return "fast_warm"
    return "observe"


def permission_for(row: Mapping[str, Any]) -> str:
    decision = str(row.get("thermal_core_corridor_decision") or "block")
    if decision in PERMISSION_BY_DECISION:
        return PERMISSION_BY_DECISION[decision]
    if row.get("thermal_core_review_eligible"):
        return "manual_review"
    return "paper" if safe_float(row.get("fresh_price")) is not None else "observe"


def score_row(row: Mapping[str, Any]) -> float:
    label = str(row.get("thermal_core_label") or "")
    decision = str(row.get("thermal_core_corridor_decision") or "block")
    corridor_score = safe_float(row.get("thermal_core_corridor_score"), 0.0) or 0.0
    priority_score = safe_float(row.get("priority_score"), 0.0) or 0.0
    price = safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("fresh_price"), 1.0)) or 1.0
    review_bonus = 80.0 if row.get("thermal_core_review_eligible") else 0.0
    herbie_adjustment = safe_float(row.get("herbie_score_adjustment"), 0.0) or 0.0
    return (
        DECISION_PRIORITY.get(decision, 0)
        + STRATEGY_PRIORITY.get(label, 0)
        + corridor_score
        + priority_score / 10.0
        + review_bonus
        + herbie_adjustment
        - price
    )


def explain_choice(row: Mapping[str, Any]) -> str:
    label = str(row.get("thermal_core_label") or "unknown")
    phase = phase_from_row(row)
    decision = str(row.get("thermal_core_corridor_decision") or "block")
    price = safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("fresh_price")))
    if decision == "pass_live_corridor":
        return f"{phase}: {label} is the active live candidate at price {price:.3f}; Herbie={row.get('herbie_status')}"
    if decision == "pass_shadow_corridor":
        return f"{phase}: {label} is inside shadow corridor at price {price:.3f}; Herbie={row.get('herbie_status')}"
    if row.get("thermal_core_review_eligible"):
        return f"{phase}: {label} is review-eligible but not live-approved; Herbie={row.get('herbie_status')}"
    blockers = row.get("thermal_core_corridor_blockers") or []
    if blockers:
        return f"{phase}: {label} is blocked by {', '.join(str(item) for item in blockers[:3])}"
    return f"{phase}: {label} is the highest-priority observed setup"


def route_city(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    ranked = sorted((dict(row) for row in rows), key=score_row, reverse=True)
    selected = ranked[0]
    alternatives = ranked[1:4]
    permission = permission_for(selected)
    return {
        "icao": str(selected.get("icao") or "").upper(),
        "city": selected.get("city") or selected.get("icao"),
        "local_date": selected.get("local_date"),
        "phase": phase_from_row(selected),
        "selected_strategy": selected.get("thermal_core_label"),
        "selected_side": selected.get("side"),
        "selected_bucket_c": selected.get("bucket_c"),
        "selected_price": selected.get("thermal_core_corridor_price") or selected.get("fresh_price"),
        "permission": permission,
        "router_score": round(score_row(selected), 3),
        "corridor_decision": selected.get("thermal_core_corridor_decision") or "block",
        "corridor_blockers": selected.get("thermal_core_corridor_blockers") or [],
        "herbie_status": selected.get("herbie_status") or "no_herbie_confirmation",
        "herbie_action": selected.get("herbie_action"),
        "herbie_severity": selected.get("herbie_severity"),
        "herbie_score_adjustment": selected.get("herbie_score_adjustment") or 0.0,
        "herbie_reason": selected.get("herbie_reason"),
        "herbie_hard_block": bool(selected.get("herbie_hard_block")),
        "review_eligible": bool(selected.get("thermal_core_review_eligible")),
        "reason": explain_choice(selected),
        "alternatives": [
            {
                "strategy": row.get("thermal_core_label"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "permission": permission_for(row),
                "corridor_decision": row.get("thermal_core_corridor_decision") or "block",
                "herbie_status": row.get("herbie_status") or "no_herbie_confirmation",
                "herbie_score_adjustment": row.get("herbie_score_adjustment") or 0.0,
                "price": row.get("thermal_core_corridor_price") or row.get("fresh_price"),
                "score": round(score_row(row), 3),
            }
            for row in alternatives
        ],
    }


def build_payload(
    *,
    quote_json: Path = QUOTE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    generated_at_utc: Optional[str] = None,
    herbie_risk_json: Path = HERBIE_RISK_JSON,
) -> Dict[str, Any]:
    quote_payload = read_json(quote_json, {})
    corridor_payload = read_json(corridor_json, {})
    quote_rows = quote_payload.get("rows") if isinstance(quote_payload.get("rows"), list) else []
    corridor_rows = corridor_payload.get("rows") if isinstance(corridor_payload.get("rows"), list) else []
    rows = merge_rows(quote_rows, corridor_rows)
    for row in rows:
        ctx = herbie_soft_context(row, risk_json=herbie_risk_json)
        row["herbie_status"] = ctx.get("status")
        row["herbie_action"] = ctx.get("action")
        row["herbie_severity"] = ctx.get("severity")
        row["herbie_score_adjustment"] = ctx.get("score_adjustment", 0.0)
        row["herbie_reason"] = ctx.get("reason")
        row["herbie_hard_block"] = bool(ctx.get("hard_block"))
    by_city: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_city[str(row.get("icao") or "").upper()].append(row)
    routed = sorted((route_city(items) for items in by_city.values() if items), key=lambda row: str(row["icao"]))
    permissions = Counter(str(row.get("permission") or "unknown") for row in routed)
    strategies = Counter(str(row.get("selected_strategy") or "unknown") for row in routed)
    phases = Counter(str(row.get("phase") or "unknown") for row in routed)
    herbie_statuses = Counter(str(row.get("herbie_status") or "no_herbie_confirmation") for row in routed)
    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_strategy_router",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "live_flags_changed": False,
        "source_paths": {
            "quote_enricher": str(quote_json),
            "live_corridor": str(corridor_json),
            "herbie_risk_filter": str(herbie_risk_json),
        },
        "summary": {
            "cities": len(routed),
            "input_rows": len(rows),
            "by_permission": dict(permissions),
            "by_selected_strategy": dict(strategies),
            "by_phase": dict(phases),
            "live_candidates": permissions.get("live_candidate", 0),
            "shadow": permissions.get("shadow", 0),
            "manual_review": permissions.get("manual_review", 0),
            "blocked": permissions.get("blocked", 0),
            "by_herbie_status": dict(herbie_statuses),
            "herbie_confirmed": herbie_statuses.get("herbie_confirms", 0),
            "herbie_against": herbie_statuses.get("herbie_against", 0),
            "no_herbie_confirmation": herbie_statuses.get("no_herbie_confirmation", 0),
        },
        "rows": routed,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Strategy Router",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only city strategy router**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- By permission: `{summary.get('by_permission')}`",
        f"- By selected strategy: `{summary.get('by_selected_strategy')}`",
        f"- By Herbie status: `{summary.get('by_herbie_status')}`",
        "",
        "| Permission | City | Strategy | Side | Bucket | Price | Herbie | Reason |",
        "|---|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('permission')} | {row.get('city')} / `{row.get('icao')}` | "
            f"{row.get('selected_strategy')} | {row.get('selected_side')} | "
            f"{row.get('selected_bucket_c')} | {row.get('selected_price')} | "
            f"{row.get('herbie_status')} | {row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_strategy_router(
    *,
    quote_json: Path = QUOTE_JSON,
    corridor_json: Path = CORRIDOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_payload(quote_json=quote_json, corridor_json=corridor_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_strategy_router()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_strategy_router "
        f"cities={summary.get('cities')} "
        f"live={summary.get('live_candidates')} "
        f"shadow={summary.get('shadow')} "
        f"manual_review={summary.get('manual_review')} "
        f"blocked={summary.get('blocked')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
