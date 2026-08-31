#!/usr/bin/env python3
"""Rank quote-enriched thermal-core candidates for operator review.

Read-only. Produces a tiny, explainable promotion queue; it does not enable
live and does not place orders.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from trading.project_trade_tickets import safe_float  # noqa: E402


INPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_quote_enricher.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_review.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "thermal_core_live_review.md"
MAX_REVIEW_ROWS = 5
FAST_WARM_TOUCH_EXIT_MIN_PRICE = 0.25
FAST_WARM_TOUCH_EXIT_MAX_HOLD_MINUTES = 45
YES_LADDER_HOT_EXIT_MIN_PRICE = 0.75
YES_LADDER_HOT_MAX_HOLD_MINUTES = 60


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


def review_score(row: Mapping[str, Any]) -> float:
    score = safe_float(row.get("priority_score")) or 0.0
    price = safe_float(row.get("fresh_price")) or safe_float(row.get("price")) or 1.0
    if str(row.get("thermal_core_label") or "") == "post_peak_upper_NO":
        score += 20.0
    if str(row.get("thermal_core_label") or "") == "pre_peak_stall_upper_NO":
        score += 12.0
    if str(row.get("thermal_core_label") or "") == "fast_warm_breakout" and str(row.get("side") or "").upper() == "YES":
        score += 12.0
    if str(row.get("thermal_core_label") or "") == "yes_ladder_hot" and str(row.get("side") or "").upper() == "YES":
        score += 18.0
    if str(row.get("thermal_core_label") or "") == "printed_bucket_market_lag" and str(row.get("side") or "").upper() == "YES":
        score += 22.0
    if row.get("thermal_core_review_eligible"):
        score += 25.0
    if 0.01 <= price <= 0.12:
        score += 10.0
    elif price > 0.55:
        score -= 25.0
    return round(score, 3)


def review_verdict(row: Mapping[str, Any]) -> tuple[str, str]:
    if not row.get("thermal_core_review_eligible"):
        return "shadow_only", str(row.get("thermal_core_review_reason") or row.get("scanner_block_reason") or "not_review_eligible")
    side = str(row.get("side") or "").upper()
    label = str(row.get("thermal_core_label") or "")
    if side == "YES" and label == "fast_warm_breakout":
        if not row.get("yes_token_id") or not row.get("no_token_id"):
            return "shadow_only", "missing token ids"
        return "touch_exit_review", "fast warm YES can be reviewed only as touch/scalp with mandatory exit"
    if side == "YES" and label == "confirmed_bucket_lag":
        if not row.get("yes_token_id") or not row.get("no_token_id"):
            return "shadow_only", "missing token ids"
        return "confirmed_lag_review", "printed bucket lag: review for strict live corridor"
    if side == "YES" and label == "printed_bucket_market_lag":
        if not row.get("yes_token_id") or not row.get("no_token_id"):
            return "shadow_only", "missing token ids"
        return "printed_bucket_market_lag_review", "printed bucket market lag: shadow/paper only until exit proof"
    if side == "YES" and label == "yes_ladder_hot":
        if not row.get("yes_token_id") or not row.get("no_token_id"):
            return "shadow_only", "missing token ids"
        return "yes_ladder_hot_review", "touched bucket YES ladder: shadow/paper only until exit proof"
    if side != "NO":
        return "shadow_only", "YES remains shadow until closeout proof"
    if label == "pre_peak_stall_upper_NO":
        price = safe_float(row.get("fresh_price"))
        if price is None or price < 0.01 or price > 0.55:
            return "shadow_only", f"fresh pre-peak NO price outside review range: {price}"
        if not row.get("yes_token_id") or not row.get("no_token_id"):
            return "shadow_only", "missing token ids"
        return "pre_peak_stall_review", "early stall upper NO: shadow review before live promotion"
    if label != "post_peak_upper_NO":
        return "shadow_only", "only post_peak_upper_NO can enter first live review"
    price = safe_float(row.get("fresh_price"))
    if price is None or price < 0.01 or price > 0.55:
        return "shadow_only", f"fresh NO price outside review range: {price}"
    if not row.get("yes_token_id") or not row.get("no_token_id"):
        return "shadow_only", "missing token ids"
    return "operator_review", "candidate can be manually reviewed for micro-live promotion"


def build_review_rows(rows: Sequence[Mapping[str, Any]], *, max_rows: int = MAX_REVIEW_ROWS) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        verdict, reason = review_verdict(row)
        item = dict(row)
        item["thermal_core_live_review_verdict"] = verdict
        item["thermal_core_live_review_reason"] = reason
        item["thermal_core_live_review_score"] = review_score(row)
        if verdict == "touch_exit_review":
            entry_price = safe_float(item.get("fresh_price")) or safe_float(item.get("price"))
            item["fast_warm_touch_exit_rule"] = {
                "entry_side": "YES",
                "entry_bucket_c": item.get("bucket_c"),
                "max_entry_price": 0.12,
                "actual_entry_price": entry_price,
                "exit_on_bucket_touch": True,
                "exit_on_yes_price_gte": FAST_WARM_TOUCH_EXIT_MIN_PRICE,
                "exit_on_price_multiple_gte": 3.0,
                "max_hold_minutes": FAST_WARM_TOUCH_EXIT_MAX_HOLD_MINUTES,
                "stop_if_post_peak_or_stall": True,
                "never_hold_to_settlement": True,
            }
        if verdict == "yes_ladder_hot_review":
            entry_price = safe_float(item.get("fresh_price")) or safe_float(item.get("price"))
            item["yes_ladder_hot_exit_rule"] = {
                "entry_side": "YES",
                "entry_bucket_c": item.get("bucket_c"),
                "max_entry_price": 0.55,
                "actual_entry_price": entry_price,
                "exit_on_yes_price_gte": YES_LADDER_HOT_EXIT_MIN_PRICE,
                "exit_on_price_multiple_gte": 2.0,
                "max_hold_minutes": YES_LADDER_HOT_MAX_HOLD_MINUTES,
                "stop_if_source_conflict_or_bucket_reversal": True,
                "never_auto_live_before_exit_proof": True,
            }
        item["scanner_live_eligible"] = False
        item["scanner_block_reason"] = (
            "awaiting_operator_live_promotion"
            if verdict == "operator_review"
            else "awaiting_touch_exit_executor"
            if verdict == "touch_exit_review"
            else "awaiting_yes_ladder_exit_proof"
            if verdict == "yes_ladder_hot_review"
            else reason
        )
        item["source"] = "thermal_core_live_review"
        output.append(item)
    output.sort(key=lambda item: -float(item.get("thermal_core_live_review_score") or 0.0))
    return output[:max_rows]


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    verdicts = sorted({str(row.get("thermal_core_live_review_verdict") or "unknown") for row in rows})
    return {
        "rows": len(rows),
        "operator_review": sum(1 for row in rows if row.get("thermal_core_live_review_verdict") == "operator_review"),
        "pre_peak_stall_review": sum(
            1 for row in rows if row.get("thermal_core_live_review_verdict") == "pre_peak_stall_review"
        ),
        "confirmed_lag_review": sum(
            1 for row in rows if row.get("thermal_core_live_review_verdict") == "confirmed_lag_review"
        ),
        "touch_exit_review": sum(1 for row in rows if row.get("thermal_core_live_review_verdict") == "touch_exit_review"),
        "yes_ladder_hot_review": sum(
            1 for row in rows if row.get("thermal_core_live_review_verdict") == "yes_ladder_hot_review"
        ),
        "by_verdict": {
            verdict: sum(1 for row in rows if row.get("thermal_core_live_review_verdict") == verdict)
            for verdict in verdicts
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Thermal Core Live Review",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **operator review only**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- Operator-review candidates: **{payload.get('summary', {}).get('operator_review')}**",
        f"- Pre-peak stall review candidates: **{payload.get('summary', {}).get('pre_peak_stall_review')}**",
        f"- Confirmed-lag review candidates: **{payload.get('summary', {}).get('confirmed_lag_review')}**",
        f"- Touch-exit review candidates: **{payload.get('summary', {}).get('touch_exit_review')}**",
        f"- YES ladder-hot review candidates: **{payload.get('summary', {}).get('yes_ladder_hot_review')}**",
        "",
        "| Verdict | Score | Class | Side | City | Bucket | Fresh price | Reason |",
        "|---|---:|---|---|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('thermal_core_live_review_verdict')} | {row.get('thermal_core_live_review_score')} | "
            f"{row.get('thermal_core_label')} | {row.get('side')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} | {row.get('fresh_price')} | {row.get('thermal_core_live_review_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(*, input_json: Path = INPUT_JSON, max_rows: int = MAX_REVIEW_ROWS) -> Dict[str, Any]:
    payload = read_json(input_json, {})
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    review_rows = build_review_rows(rows, max_rows=max_rows)
    return {
        "generated_at_utc": payload.get("generated_at_utc"),
        "mode": "thermal_core_live_review",
        "schema_version": 1,
        "source_paths": {
            "thermal_core_quote_enricher": str(input_json),
        },
        "summary": summarize(review_rows),
        "rows": review_rows,
    }


def run_thermal_core_live_review(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    max_rows: int = MAX_REVIEW_ROWS,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, max_rows=max_rows)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_thermal_core_live_review()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_live_review "
        f"rows={summary.get('rows')} "
        f"operator_review={summary.get('operator_review')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
