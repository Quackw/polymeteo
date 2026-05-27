#!/usr/bin/env python3
"""Classify why thermal-core trades did not pass into actionable buckets.

Read-only operator report.  It does not place orders, change live flags, or
loosen gates.  The goal is to separate blockers into product lanes:
technical fixes, protections to keep, evidence-based softening candidates,
and market/wait conditions.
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
LIVE_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
MICRO_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_micro_live_corridor.json"
STRICT_READINESS_JSON = ANALYSIS_DIR / "post_peak_upper_NO_strict_readiness.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_trade_blocker_action_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_trade_blocker_action_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_trade_blocker_action_audit.csv"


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


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def first_present(row: Mapping[str, Any], names: Sequence[str]) -> Any:
    for name in names:
        value = row.get(name)
        if value not in (None, ""):
            return value
    return None


def blockers_from(row: Mapping[str, Any]) -> list[str]:
    for key in ("thermal_core_corridor_blockers", "corridor_blockers", "blockers", "hard_blockers"):
        value = row.get(key)
        if isinstance(value, list):
            return [str(item) for item in value]
        if isinstance(value, str) and value.strip():
            return [item.strip() for item in value.replace("|", ",").split(",") if item.strip()]
    return []


def label_from(row: Mapping[str, Any]) -> str:
    return str(first_present(row, ("thermal_core_label", "label", "class_or_strategy")) or "unknown")


def price_from(row: Mapping[str, Any]) -> float | None:
    return safe_float(
        first_present(
            row,
            (
                "thermal_core_corridor_price",
                "candidate_no_price",
                "candidate_side_price",
                "fresh_no_price",
                "fresh_yes_price",
                "price",
            ),
        )
    )


def issue_from_blocker(blocker: str) -> tuple[str, str, str, str]:
    """Return issue type, action lane, policy lane, suggested action."""
    text = str(blocker)
    if text.startswith(
        ("missing_side_token_id", "missing_side_price", "missing_fresh_side_price", "quote_not_ok", "quote_unavailable")
    ):
        return (
            "market_mechanics",
            "fix_technical",
            "technical_fix",
            "repair quote/token bridge so clean candidates can reach the corridor",
        )
    if text.startswith(("actual_temp_stale_for_live", "source_audit_actual_bucket_not_scanned")):
        return (
            "freshness_or_bucket_scan",
            "fix_technical",
            "technical_fix",
            "improve fresh actual bucket/source scan coverage",
        )
    if "source_conflict" in text or text.startswith("city_passport_degraded"):
        return (
            "source_conflict",
            "keep_protection",
            "protective_gate",
            "keep blocked until sources agree or city repair proves the source",
        )
    if text.startswith(("model_spread_too_wide", "model_spread_unavailable")):
        return (
            "model_disagreement",
            "keep_protection",
            "protective_gate",
            "keep the block; later test a post-peak-only softer rule with closed evidence",
        )
    if text.startswith(
        (
            "active_window_too_early",
            "active_window_too_late",
            "post_peak_too_early_local",
            "post_peak_stall_not_confirmed",
            "post_peak_peak_time_missing",
            "post_peak_stall_too_short",
        )
    ):
        return (
            "time_or_phase",
            "keep_protection",
            "core_gate",
            "do not remove; tune city windows only after false-block evidence",
        )
    if text.startswith(("no_price_above_live_cap", "candidate_no_above_early_cap", "pre_peak_no_price_above_shadow_cap")):
        return (
            "price_too_expensive",
            "wait_market",
            "market_condition",
            "do not chase; use near-deal watch or earlier detector",
        )
    if text.startswith("price_below_tick"):
        return (
            "price_too_late_or_unfillable",
            "wait_market",
            "execution_condition",
            "treat as missed/unfillable; collect earlier-entry evidence",
        )
    if text.startswith("review_verdict_not_"):
        return (
            "review_path_missing",
            "soften_after_evidence",
            "promotion_gap",
            "promote this review path only after closeout proof supports it",
        )
    if text.startswith(("score_below_", "confirmed_lag_", "printed_bucket_", "yes_ladder_hot_", "warm60_below_")):
        return (
            "strategy_quality_gap",
            "soften_after_evidence",
            "promotion_gap",
            "keep shadow until the strategy-specific proof improves",
        )
    return (
        "other",
        "inspect_manually",
        "unknown",
        "inspect manually before changing any gate",
    )


def rows_from_report(payload: Mapping[str, Any], *, report_name: str) -> list[dict[str, Any]]:
    source_rows = payload.get("rows")
    if not isinstance(source_rows, list):
        source_rows = payload.get("current_rows")
    if not isinstance(source_rows, list):
        return []

    output: list[dict[str, Any]] = []
    for row in source_rows:
        if not isinstance(row, Mapping):
            continue
        blockers = blockers_from(row)
        if not blockers:
            continue
        for blocker in blockers:
            issue, action_lane, policy_lane, suggested_action = issue_from_blocker(blocker)
            output.append(
                {
                    "report": report_name,
                    "icao": str(row.get("icao") or "").upper(),
                    "city": row.get("city"),
                    "local_date": row.get("local_date"),
                    "label": label_from(row),
                    "side": str(row.get("side") or "").upper(),
                    "bucket_c": row.get("bucket_c"),
                    "price": price_from(row),
                    "issue": issue,
                    "action_lane": action_lane,
                    "policy_lane": policy_lane,
                    "blocker": blocker,
                    "suggested_action": suggested_action,
                }
            )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    lanes = Counter(str(row.get("action_lane") or "unknown") for row in rows)
    issues = Counter(str(row.get("issue") or "unknown") for row in rows)
    labels = Counter(str(row.get("label") or "unknown") for row in rows)
    reports = Counter(str(row.get("report") or "unknown") for row in rows)
    post_peak = [row for row in rows if row.get("label") == "post_peak_upper_NO"]
    technical_post_peak = [row for row in post_peak if row.get("action_lane") == "fix_technical"]
    model_post_peak = [row for row in post_peak if row.get("issue") == "model_disagreement"]
    return {
        "rows": len(rows),
        "by_action_lane": dict(lanes),
        "by_issue": dict(issues),
        "by_label": dict(labels),
        "by_report": dict(reports),
        "post_peak_upper_no_blocker_rows": len(post_peak),
        "post_peak_upper_no_technical_blockers": len(technical_post_peak),
        "post_peak_upper_no_model_disagreement_blockers": len(model_post_peak),
        "next_actions": next_actions(lanes, issues, labels),
    }


def next_actions(lanes: Counter[str], issues: Counter[str], labels: Counter[str]) -> list[str]:
    actions: list[str] = []
    if lanes.get("fix_technical"):
        actions.append("Fix quote/token/source freshness first; these are real product plumbing losses.")
    if issues.get("price_too_expensive") or issues.get("price_too_late_or_unfillable"):
        actions.append("Do not loosen price caps; add/keep near-deal and earlier-entry collection.")
    if issues.get("time_or_phase"):
        actions.append("Keep time/phase gates; tune city windows only from false-block evidence.")
    if issues.get("model_disagreement"):
        actions.append("Keep model-spread protection; research softer post-peak-only rule separately.")
    if labels.get("confirmed_bucket_lag") or labels.get("yes_ladder_hot") or labels.get("printed_bucket_market_lag"):
        actions.append("Keep non-post-peak strategies shadow until exit/closeout proof is stronger.")
    return actions[:6] or ["No blocker actions found."]


def build_payload(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    micro_corridor_json: Path = MICRO_CORRIDOR_JSON,
    strict_readiness_json: Path = STRICT_READINESS_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    live = read_json(live_corridor_json, {})
    micro = read_json(micro_corridor_json, {})
    strict = read_json(strict_readiness_json, {})
    rows = [
        *rows_from_report(live, report_name="live_corridor"),
        *rows_from_report(micro, report_name="upper_no_micro_live_corridor"),
        *rows_from_report(strict, report_name="post_peak_strict_readiness"),
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_trade_blocker_action_audit",
        "read_only": True,
        "source_paths": {
            "thermal_core_live_corridor": str(live_corridor_json),
            "thermal_core_upper_no_micro_live_corridor": str(micro_corridor_json),
            "post_peak_upper_NO_strict_readiness": str(strict_readiness_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "report",
        "action_lane",
        "issue",
        "policy_lane",
        "icao",
        "city",
        "local_date",
        "label",
        "side",
        "bucket_c",
        "price",
        "blocker",
        "suggested_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Trade Blocker Action Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only. No orders, no live flags, no gate loosening.",
        "",
        "## Summary",
        "",
        f"- By action lane: `{summary.get('by_action_lane')}`",
        f"- By issue: `{summary.get('by_issue')}`",
        f"- By label: `{summary.get('by_label')}`",
        f"- Post-peak Upper NO blocker rows: **{summary.get('post_peak_upper_no_blocker_rows')}**",
        f"- Post-peak technical blockers: **{summary.get('post_peak_upper_no_technical_blockers')}**",
        f"- Post-peak model disagreement blockers: **{summary.get('post_peak_upper_no_model_disagreement_blockers')}**",
        "",
        "## Next Actions",
        "",
    ]
    for action in summary.get("next_actions") or []:
        lines.append(f"- {action}")
    lines.extend(
        [
            "",
            "## Rows",
            "",
            "| Lane | Issue | Report | City | Class | Side | Price | Blocker | Action |",
            "|---|---|---|---|---|---|---:|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('action_lane')} | {row.get('issue')} | {row.get('report')} | "
            f"{row.get('city') or row.get('icao')} | {row.get('label')} | {row.get('side')} | "
            f"{'' if row.get('price') is None else row.get('price')} | `{row.get('blocker')}` | "
            f"{row.get('suggested_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_trade_blocker_action_audit(
    *,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    micro_corridor_json: Path = MICRO_CORRIDOR_JSON,
    strict_readiness_json: Path = STRICT_READINESS_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        live_corridor_json=live_corridor_json,
        micro_corridor_json=micro_corridor_json,
        strict_readiness_json=strict_readiness_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_thermal_core_trade_blocker_action_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_trade_blocker_action_audit "
        f"rows={summary.get('rows')} "
        f"lanes={summary.get('by_action_lane')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
