#!/usr/bin/env python3
"""Audit upper-NO loss/flat rows and define the stable live-candidate layer.

Read-only. This report reconciles the operator's loss-flat concern with the
current evidence artifacts, shows which strict gates exclude bad rows, and
keeps the output scoped to the upper-NO micro-live branch.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ENTRY_QUALITY_JSON = ANALYSIS_DIR / "thermal_core_upper_no_entry_quality_audit.json"
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
LIVE_READINESS_JSON = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_live_readiness_audit.json"
EXECUTOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_loss_flat_layer_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_loss_flat_layer_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_loss_flat_layer_audit.csv"

TARGET_LABEL = "post_peak_upper_NO"
STRICT_CAP = 0.08
FRESH_QUOTE_MAX_AGE_MIN = 120.0
OPERATOR_REFERENCED_ROWS = 9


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


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def payload_rows(payload: Any) -> list[Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def loss_rows(entry_quality_payload: Mapping[str, Any], exit_payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    explicit = entry_quality_payload.get("loss_rows")
    if isinstance(explicit, list):
        return [row for row in explicit if isinstance(row, Mapping)]
    rows = []
    for row in payload_rows(exit_payload):
        if safe_float(row.get("paper_pnl_usd")) <= 0:
            rows.append(row)
    return rows


def row_price(row: Mapping[str, Any]) -> float:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def row_label(row: Mapping[str, Any]) -> str:
    return str(row.get("label") or row.get("thermal_core_label") or "")


def strict_exclusion_reasons(row: Mapping[str, Any]) -> list[str]:
    reasons: list[str] = []
    label = row_label(row)
    if label != TARGET_LABEL:
        reasons.append(f"label_not_target:{label or 'missing'}")
    price = row_price(row)
    if price > STRICT_CAP:
        reasons.append(f"entry_above_cap:{price:.3f}>{STRICT_CAP:.2f}")
    age = safe_float(row.get("quote_snapshot_age_min"), -1.0)
    if age < 0:
        reasons.append("quote_age_missing")
    elif age > FRESH_QUOTE_MAX_AGE_MIN:
        reasons.append(f"quote_not_fresh:{age:.2f}>{FRESH_QUOTE_MAX_AGE_MIN:.0f}")
    for reason in row.get("exclusion_reasons") or []:
        if str(reason) not in reasons:
            reasons.append(str(reason))
    return reasons


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    closed = len(rows)
    wins = sum(1 for row in rows if safe_float(row.get("paper_pnl_usd")) > 0)
    losses = sum(1 for row in rows if safe_float(row.get("paper_pnl_usd")) <= 0)
    by_label = Counter(row_label(row) or "unknown" for row in rows)
    by_band = Counter(str(row.get("price_band") or "unknown") for row in rows)
    by_icao = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    return {
        "rows": len(rows),
        "closed": closed,
        "wins": wins,
        "losses_or_flat": losses,
        "win_rate_closed": round(wins / closed, 4) if closed else None,
        "by_label": dict(sorted(by_label.items())),
        "by_price_band": dict(sorted(by_band.items())),
        "by_icao": dict(sorted(by_icao.items())),
    }


def stable_layer_rows(entry_quality_payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = []
    for row in entry_quality_payload.get("diagnostic_rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row_label(row) != TARGET_LABEL:
            continue
        if row.get("micro_live_eligible") is not True:
            continue
        if row_price(row) > STRICT_CAP:
            continue
        if safe_float(row.get("quote_snapshot_age_min"), 999999.0) > FRESH_QUOTE_MAX_AGE_MIN:
            continue
        rows.append(row)
    return rows


def current_blocked_rows(executor_payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = []
    for row in payload_rows(executor_payload):
        if row_label(row) != TARGET_LABEL:
            continue
        if str(row.get("early_executor_decision") or "") == "blocked":
            rows.append(row)
    return rows


def loss_row_output(row: Mapping[str, Any]) -> Dict[str, Any]:
    reasons = strict_exclusion_reasons(row)
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "label": row_label(row),
        "entry_price": row_price(row),
        "price_band": row.get("price_band"),
        "exit_status": row.get("exit_status"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "quote_snapshot_age_min": safe_float(row.get("quote_snapshot_age_min"), -1.0),
        "strict_excluded": bool(reasons),
        "strict_exclusion_reasons": reasons,
    }


def build_payload(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    live_readiness_json: Path = LIVE_READINESS_JSON,
    executor_json: Path = EXECUTOR_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    entry_quality = read_json(entry_quality_json, {})
    exit_payload = read_json(exit_monitor_json, {})
    live_readiness = read_json(live_readiness_json, {})
    executor = read_json(executor_json, {})
    losses = loss_rows(entry_quality, exit_payload)
    loss_outputs = [loss_row_output(row) for row in losses]
    stable_rows = stable_layer_rows(entry_quality)
    blocked_current = current_blocked_rows(executor)
    live_summary = live_readiness.get("summary") if isinstance(live_readiness.get("summary"), Mapping) else {}
    strict_excluded_count = sum(1 for row in loss_outputs if row["strict_excluded"])
    stable_summary = summarize(stable_rows)
    stable_losses = int(stable_summary.get("losses_or_flat") or 0)
    stable_closed = int(stable_summary.get("closed") or 0)
    verdict = (
        "stable_layer_identified_not_live_ready"
        if stable_losses == 0 and stable_closed > 0
        else "stable_layer_not_identified"
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_loss_flat_layer_audit",
        "read_only": True,
        "real_money_enabled": False,
        "micro_live_enabled": False,
        "target_label": TARGET_LABEL,
        "operator_referenced_rows": OPERATOR_REFERENCED_ROWS,
        "observed_counts": {
            "entry_quality_loss_rows": len(losses),
            "exit_monitor_losses_or_flat": (exit_payload.get("summary") or {}).get("losses_or_flat"),
            "live_readiness_losses": live_summary.get("losses"),
            "live_readiness_current_corridor_candidates": live_summary.get("current_corridor_candidates"),
            "executor_blocked_current_post_peak_rows": len(blocked_current),
        },
        "count_reconciliation": (
            "current artifacts show 5 entry/exit loss-flat rows and 6 live-readiness losses; "
            "the referenced 9 matches current corridor candidates / blocked rows, not loss-flat rows"
        ),
        "strict_policy": {
            "label": TARGET_LABEL,
            "side": "NO",
            "entry_no_price_max": STRICT_CAP,
            "quote_age_max_min": FRESH_QUOTE_MAX_AGE_MIN,
            "manual_review_only": True,
            "auto_live_allowed": False,
        },
        "loss_flat_summary": summarize(losses),
        "loss_flat_rows": loss_outputs,
        "strict_exclusion_summary": {
            "loss_flat_rows": len(loss_outputs),
            "strict_excluded": strict_excluded_count,
            "strict_survivors": len(loss_outputs) - strict_excluded_count,
            "by_reason": dict(
                sorted(
                    Counter(reason.split(":", 1)[0] for row in loss_outputs for reason in row["strict_exclusion_reasons"]).items()
                )
            ),
        },
        "stable_live_candidate_layer": {
            "name": "post_peak_upper_NO_cap0.08_fresh_strict",
            "verdict": verdict,
            "summary": stable_summary,
            "allowed_icaos": sorted({str(row.get("icao") or "").upper() for row in stable_rows if row.get("icao")}),
            "rules": [
                "label == post_peak_upper_NO",
                "side == NO",
                "entry NO <= 0.08",
                "quote age <= 120m",
                "micro_live_eligible == true in entry quality audit",
                "manual review only; no auto-live",
            ],
        },
        "current_blocked_post_peak_rows": [
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city") or row.get("icao"),
                "local_date": row.get("local_date"),
                "candidate_no_price": row.get("candidate_no_price") or row.get("candidate_side_price") or row.get("price"),
                "blockers": list(row.get("early_executor_blockers") or []),
            }
            for row in blocked_current
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    observed = payload.get("observed_counts") if isinstance(payload.get("observed_counts"), Mapping) else {}
    excl = payload.get("strict_exclusion_summary") if isinstance(payload.get("strict_exclusion_summary"), Mapping) else {}
    stable = payload.get("stable_live_candidate_layer") if isinstance(payload.get("stable_live_candidate_layer"), Mapping) else {}
    stable_summary = stable.get("summary") if isinstance(stable.get("summary"), Mapping) else {}
    lines = [
        "# Upper NO Loss/Flat Layer Audit",
        "",
        "Read-only audit. No live flags, no orders.",
        "",
        "## Count Reconciliation",
        "",
        f"- Operator referenced rows: **{payload.get('operator_referenced_rows')}**",
        f"- Entry-quality loss/flat rows observed: **{observed.get('entry_quality_loss_rows')}**",
        f"- Exit monitor losses/flat: **{observed.get('exit_monitor_losses_or_flat')}**",
        f"- Live-readiness losses: **{observed.get('live_readiness_losses')}**",
        f"- Current corridor candidates: **{observed.get('live_readiness_current_corridor_candidates')}**",
        f"- Note: {payload.get('count_reconciliation')}",
        "",
        "## Strict Exclusion",
        "",
        f"- Loss/flat rows: **{excl.get('loss_flat_rows')}**",
        f"- Strict excluded: **{excl.get('strict_excluded')}**",
        f"- Strict survivors: **{excl.get('strict_survivors')}**",
        f"- Reasons: `{excl.get('by_reason')}`",
        "",
        "## Stable Live-Candidate Layer",
        "",
        f"- Name: **{stable.get('name')}**",
        f"- Verdict: **{stable.get('verdict')}**",
        f"- Closed / wins / loss-flat: **{stable_summary.get('closed')} / {stable_summary.get('wins')} / {stable_summary.get('losses_or_flat')}**",
        f"- Win rate: **{stable_summary.get('win_rate_closed')}**",
        f"- ICAOs: `{stable.get('allowed_icaos')}`",
        "",
        "## Loss/Flat Rows",
        "",
        "| icao | label | entry | band | pnl | strict excluded | reasons |",
        "| --- | --- | ---: | --- | ---: | --- | --- |",
    ]
    for row in payload.get("loss_flat_rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('label')} | {row.get('entry_price')} | {row.get('price_band')} | "
            f"{row.get('paper_pnl_usd')} | {row.get('strict_excluded')} | {', '.join(row.get('strict_exclusion_reasons') or [])} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "label",
        "entry_price",
        "price_band",
        "exit_status",
        "paper_pnl_usd",
        "quote_snapshot_age_min",
        "strict_excluded",
        "strict_exclusion_reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["strict_exclusion_reasons"] = ",".join(str(item) for item in row.get("strict_exclusion_reasons") or [])
            writer.writerow(output)


def run_thermal_core_upper_no_loss_flat_layer_audit(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    live_readiness_json: Path = LIVE_READINESS_JSON,
    executor_json: Path = EXECUTOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        entry_quality_json=entry_quality_json,
        exit_monitor_json=exit_monitor_json,
        live_readiness_json=live_readiness_json,
        executor_json=executor_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("loss_flat_rows") if isinstance(payload.get("loss_flat_rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_loss_flat_layer_audit()
    observed = payload["observed_counts"]
    strict = payload["strict_exclusion_summary"]
    stable = payload["stable_live_candidate_layer"]["summary"]
    print(
        "thermal_core_upper_no_loss_flat_layer_audit "
        f"loss_flat={observed['entry_quality_loss_rows']} "
        f"strict_excluded={strict['strict_excluded']} "
        f"stable={stable['wins']}/{stable['losses_or_flat']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
