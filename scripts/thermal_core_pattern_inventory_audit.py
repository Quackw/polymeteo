#!/usr/bin/env python3
"""Inventory thermal-core pattern evidence and promotion readiness.

Read-only scoreboard for the operator.  It answers: how many patterns do we
track, which ones fired today, how many paper exits are closed, and what still
blocks micro-live review.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402


REPORT_DIR = BASE_DIR / "reports" / "analysis"
CANDIDATE_JSON = REPORT_DIR / "thermal_core_candidate_generator.json"
PRINTED_EXECUTOR_JSON = REPORT_DIR / "thermal_core_printed_bucket_early_executor.json"
PRINTED_EXIT_JSON = REPORT_DIR / "thermal_core_printed_bucket_early_exit_monitor.json"
UPPER_NO_EXECUTOR_JSON = REPORT_DIR / "thermal_core_upper_no_early_executor.json"
UPPER_NO_EXIT_JSON = REPORT_DIR / "thermal_core_upper_no_early_exit_monitor.json"
YES_LP_EXIT_JSON = REPORT_DIR / "thermal_core_yes_lp_exit_monitor.json"
PRE_PEAK_PROMOTION_JSON = REPORT_DIR / "thermal_core_pre_peak_stall_promotion_audit.json"
PAPER_CLOSEOUT_JSON = REPORT_DIR / "thermal_core_paper_order_closeout.json"
PROMOTION_JSON = REPORT_DIR / "thermal_core_strategy_promotion_audit.json"
NEAR_DEAL_JSON = REPORT_DIR / "thermal_core_near_deal_watch.json"
OUTPUT_JSON = REPORT_DIR / "thermal_core_pattern_inventory_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_pattern_inventory_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_pattern_inventory_audit.csv"

MIN_CLOSED_FOR_REVIEW = 8

PATTERNS = [
    {
        "pattern": "printed_bucket_market_lag_early",
        "family": "YES market lag",
        "candidate_labels": {"printed_bucket_market_lag"},
        "executor": "printed",
        "exit": "printed",
        "promotion_class": "printed_bucket_market_lag_early",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "upper_bucket_NO_lag_early",
        "family": "NO market lag",
        "candidate_labels": {"post_peak_upper_NO", "pre_peak_stall_upper_NO"},
        "executor": "upper_no",
        "exit": "upper_no",
        "promotion_class": "upper_bucket_NO_lag_early",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "pre_peak_stall_upper_NO",
        "family": "NO before reprice",
        "candidate_labels": {"pre_peak_stall_upper_NO"},
        "promotion_class": "pre_peak_stall_upper_NO",
        "live_stage": "paper_collecting",
        "has_early_executor": True,
    },
    {
        "pattern": "yes_ladder_hot",
        "family": "YES ladder",
        "candidate_labels": {"yes_ladder_hot"},
        "yes_lp_strategy": "yes_lp_ladder_hot_repricing",
        "promotion_class": "yes_ladder_hot",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "confirmed_bucket_lag",
        "family": "YES repricing",
        "candidate_labels": {"confirmed_bucket_lag"},
        "yes_lp_strategy": "yes_lp_confirmed_bucket_repricing",
        "promotion_class": "confirmed_bucket_lag",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "printed_bucket_market_lag_yes_lp",
        "family": "YES market lag",
        "candidate_labels": {"printed_bucket_market_lag"},
        "yes_lp_strategy": "yes_lp_printed_bucket_market_lag_repricing",
        "promotion_class": "printed_bucket_market_lag",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "fast_warm_breakout_touch",
        "family": "YES touch",
        "candidate_labels": {"fast_warm_breakout"},
        "yes_lp_strategy": "yes_lp_touch_repricing",
        "promotion_class": "fast_warm_breakout_touch",
        "live_stage": "shadow_exit_proof",
    },
    {
        "pattern": "US_range_bucket_lag",
        "family": "US range bucket",
        "candidate_labels": {"printed_bucket_market_lag", "post_peak_upper_NO", "pre_peak_stall_upper_NO", "yes_ladder_hot"},
        "promotion_class": None,
        "live_stage": "mining",
        "us_range_only": True,
    },
]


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


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def summary(payload: Any) -> Mapping[str, Any]:
    if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping):
        return payload["summary"]
    return {}


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def safe_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def label(row: Mapping[str, Any]) -> str:
    return str(row.get("thermal_core_label") or "")


def is_us_range(row: Mapping[str, Any]) -> bool:
    icao = str(row.get("icao") or "").upper()
    if not icao.startswith("K"):
        return False
    display = " ".join(
        str(row.get(key) or "")
        for key in ("thermal_core_bucket_display", "candidate_contract_label", "bucket_display", "market_unit", "bucket_unit")
    )
    return "F" in display or "°F" in display or "-" in display or "higher" in display.lower()


def promotion_by_class(promotion_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("class") or ""): row for row in rows(promotion_payload)}


def yes_lp_stats(yes_rows: Sequence[Mapping[str, Any]], strategy: str) -> dict[str, Any]:
    selected = [row for row in yes_rows if str(row.get("strategy") or "") == strategy]
    closed = [row for row in selected if row.get("is_closed")]
    wins = [row for row in closed if safe_float(row.get("paper_pnl_usd")) > 0]
    losses = [row for row in closed if safe_float(row.get("paper_pnl_usd")) <= 0]
    pending = len(selected) - len(closed)
    return {
        "paper_entries": len(selected),
        "closed": len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": pending,
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd")) for row in closed), 4),
        "city_count": len({str(row.get("icao") or "").upper() for row in selected if row.get("icao")}),
        "missing_quotes": sum(
            1
            for row in selected
            if str(row.get("exit_status") or "") in {"pending_quote_missing", "pending_timeout_quote_missing"}
        ),
    }


def executor_stats(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    return {
        "executor_candidates": safe_int(s.get("candidates_seen")),
        "executor_actionable": safe_int(s.get("actionable_shadow")),
        "executor_new_orders": safe_int(s.get("early_orders_new")),
        "executor_alerts_sent": safe_int(s.get("alerts_sent")),
    }


def exit_stats(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    return {
        "paper_entries": safe_int(s.get("early_orders")),
        "closed": safe_int(s.get("closed")),
        "wins": safe_int(s.get("wins")),
        "losses_or_flat": safe_int(s.get("losses_or_flat")),
        "pending": safe_int(s.get("pending")),
        "win_rate_closed": s.get("win_rate_closed"),
        "paper_pnl_usd": safe_float(s.get("paper_pnl_usd")),
        "city_count": safe_int(s.get("city_count")),
        "missing_quotes": safe_int(s.get("missing_quote_rows")),
    }


def pre_peak_stats(payload: Mapping[str, Any]) -> dict[str, Any]:
    s = summary(payload)
    return {
        "paper_entries": safe_int(s.get("rows")),
        "closed": safe_int(s.get("closed")),
        "wins": safe_int(s.get("wins")),
        "losses_or_flat": safe_int(s.get("losses")),
        "pending": safe_int(s.get("pending")),
        "win_rate_closed": s.get("win_rate"),
        "paper_pnl_usd": s.get("paper_pnl_usd"),
        "city_count": safe_int(s.get("city_count")),
        "missing_quotes": None,
    }


def missing_to_review(row: Mapping[str, Any]) -> int:
    closed = safe_int(row.get("closed"))
    return max(0, MIN_CLOSED_FOR_REVIEW - closed)


def row_status(row: Mapping[str, Any]) -> str:
    if row.get("promotion_verdict") == "eligible_for_operator_live_review":
        return "ready_for_operator_review"
    if row.get("promotion_verdict") == "keep_shadow":
        return "keep_shadow"
    if row.get("promotion_verdict") == "collect_quote_coverage":
        return "needs_quote_coverage"
    if (
        safe_int(row.get("closed")) > 0
        and safe_int(row.get("wins")) > safe_int(row.get("losses_or_flat"))
        and safe_float(row.get("paper_pnl_usd")) > 0
    ):
        return "promising_collect_more"
    if safe_int(row.get("executor_actionable")) > 0:
        return "active_collect_exits"
    if safe_int(row.get("detected_candidates")) > 0:
        return "detected_watch"
    return "quiet"


def build_payload(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    printed_executor_json: Path = PRINTED_EXECUTOR_JSON,
    printed_exit_json: Path = PRINTED_EXIT_JSON,
    upper_no_executor_json: Path = UPPER_NO_EXECUTOR_JSON,
    upper_no_exit_json: Path = UPPER_NO_EXIT_JSON,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    pre_peak_promotion_json: Path = PRE_PEAK_PROMOTION_JSON,
    promotion_json: Path = PROMOTION_JSON,
    near_deal_json: Path = NEAR_DEAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    candidate_payload = read_json(candidate_json, {})
    candidate_rows = rows(candidate_payload)
    printed_executor = read_json(printed_executor_json, {})
    printed_exit = read_json(printed_exit_json, {})
    upper_executor = read_json(upper_no_executor_json, {})
    upper_exit = read_json(upper_no_exit_json, {})
    yes_exit = read_json(yes_lp_exit_json, {})
    pre_peak = read_json(pre_peak_promotion_json, {})
    promotion = read_json(promotion_json, {})
    near_deal = read_json(near_deal_json, {})
    promotions = promotion_by_class(promotion if isinstance(promotion, Mapping) else {})
    yes_rows = rows(yes_exit)
    near_rows = rows(near_deal)

    output_rows: list[dict[str, Any]] = []
    for spec in PATTERNS:
        labels = set(spec.get("candidate_labels") or set())
        selected_candidates = [row for row in candidate_rows if label(row) in labels]
        if spec.get("us_range_only"):
            selected_candidates = [row for row in selected_candidates if is_us_range(row)]
        row: dict[str, Any] = {
            "pattern": spec["pattern"],
            "family": spec["family"],
            "live_stage": spec["live_stage"],
            "detected_candidates": len(selected_candidates),
            "candidate_cities": len({str(item.get("icao") or "").upper() for item in selected_candidates if item.get("icao")}),
            "near_deal_cards": sum(
                1
                for item in near_rows
                if str(item.get("thermal_core_label") or item.get("label") or "") in labels
                or str(item.get("card_type") or "").startswith(str(spec["pattern"]).split("_early")[0])
            ),
            "has_early_executor": bool(spec.get("has_early_executor")) or spec.get("executor") in {"printed", "upper_no"},
            "has_exit_monitor": spec.get("exit") in {"printed", "upper_no"} or bool(spec.get("yes_lp_strategy")),
        }
        if spec.get("executor") == "printed":
            row.update(executor_stats(printed_executor if isinstance(printed_executor, Mapping) else {}))
        elif spec.get("executor") == "upper_no":
            row.update(executor_stats(upper_executor if isinstance(upper_executor, Mapping) else {}))
        else:
            row.update({"executor_candidates": 0, "executor_actionable": 0, "executor_new_orders": 0, "executor_alerts_sent": 0})

        if spec.get("exit") == "printed":
            row.update(exit_stats(printed_exit if isinstance(printed_exit, Mapping) else {}))
        elif spec.get("exit") == "upper_no":
            row.update(exit_stats(upper_exit if isinstance(upper_exit, Mapping) else {}))
        elif spec.get("yes_lp_strategy"):
            row.update(yes_lp_stats(yes_rows, str(spec["yes_lp_strategy"])))
        elif spec["pattern"] == "pre_peak_stall_upper_NO":
            row.update(pre_peak_stats(pre_peak if isinstance(pre_peak, Mapping) else {}))
        else:
            row.update(
                {
                    "paper_entries": 0,
                    "closed": 0,
                    "wins": 0,
                    "losses_or_flat": 0,
                    "pending": 0,
                    "win_rate_closed": None,
                    "paper_pnl_usd": None,
                    "city_count": 0,
                    "missing_quotes": None,
                }
            )

        promotion_row = promotions.get(str(spec.get("promotion_class") or ""))
        row["promotion_verdict"] = promotion_row.get("promotion_verdict") if promotion_row else "not_in_promotion_audit"
        row["promotion_reason"] = promotion_row.get("promotion_reason") if promotion_row else "mining-only or not wired to promotion"
        row["missing_closed_to_review"] = missing_to_review(row)
        row["status"] = row_status(row)
        output_rows.append(row)

    verdict_counts = Counter(str(row.get("promotion_verdict") or "unknown") for row in output_rows)
    status_counts = Counter(str(row.get("status") or "unknown") for row in output_rows)
    active_rows = [row for row in output_rows if safe_int(row.get("detected_candidates")) > 0 or safe_int(row.get("paper_entries")) > 0]
    promising = sorted(
        [row for row in output_rows if row.get("status") in {"promising_collect_more", "ready_for_operator_review"}],
        key=lambda item: (
            -safe_int(item.get("wins")),
            -safe_float(item.get("paper_pnl_usd")),
            safe_int(item.get("missing_closed_to_review")),
        ),
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_pattern_inventory_read_only",
        "read_only": True,
        "source_paths": {
            "thermal_core_candidate_generator": str(candidate_json),
            "thermal_core_printed_bucket_early_executor": str(printed_executor_json),
            "thermal_core_printed_bucket_early_exit_monitor": str(printed_exit_json),
            "thermal_core_upper_no_early_executor": str(upper_no_executor_json),
            "thermal_core_upper_no_early_exit_monitor": str(upper_no_exit_json),
            "thermal_core_yes_lp_exit_monitor": str(yes_lp_exit_json),
            "thermal_core_pre_peak_stall_promotion_audit": str(pre_peak_promotion_json),
            "thermal_core_strategy_promotion_audit": str(promotion_json),
            "thermal_core_near_deal_watch": str(near_deal_json),
        },
        "policy": {
            "orders_placed": False,
            "live_flags_changed": False,
            "min_closed_for_operator_review": MIN_CLOSED_FOR_REVIEW,
        },
        "summary": {
            "patterns_tracked": len(output_rows),
            "active_patterns_today": len(active_rows),
            "patterns_with_early_executor": sum(1 for row in output_rows if row.get("has_early_executor")),
            "patterns_with_exit_monitor": sum(1 for row in output_rows if row.get("has_exit_monitor")),
            "eligible_for_operator_live_review": sum(
                1 for row in output_rows if row.get("promotion_verdict") == "eligible_for_operator_live_review"
            ),
            "total_detected_candidates": sum(safe_int(row.get("detected_candidates")) for row in output_rows),
            "total_paper_entries": sum(safe_int(row.get("paper_entries")) for row in output_rows),
            "total_closed": sum(safe_int(row.get("closed")) for row in output_rows),
            "total_wins": sum(safe_int(row.get("wins")) for row in output_rows),
            "total_pending": sum(safe_int(row.get("pending")) for row in output_rows),
            "verdict_counts": dict(verdict_counts),
            "status_counts": dict(status_counts),
            "closest_patterns": [row.get("pattern") for row in promising[:3]],
        },
        "rows": output_rows,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows_out: Sequence[Mapping[str, Any]]) -> None:
    fields = [
        "pattern",
        "family",
        "live_stage",
        "status",
        "detected_candidates",
        "candidate_cities",
        "near_deal_cards",
        "has_early_executor",
        "has_exit_monitor",
        "executor_actionable",
        "executor_new_orders",
        "paper_entries",
        "closed",
        "wins",
        "losses_or_flat",
        "pending",
        "win_rate_closed",
        "paper_pnl_usd",
        "city_count",
        "missing_quotes",
        "promotion_verdict",
        "promotion_reason",
        "missing_closed_to_review",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Thermal Core Pattern Inventory Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only pattern scoreboard. No orders and no live flags.",
        "",
        "## Summary",
        "",
        f"- Patterns tracked: **{s.get('patterns_tracked')}**",
        f"- Active today: **{s.get('active_patterns_today')}**",
        f"- With early executor / exit monitor: **{s.get('patterns_with_early_executor')} / {s.get('patterns_with_exit_monitor')}**",
        f"- Eligible for operator live review: **{s.get('eligible_for_operator_live_review')}**",
        f"- Candidates / paper entries / closed / wins / pending: **{s.get('total_detected_candidates')} / {s.get('total_paper_entries')} / {s.get('total_closed')} / {s.get('total_wins')} / {s.get('total_pending')}**",
        f"- Closest patterns: `{s.get('closest_patterns')}`",
        "",
        "## Patterns",
        "",
        "| Pattern | Status | Candidates | Paper | W/L/P | Win rate | PnL | Verdict | Missing closed |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|",
    ]
    for row in payload.get("rows") or []:
        win_rate = row.get("win_rate_closed")
        win_rate_text = "" if win_rate in (None, "") else round(float(win_rate) * 100.0, 1)
        lines.append(
            f"| {row.get('pattern')} | {row.get('status')} | {row.get('detected_candidates')} | "
            f"{row.get('paper_entries')} | {row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{win_rate_text} | {row.get('paper_pnl_usd')} | {row.get('promotion_verdict')} | "
            f"{row.get('missing_closed_to_review')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])


def run_thermal_core_pattern_inventory_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_pattern_inventory_audit()
    s = payload["summary"]
    print(
        "thermal_core_pattern_inventory_audit "
        f"patterns={s.get('patterns_tracked')} "
        f"active={s.get('active_patterns_today')} "
        f"entries={s.get('total_paper_entries')} "
        f"closed={s.get('total_closed')} "
        f"wins={s.get('total_wins')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
