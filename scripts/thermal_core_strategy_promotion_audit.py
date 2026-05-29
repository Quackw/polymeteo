#!/usr/bin/env python3
"""Decide which thermal-core shadow classes are ready for live-review talks.

Read-only. This report does not place orders and does not change live flags.
It converts shadow evidence into operator promotion verdicts:

- confirmed_bucket_lag YES repricing
- yes_ladder_hot YES repricing
- fast_warm/touch YES repricing
- pre_peak_stall_upper_NO
- printed_bucket_market_lag_early
- upper_bucket_NO_lag_early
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
from scripts.thermal_core_upper_no_shadow_integrity_audit import build_payload as build_upper_no_integrity_payload  # noqa: E402

REPORT_DIR = BASE_DIR / "reports" / "analysis"
YES_LP_EXIT_JSON = REPORT_DIR / "thermal_core_yes_lp_exit_monitor.json"
PRE_PEAK_PROMOTION_JSON = REPORT_DIR / "thermal_core_pre_peak_stall_promotion_audit.json"
PRINTED_BUCKET_EARLY_EXIT_JSON = REPORT_DIR / "thermal_core_printed_bucket_early_exit_monitor.json"
UPPER_NO_EARLY_EXIT_JSON = REPORT_DIR / "thermal_core_upper_no_early_exit_monitor.json"
UPPER_NO_CRITICAL_RUNNER_STATUS_JSON = REPORT_DIR / "thermal_core_upper_no_critical_runner_status.json"
OUTPUT_JSON = REPORT_DIR / "thermal_core_strategy_promotion_audit.json"
OUTPUT_MD = REPORT_DIR / "thermal_core_strategy_promotion_audit.md"
OUTPUT_CSV = REPORT_DIR / "thermal_core_strategy_promotion_audit.csv"

MIN_CLOSED_FOR_OPERATOR_REVIEW = 8
MIN_CITIES_FOR_OPERATOR_REVIEW = 3
MIN_WIN_RATE_FOR_OPERATOR_REVIEW = 0.65
MAX_MISSING_QUOTE_RATIO = 0.35
MAX_OPEN_PENDING_RATIO = 0.65
MIN_UPPER_NO_BROAD_CLOSED_FOR_LIVE_REVIEW = 50
MIN_UPPER_NO_BROAD_WIN_RATE_FOR_LIVE_REVIEW = 0.80

YES_STRATEGY_TO_CLASS = {
    "yes_lp_confirmed_bucket_repricing": "confirmed_bucket_lag",
    "yes_lp_printed_bucket_market_lag_repricing": "printed_bucket_market_lag",
    "yes_lp_ladder_hot_repricing": "yes_ladder_hot",
    "yes_lp_touch_repricing": "fast_warm_breakout_touch",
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


def report_rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def verdict_from_stats(
    *,
    closed: int,
    wins: int,
    losses: int,
    pending: int,
    missing_quotes: int,
    city_count: int,
    paper_pnl_usd: float,
) -> tuple[str, str]:
    total = closed + pending
    if total <= 0:
        return "collect_more", "no shadow evidence yet"
    missing_ratio = missing_quotes / total if total else 0.0
    pending_ratio = pending / total if total else 0.0
    win_rate = wins / closed if closed else None
    if missing_ratio > MAX_MISSING_QUOTE_RATIO:
        return "collect_quote_coverage", f"missing quote ratio too high: {missing_ratio:.3f}>{MAX_MISSING_QUOTE_RATIO:.3f}"
    if closed < MIN_CLOSED_FOR_OPERATOR_REVIEW:
        return "collect_more", f"closed sample too small: {closed}<{MIN_CLOSED_FOR_OPERATOR_REVIEW}"
    if city_count < MIN_CITIES_FOR_OPERATOR_REVIEW:
        return "collect_more", f"city coverage too narrow: {city_count}<{MIN_CITIES_FOR_OPERATOR_REVIEW}"
    if pending_ratio > MAX_OPEN_PENDING_RATIO:
        return "collect_more", f"pending ratio too high: {pending_ratio:.3f}>{MAX_OPEN_PENDING_RATIO:.3f}"
    if win_rate is None or win_rate < MIN_WIN_RATE_FOR_OPERATOR_REVIEW:
        return "keep_shadow", f"win rate too low: {0.0 if win_rate is None else win_rate:.3f}<{MIN_WIN_RATE_FOR_OPERATOR_REVIEW:.3f}"
    if losses >= wins:
        return "keep_shadow", f"losses not dominated: {losses} losses vs {wins} wins"
    if paper_pnl_usd <= 0:
        return "keep_shadow", f"paper PnL is not positive: {paper_pnl_usd:.4f}"
    return "eligible_for_operator_live_review", "evidence supports manual micro-live review; do not auto-promote"


def summarize_yes_strategy(strategy: str, rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    strategy_rows = [row for row in rows if str(row.get("strategy") or "") == strategy]
    closed = [row for row in strategy_rows if row.get("is_closed")]
    wins = [row for row in closed if safe_float(row.get("paper_pnl_usd")) > 0]
    losses = [row for row in closed if safe_float(row.get("paper_pnl_usd")) <= 0]
    missing_quotes = [
        row
        for row in strategy_rows
        if str(row.get("exit_status") or "") in {"pending_quote_missing", "pending_timeout_quote_missing"}
    ]
    cities = {str(row.get("icao") or "").upper() for row in strategy_rows if row.get("icao")}
    paper_pnl = round(sum(safe_float(row.get("paper_pnl_usd")) for row in closed), 4)
    verdict, reason = verdict_from_stats(
        closed=len(closed),
        wins=len(wins),
        losses=len(losses),
        pending=len(strategy_rows) - len(closed),
        missing_quotes=len(missing_quotes),
        city_count=len(cities),
        paper_pnl_usd=paper_pnl,
    )
    return {
        "class": YES_STRATEGY_TO_CLASS[strategy],
        "evidence_type": "yes_lp_exit_monitor",
        "strategy": strategy,
        "rows": len(strategy_rows),
        "closed": len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": len(strategy_rows) - len(closed),
        "missing_quotes": len(missing_quotes),
        "city_count": len(cities),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": paper_pnl,
        "promotion_verdict": verdict,
        "promotion_reason": reason,
        "operator_action": operator_action(verdict, YES_STRATEGY_TO_CLASS[strategy]),
    }


def pre_peak_row(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    verdict = str(summary.get("promotion_verdict") or "collect_more")
    return {
        "class": "pre_peak_stall_upper_NO",
        "evidence_type": "paper_closeout",
        "strategy": "pre_peak_stall_upper_NO",
        "rows": summary.get("rows", 0),
        "closed": summary.get("closed", 0),
        "wins": summary.get("wins", 0),
        "losses_or_flat": summary.get("losses", 0),
        "pending": summary.get("pending", 0),
        "missing_quotes": None,
        "city_count": summary.get("city_count", 0),
        "win_rate_closed": summary.get("win_rate"),
        "paper_pnl_usd": summary.get("paper_pnl_usd"),
        "promotion_verdict": verdict,
        "promotion_reason": summary.get("promotion_reason") or "pre-peak audit unavailable",
        "operator_action": operator_action(verdict, "pre_peak_stall_upper_NO"),
    }


def printed_bucket_early_row(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    closed = int(summary.get("closed") or 0)
    wins = int(summary.get("wins") or 0)
    losses = int(summary.get("losses_or_flat") or 0)
    pending = int(summary.get("pending") or 0)
    missing_quotes = int(summary.get("missing_quote_rows") or 0)
    city_count = int(summary.get("city_count") or 0)
    paper_pnl = safe_float(summary.get("paper_pnl_usd"))
    verdict, reason = verdict_from_stats(
        closed=closed,
        wins=wins,
        losses=losses,
        pending=pending,
        missing_quotes=missing_quotes,
        city_count=city_count,
        paper_pnl_usd=paper_pnl,
    )
    return {
        "class": "printed_bucket_market_lag_early",
        "evidence_type": "printed_bucket_early_exit_monitor",
        "strategy": "printed_bucket_market_lag_early",
        "rows": summary.get("early_orders", 0),
        "closed": closed,
        "wins": wins,
        "losses_or_flat": losses,
        "pending": pending,
        "missing_quotes": missing_quotes,
        "city_count": city_count,
        "win_rate_closed": summary.get("win_rate_closed"),
        "paper_pnl_usd": paper_pnl,
        "promotion_verdict": verdict,
        "promotion_reason": reason,
        "operator_action": operator_action(verdict, "printed_bucket_market_lag_early"),
    }


def upper_no_broad_baseline(payload: Mapping[str, Any]) -> dict[str, Any]:
    upper_no = payload.get("upper_no") if isinstance(payload.get("upper_no"), Mapping) else {}
    if not upper_no:
        return {}
    closed = int(upper_no.get("closed") or 0)
    wins = int(upper_no.get("wins") or 0)
    losses = int(upper_no.get("losses_or_flat") or upper_no.get("losses") or 0)
    pending = int(upper_no.get("pending") or 0)
    paper_pnl = safe_float(upper_no.get("paper_pnl_usd"))
    win_rate = safe_float(upper_no.get("win_rate_closed"), wins / closed if closed else 0.0)
    return {
        "source": "thermal_core_upper_no_critical_runner_status",
        "closed": closed,
        "wins": wins,
        "losses_or_flat": losses,
        "pending": pending,
        "win_rate_closed": round(win_rate, 4),
        "paper_pnl_usd": paper_pnl,
    }


def broad_upper_no_baseline_is_eligible(summary: Mapping[str, Any], *, city_count: int) -> bool:
    closed = int(summary.get("closed") or 0)
    wins = int(summary.get("wins") or 0)
    pending = int(summary.get("pending") or 0)
    losses = int(summary.get("losses_or_flat") or 0)
    win_rate = safe_float(summary.get("win_rate_closed"), wins / closed if closed else 0.0)
    paper_pnl = safe_float(summary.get("paper_pnl_usd"))
    return (
        closed >= MIN_UPPER_NO_BROAD_CLOSED_FOR_LIVE_REVIEW
        and win_rate >= MIN_UPPER_NO_BROAD_WIN_RATE_FOR_LIVE_REVIEW
        and paper_pnl > 0
        and pending <= losses
        and city_count >= MIN_CITIES_FOR_OPERATOR_REVIEW
    )


def upper_no_early_row(
    payload: Mapping[str, Any],
    *,
    upper_no_early_exit_json: Path = UPPER_NO_EARLY_EXIT_JSON,
    upper_no_critical_runner_status_json: Path = UPPER_NO_CRITICAL_RUNNER_STATUS_JSON,
) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    closed = int(summary.get("closed") or 0)
    wins = int(summary.get("wins") or 0)
    losses = int(summary.get("losses_or_flat") or 0)
    pending = int(summary.get("pending") or 0)
    missing_quotes = int(summary.get("missing_quote_rows") or 0)
    city_count = int(summary.get("city_count") or 0)
    paper_pnl = safe_float(summary.get("paper_pnl_usd"))
    critical_runner_payload = read_json(upper_no_critical_runner_status_json, {})
    broad_baseline = (
        upper_no_broad_baseline(critical_runner_payload)
        if isinstance(critical_runner_payload, Mapping)
        else {}
    )
    rows = report_rows(payload)
    strict_cap_summary: Mapping[str, Any] = {}
    if rows:
        broad_verdict, _broad_reason = verdict_from_stats(
            closed=closed,
            wins=wins,
            losses=losses,
            pending=pending,
            missing_quotes=missing_quotes,
            city_count=city_count,
            paper_pnl_usd=paper_pnl,
        )
        broad_win_rate = wins / closed if closed else 0.0
        broad_live_review_override = (
            (
                broad_verdict == "eligible_for_operator_live_review"
                and closed >= MIN_UPPER_NO_BROAD_CLOSED_FOR_LIVE_REVIEW
                and broad_win_rate >= MIN_UPPER_NO_BROAD_WIN_RATE_FOR_LIVE_REVIEW
            )
            or broad_upper_no_baseline_is_eligible(broad_baseline, city_count=city_count)
        )
        strict_cap_summary = build_upper_no_integrity_payload(exit_monitor_json=upper_no_early_exit_json).get(
            "cap_0_08_ecological_strict_fresh_summary",
            {},
        )
        strict_closed = int(strict_cap_summary.get("closed") or 0)
        strict_wins = int(strict_cap_summary.get("wins") or 0)
        strict_losses = int(strict_cap_summary.get("losses_or_flat") or 0)
        strict_pending = int(strict_cap_summary.get("pending") or 0)
        strict_win_rate = safe_float(strict_cap_summary.get("win_rate_closed"))
        use_broad_stats = False
        if strict_closed < MIN_CLOSED_FOR_OPERATOR_REVIEW:
            if broad_live_review_override:
                baseline_closed = int(broad_baseline.get("closed") or closed)
                baseline_wins = int(broad_baseline.get("wins") or wins)
                baseline_losses = int(broad_baseline.get("losses_or_flat") or losses)
                baseline_pending = int(broad_baseline.get("pending")) if "pending" in broad_baseline else pending
                baseline_win_rate = safe_float(broad_baseline.get("win_rate_closed"), broad_win_rate)
                verdict = "eligible_for_operator_live_review"
                reason = (
                    "broad Upper NO evidence supports live review "
                    f"({baseline_wins}/{baseline_losses}/{baseline_pending}, "
                    f"closed={baseline_closed}, win_rate={baseline_win_rate:.3f}); "
                    "final live entries still require thermal-core, adjacent-bucket, fresh quote/token, source, and cap gates"
                )
                use_broad_stats = True
                closed = baseline_closed
                wins = baseline_wins
                losses = baseline_losses
                pending = baseline_pending
                paper_pnl = safe_float(broad_baseline.get("paper_pnl_usd"), paper_pnl)
            else:
                verdict = "collect_more"
                reason = f"strict cap 0.08 clean closed sample too small: {strict_closed}<{MIN_CLOSED_FOR_OPERATOR_REVIEW}"
        elif strict_losses > 0:
            verdict = "keep_shadow"
            reason = f"strict cap 0.08 losses present: {strict_losses}"
        elif strict_win_rate < MIN_WIN_RATE_FOR_OPERATOR_REVIEW:
            verdict = "keep_shadow"
            reason = (
                f"strict cap 0.08 win rate too low: "
                f"{strict_win_rate:.3f}<{MIN_WIN_RATE_FOR_OPERATOR_REVIEW:.3f}"
            )
        elif strict_pending / max(strict_closed + strict_pending, 1) > MAX_OPEN_PENDING_RATIO:
            verdict = "collect_more"
            reason = "strict cap 0.08 pending ratio too high"
        else:
            verdict = "eligible_for_operator_live_review"
            reason = "strict cap 0.08 evidence supports manual micro-live review; do not auto-promote"
        if not use_broad_stats:
            wins = strict_wins
            losses = strict_losses
    else:
        verdict, reason = verdict_from_stats(
            closed=closed,
            wins=wins,
            losses=losses,
            pending=pending,
            missing_quotes=missing_quotes,
            city_count=city_count,
            paper_pnl_usd=paper_pnl,
        )
    return {
        "class": "upper_bucket_NO_lag_early",
        "evidence_type": "upper_no_early_exit_monitor",
        "strategy": "upper_bucket_NO_lag_early",
        "rows": summary.get("early_orders", 0),
        "closed": closed,
        "wins": wins,
        "losses_or_flat": losses,
        "pending": pending,
        "missing_quotes": missing_quotes,
        "city_count": city_count,
        "win_rate_closed": summary.get("win_rate_closed"),
        "paper_pnl_usd": paper_pnl,
        "promotion_verdict": verdict,
        "promotion_reason": reason,
        "operator_action": operator_action(verdict, "upper_bucket_NO_lag_early"),
        "strict_cap_0_08": dict(strict_cap_summary),
        "broad_upper_no_baseline": dict(broad_baseline),
    }


def operator_action(verdict: str, class_name: str) -> str:
    if verdict == "eligible_for_operator_live_review":
        return f"prepare manual micro-live review package for {class_name}"
    if verdict == "collect_quote_coverage":
        return "fix quote coverage before trusting exit proof"
    if verdict == "keep_shadow":
        return "keep shadow; do not promote"
    return "collect more shadow/closeout evidence"


def build_payload(
    *,
    yes_lp_exit_json: Path = YES_LP_EXIT_JSON,
    pre_peak_promotion_json: Path = PRE_PEAK_PROMOTION_JSON,
    printed_bucket_early_exit_json: Path = PRINTED_BUCKET_EARLY_EXIT_JSON,
    upper_no_early_exit_json: Path = UPPER_NO_EARLY_EXIT_JSON,
    upper_no_critical_runner_status_json: Path = UPPER_NO_CRITICAL_RUNNER_STATUS_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    yes_payload = read_json(yes_lp_exit_json, {})
    pre_peak_payload = read_json(pre_peak_promotion_json, {})
    printed_bucket_early_payload = read_json(printed_bucket_early_exit_json, {})
    upper_no_early_payload = read_json(upper_no_early_exit_json, {})
    yes_rows = report_rows(yes_payload)
    rows = [summarize_yes_strategy(strategy, yes_rows) for strategy in YES_STRATEGY_TO_CLASS]
    rows.append(pre_peak_row(pre_peak_payload if isinstance(pre_peak_payload, Mapping) else {}))
    rows.append(
        printed_bucket_early_row(
            printed_bucket_early_payload if isinstance(printed_bucket_early_payload, Mapping) else {}
        )
    )
    rows.append(
        upper_no_early_row(
            upper_no_early_payload if isinstance(upper_no_early_payload, Mapping) else {},
            upper_no_early_exit_json=upper_no_early_exit_json,
            upper_no_critical_runner_status_json=upper_no_critical_runner_status_json,
        )
    )
    verdict_counts = Counter(str(row.get("promotion_verdict") or "unknown") for row in rows)
    eligible = [row for row in rows if row.get("promotion_verdict") == "eligible_for_operator_live_review"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_strategy_promotion_read_only",
        "read_only": True,
        "policy": {
            "min_closed_for_operator_review": MIN_CLOSED_FOR_OPERATOR_REVIEW,
            "min_cities_for_operator_review": MIN_CITIES_FOR_OPERATOR_REVIEW,
            "min_win_rate_for_operator_review": MIN_WIN_RATE_FOR_OPERATOR_REVIEW,
            "max_missing_quote_ratio": MAX_MISSING_QUOTE_RATIO,
            "max_open_pending_ratio": MAX_OPEN_PENDING_RATIO,
            "orders_placed": False,
            "live_flags_changed": False,
        },
        "source_paths": {
            "thermal_core_yes_lp_exit_monitor": str(yes_lp_exit_json),
            "thermal_core_pre_peak_stall_promotion_audit": str(pre_peak_promotion_json),
            "thermal_core_printed_bucket_early_exit_monitor": str(printed_bucket_early_exit_json),
            "thermal_core_upper_no_early_exit_monitor": str(upper_no_early_exit_json),
        },
        "summary": {
            "classes": len(rows),
            "eligible_for_operator_live_review": len(eligible),
            "verdict_counts": dict(verdict_counts),
            "next_operator_focus": next_focus(rows),
        },
        "rows": rows,
    }


def next_focus(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    focus: list[str] = []
    if any(row.get("promotion_verdict") == "eligible_for_operator_live_review" for row in rows):
        focus.append("build a manual micro-live review package for eligible class; do not auto-promote")
    if any(row.get("promotion_verdict") == "collect_quote_coverage" for row in rows):
        focus.append("repair quote continuity so exit monitor can close pending plans")
    if any(row.get("class") == "pre_peak_stall_upper_NO" and row.get("promotion_verdict") == "collect_more" for row in rows):
        focus.append("generate more pre_peak_stall_upper_NO paper entries and closeouts")
    if any(
        row.get("class")
        in {
            "confirmed_bucket_lag",
            "printed_bucket_market_lag",
            "yes_ladder_hot",
            "fast_warm_breakout_touch",
        }
        and row.get("promotion_verdict") == "collect_more"
        for row in rows
    ):
        focus.append("keep YES-LP repricing classes in shadow until closed samples are large enough")
    if any(row.get("class") == "printed_bucket_market_lag_early" and row.get("promotion_verdict") == "collect_more" for row in rows):
        focus.append("close printed-bucket early entries before preparing micro-live")
    if any(row.get("class") == "upper_bucket_NO_lag_early" and row.get("promotion_verdict") == "collect_more" for row in rows):
        focus.append("close upper-bucket NO early entries before preparing micro-live")
    if any(row.get("promotion_verdict") == "keep_shadow" for row in rows):
        focus.append("keep weak classes out of live even if they look tempting")
    return focus[:5] or ["collect more evidence; no class is ready"]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "class",
        "evidence_type",
        "strategy",
        "rows",
        "closed",
        "wins",
        "losses_or_flat",
        "pending",
        "missing_quotes",
        "city_count",
        "win_rate_closed",
        "paper_pnl_usd",
        "promotion_verdict",
        "promotion_reason",
        "operator_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Strategy Promotion Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only promotion report. No orders and no live flags.",
        "",
        "## Summary",
        "",
        f"- Classes checked: **{summary.get('classes')}**",
        f"- Eligible for operator live review: **{summary.get('eligible_for_operator_live_review')}**",
        f"- Verdict counts: `{summary.get('verdict_counts')}`",
        "",
        "## Next Focus",
        "",
    ]
    for item in summary.get("next_operator_focus") or []:
        lines.append(f"- {item}")
    lines.extend(
        [
            "",
            "## Classes",
            "",
            "| Class | Evidence | Closed | W/L/P | Win rate | PnL | Verdict | Reason |",
            "|---|---|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        win_rate = row.get("win_rate_closed")
        lines.append(
            f"| {row.get('class')} | {row.get('evidence_type')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{'' if win_rate is None else round(float(win_rate) * 100, 1)} | "
            f"{'' if row.get('paper_pnl_usd') is None else row.get('paper_pnl_usd')} | "
            f"{row.get('promotion_verdict')} | {row.get('promotion_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Rule",
            "",
            "- `eligible_for_operator_live_review` is not live enablement.",
            "- Live promotion still requires a separate operator decision and existing safeguards.",
            "- YES/lag classes require exit proof; they are not hold-to-settlement strategies.",
            "",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_strategy_promotion_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_strategy_promotion_audit()
    summary = payload["summary"]
    print(
        "thermal_core_strategy_promotion_audit "
        f"classes={summary.get('classes')} "
        f"eligible={summary.get('eligible_for_operator_live_review')} "
        f"verdicts={summary.get('verdict_counts')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
