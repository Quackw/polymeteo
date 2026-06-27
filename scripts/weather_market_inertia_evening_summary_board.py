#!/usr/bin/env python3
"""Compact read-only evening summary for weather market-inertia boards."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CANDIDATE_JSON = ANALYSIS_DIR / "weather_market_inertia_candidate_board.json"
DRILLDOWN_JSON = ANALYSIS_DIR / "weather_market_inertia_blocker_drilldown_board.json"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
RAW_WATCH_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_evening_summary_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_evening_summary_board.md"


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


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def verdict_for(
    *,
    early_watch_rows: int,
    raw_after_fact_watch_rows: int,
    recoverable_rows: int,
    timing_artifacts: int,
) -> tuple[str, str]:
    if early_watch_rows > 0:
        return (
            "watch_fresh_candidates",
            "fresh early-watch candidates exist; keep read-only and track closeout, no promotion",
        )
    if raw_after_fact_watch_rows > 0:
        return (
            "watch_raw_after_fact_quotes",
            "fresh raw after-fact upper-NO quote shapes exist; track separately, no promotion",
        )
    if recoverable_rows > 0:
        return (
            "review_recoverable_candidates",
            "recoverable blocked winners exist; inspect blockers before widening paper collection",
        )
    if timing_artifacts > 0:
        return (
            "improve_early_capture",
            "market-inertia shape exists, but current evidence is late or after-fact",
        )
    return (
        "wait_for_signal",
        "no actionable market-inertia evidence in current artifacts",
    )


def build_payload(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    drilldown_json: Path = DRILLDOWN_JSON,
    early_watch_json: Path = EARLY_WATCH_JSON,
    raw_watch_closeout_json: Path = RAW_WATCH_CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    candidate_payload = read_json(candidate_json)
    drilldown_payload = read_json(drilldown_json)
    early_payload = read_json(early_watch_json)
    raw_closeout_payload = read_json(raw_watch_closeout_json)

    candidate = summary(candidate_payload)
    drilldown = summary(drilldown_payload)
    early = summary(early_payload)
    raw_closeout = summary(raw_closeout_payload)

    early_watch_rows = int(early.get("watch_rows") or 0)
    raw_after_fact_watch_rows = int(early.get("raw_after_fact_watch_rows") or 0)
    recoverable_rows = int(drilldown.get("recoverable_edge_candidates") or 0)
    timing_artifacts = int(drilldown.get("timing_or_after_fact_artifacts") or 0)
    verdict, next_action = verdict_for(
        early_watch_rows=early_watch_rows,
        raw_after_fact_watch_rows=raw_after_fact_watch_rows,
        recoverable_rows=recoverable_rows,
        timing_artifacts=timing_artifacts,
    )

    out_summary = {
        "verdict": verdict,
        "next_action": next_action,
        "candidate_rows": candidate.get("rows", 0),
        "candidate_supported_closed_rows": candidate.get("supported_closed_rows", 0),
        "blocked_would_win_rows": candidate.get("blocked_would_win_rows", 0),
        "blocked_would_lose_rows": candidate.get("blocked_would_lose_rows", 0),
        "pending_truth_rows": candidate.get("pending_truth_rows", 0),
        "avg_entry_no_price": candidate.get("avg_entry_no_price"),
        "truth_one_bucket_below_rows": candidate.get("truth_one_bucket_below_rows", 0),
        "recoverable_edge_candidates": recoverable_rows,
        "timing_or_after_fact_artifacts": timing_artifacts,
        "legitimate_safety_blocks": drilldown.get("legitimate_safety_blocks", 0),
        "early_watch_rows": early_watch_rows,
        "raw_after_fact_watch_rows": raw_after_fact_watch_rows,
        "total_watch_rows": early.get("total_watch_rows", early_watch_rows + raw_after_fact_watch_rows),
        "raw_watch_closeout_rows": raw_closeout.get("rows", 0),
        "raw_watch_closed_rows": raw_closeout.get("closed_rows", 0),
        "raw_watch_pending_truth_rows": raw_closeout.get("pending_truth_rows", 0),
        "raw_watch_wins": raw_closeout.get("wins", 0),
        "raw_watch_losses": raw_closeout.get("losses", 0),
        "raw_watch_win_rate": raw_closeout.get("win_rate"),
        "raw_watch_pnl_usd": raw_closeout.get("paper_pnl_usd", 0),
        "top_icaos": candidate.get("top_icaos", []),
        "top_non_watch_reasons": early.get("top_non_watch_reasons", {}),
        "top_blocker_reasons": drilldown.get("by_classification_reason", {}),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_evening_summary_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": out_summary,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "candidate_json": str(candidate_json),
            "drilldown_json": str(drilldown_json),
            "early_watch_json": str(early_watch_json),
            "raw_watch_closeout_json": str(raw_watch_closeout_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    return "\n".join(
        [
            "# Weather Market Inertia Evening Summary",
            "",
            f"Generated: `{payload.get('generated_at_utc')}`",
            "",
            "Mode: **read-only evening summary**. No promotion, no Telegram/live eligibility.",
            "",
            f"- Verdict: **{s.get('verdict')}**",
            f"- Next action: **{s.get('next_action')}**",
            f"- Candidates: **{s.get('candidate_rows')}**",
            f"- Supported closed: **{s.get('candidate_supported_closed_rows')}**",
            f"- Blocked would-win / would-lose: **{s.get('blocked_would_win_rows')}/{s.get('blocked_would_lose_rows')}**",
            f"- Pending truth: **{s.get('pending_truth_rows')}**",
            f"- Early watch rows: **{s.get('early_watch_rows')}**",
            f"- Raw after-fact watch rows: **{s.get('raw_after_fact_watch_rows')}**",
            f"- Raw watch closeout closed/pending: **{s.get('raw_watch_closed_rows')}/{s.get('raw_watch_pending_truth_rows')}**",
            f"- Raw watch wins/losses/PnL: **{s.get('raw_watch_wins')}/{s.get('raw_watch_losses')}/{s.get('raw_watch_pnl_usd')}**",
            f"- Recoverable edge candidates: **{s.get('recoverable_edge_candidates')}**",
            f"- Timing/after-fact artifacts: **{s.get('timing_or_after_fact_artifacts')}**",
            f"- Avg entry NO: **{s.get('avg_entry_no_price')}**",
            f"- Top ICAOs: `{s.get('top_icaos')}`",
            f"- Top non-watch reasons: `{s.get('top_non_watch_reasons')}`",
            "",
        ]
    )


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_evening_summary_board(
    *,
    candidate_json: Path = CANDIDATE_JSON,
    drilldown_json: Path = DRILLDOWN_JSON,
    early_watch_json: Path = EARLY_WATCH_JSON,
    raw_watch_closeout_json: Path = RAW_WATCH_CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(
        candidate_json=candidate_json,
        drilldown_json=drilldown_json,
        early_watch_json=early_watch_json,
        raw_watch_closeout_json=raw_watch_closeout_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weather_market_inertia_evening_summary_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_evening_summary_board "
        f"verdict={s.get('verdict')} "
        f"candidates={s.get('candidate_rows')} "
        f"early_watch={s.get('early_watch_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
