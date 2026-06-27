"""Read-only daily frontier for why weather-brain has no paper entry.

This board is an operator/PnL diagnostic. It joins existing paper, NO conveyor,
observation fate, strict, and go/no-go reports and explains what blocks current
paper movement. It does not change paper permissions, Telegram, live flags,
risk, or orders.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from scripts.weather_brain_paper_trade_io import now_utc, read_json  # noqa: E402

ANALYSIS_DIR = ROOT / "reports" / "analysis"

PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
NO_CONVEYOR_JSON = ANALYSIS_DIR / "weather_brain_no_paper_conveyor_board.json"
OBSERVATION_FATE_JSON = ANALYSIS_DIR / "weather_brain_observation_fate_board.json"
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
GO_NO_GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_no_entry_pnl_frontier_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_no_entry_pnl_frontier_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_no_entry_pnl_frontier_board.csv"

CSV_FIELDS = [
    "rank",
    "frontier_status",
    "frontier_blocker",
    "safe_next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_price",
    "paper_permission",
    "paper_outcome",
    "paper_timing_label",
    "preflip_signal_status",
    "raw_preflip_signal_status",
    "conveyor_status",
    "conveyor_reason",
    "weather_brain_gate",
    "brain_verdict",
    "price_context_diagnostic_class",
    "diagnostic_blocker_reason_group",
]

NO_MOVEMENT_STATUSES = {
    "watch_next_window",
    "watch_preflip_active_suppressed",
    "paper_conveyor_candidate",
    "blocked_price_missing",
    "blocked_price_too_expensive",
    "blocked_price_too_tiny",
    "blocked_bucket_alignment",
    "blocked_brain",
    "blocked_other",
}


def _summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _text(row: Mapping[str, Any], key: str) -> str:
    return str(row.get(key) or "")


def frontier_blocker(row: Mapping[str, Any]) -> tuple[str, str]:
    status = _text(row, "conveyor_status")
    reason = _text(row, "conveyor_reason")
    price_diag = _text(row, "price_context_diagnostic_class")
    signal = _text(row, "preflip_signal_status")
    raw_signal = _text(row, "raw_preflip_signal_status")
    brain = _text(row, "brain_verdict")

    if status == "paper_conveyor_candidate":
        if price_diag == "strategy_not_selected_by_preflip_alignment":
            return "strategy_not_selected_by_preflip", "do not promote; wait for strategy bucket to match pre-flip selection"
        return "candidate_needs_manual_blocker_review", "inspect candidate blocker before changing any gate"
    if reason == "raw_active_but_selected_strategy_bucket_quote_missing":
        return "selected_strategy_bucket_quote_missing", "wait for real quote on selected bucket or switch to quoted candidate only after evidence"
    if status == "watch_preflip_active_suppressed":
        return "raw_active_but_suppressed", "keep paper-only watch; do not open TG/live from raw signal"
    if "after_fact" in status or reason == "market_already_moved":
        return "after_fact_market_moved", "do not chase; wait for a fresh window"
    if "late" in status or "late_hold" in reason:
        return "late_window", "ignore for entry; use only as closeout evidence"
    if "too_expensive" in status:
        return "price_too_expensive", "wait for better price; do not force expensive paper entry"
    if "too_tiny" in status:
        return "price_too_tiny", "treat as suspect price until quote quality is verified"
    if price_diag in {"strategy_above_candidate_quote_missing", "candidate_bucket_mismatch", "primary_fallback_mismatch"}:
        return "bucket_or_quote_mismatch", "repair bucket/quote alignment before paper collection"
    if signal in {"cancelled", "weakened", "not_active"}:
        return "signal_cancelled_or_not_active", "wait for active pre-flip shape before paper collection"
    if raw_signal == "active" and signal != "active":
        return "raw_signal_not_paper_eligible", "keep diagnostic-only until paper status agrees"
    if brain in {"brain_uncertain", "brain_late_context", "brain_blocked_source"}:
        return "brain_not_confirming", "repair weather-brain certainty before promotion"
    return reason or status or "unknown_blocker", "inspect row; do not weaken gates"


def frontier_status(row: Mapping[str, Any]) -> str:
    status = _text(row, "conveyor_status")
    if status == "paper_conveyor_candidate":
        return "candidate_review_only"
    if status == "watch_preflip_active_suppressed":
        return "suppressed_watch"
    if status == "watch_next_window":
        return "next_window_watch"
    return status or "unknown"


def score(row: Mapping[str, Any]) -> int:
    status = _text(row, "conveyor_status")
    blocker, _action = frontier_blocker(row)
    value = {
        "paper_conveyor_candidate": 0,
        "watch_preflip_active_suppressed": 1,
        "watch_next_window": 2,
        "blocked_price_too_expensive": 4,
        "blocked_price_too_tiny": 4,
        "blocked_bucket_alignment": 5,
        "blocked_brain": 5,
        "blocked_after_fact": 7,
        "blocked_late": 8,
        "historical_replay_only": 9,
    }.get(status, 6)
    if blocker in {"strategy_not_selected_by_preflip", "selected_strategy_bucket_quote_missing"}:
        value += 1
    if _text(row, "entry_price") in {"", "None"} or row.get("entry_price_defaulted") is True:
        value += 1
    return value


def compact_row(row: Mapping[str, Any], *, rank: int) -> dict[str, Any]:
    blocker, action = frontier_blocker(row)
    out = {
        "rank": rank,
        "frontier_status": frontier_status(row),
        "frontier_blocker": blocker,
        "safe_next_action": action,
    }
    for field in CSV_FIELDS:
        if field in out:
            continue
        value = row.get(field)
        if value not in (None, "", [], {}):
            out[field] = value
    return out


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    no_conveyor_json: Path = NO_CONVEYOR_JSON,
    observation_fate_json: Path = OBSERVATION_FATE_JSON,
    strict_json: Path = STRICT_JSON,
    go_no_go_json: Path = GO_NO_GO_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper = read_json(paper_json)
    conveyor = read_json(no_conveyor_json)
    fate = read_json(observation_fate_json)
    strict = read_json(strict_json)
    go = read_json(go_no_go_json)
    paper_summary = _summary(paper)
    conveyor_summary = _summary(conveyor)
    fate_summary = _summary(fate)
    strict_summary = _summary(strict)
    go_summary = _summary(go)

    frontier_rows = [
        row
        for row in _rows(conveyor)
        if _text(row, "conveyor_status") in NO_MOVEMENT_STATUSES
    ]
    frontier_rows.sort(
        key=lambda row: (
            score(row),
            _text(row, "local_date"),
            _text(row, "icao"),
            _text(row, "strategy"),
        )
    )
    rows_out = [compact_row(row, rank=i + 1) for i, row in enumerate(frontier_rows[:30])]
    blocker_counts = Counter(row["frontier_blocker"] for row in rows_out)
    status_counts = Counter(row["frontier_status"] for row in rows_out)

    strict_candidates = int(strict_summary.get("strict_paper_signal_candidates") or 0)
    collecting = int(conveyor_summary.get("collecting_paper_rows") or 0)
    candidates = int(conveyor_summary.get("paper_conveyor_candidate_rows") or 0)
    active_observations = int(fate_summary.get("active_observation_rows") or 0)
    supported = int(paper_summary.get("paper_supported_rows") or paper_summary.get("strict_supported_rows") or 0)
    soft_supported = int(paper_summary.get("paper_soft_supported_rows") or paper_summary.get("soft_supported_rows") or 0)

    if supported or soft_supported or collecting or candidates or active_observations:
        movement_state = "paper_movement_present"
    else:
        movement_state = "no_current_paper_entry"

    top_blocker = blocker_counts.most_common(1)[0][0] if blocker_counts else "none"
    summary = {
        "movement_state": movement_state,
        "paper_rows": paper_summary.get("rows"),
        "paper_supported_rows": supported,
        "paper_soft_supported_rows": soft_supported,
        "no_conveyor_collecting_rows": collecting,
        "no_conveyor_candidate_rows": candidates,
        "observation_active_rows": active_observations,
        "observation_reclassified_rows": fate_summary.get("reclassified_rows"),
        "observation_pending_truth_rows": fate_summary.get("pending_truth_rows"),
        "strict_paper_signal_candidates": strict_candidates,
        "go_no_go_verdict": go_summary.get("go_no_go_verdict") or go_summary.get("automation_verdict"),
        "top_frontier_blocker": top_blocker,
        "by_frontier_blocker": dict(blocker_counts.most_common()),
        "by_frontier_status": dict(status_counts.most_common()),
        "no_conveyor_by_status": conveyor_summary.get("by_status"),
        "paper_by_permission": paper_summary.get("by_permission"),
        "paper_by_money_lane_current_actionable_reason_group": paper_summary.get(
            "by_money_lane_current_actionable_reason_group"
        ),
        "safe_daily_levers": daily_levers(top_blocker=top_blocker, rows=rows_out),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_no_entry_pnl_frontier_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "source_paths": {
            "paper": str(paper_json),
            "no_conveyor": str(no_conveyor_json),
            "observation_fate": str(observation_fate_json),
            "strict": str(strict_json),
            "go_no_go": str(go_no_go_json),
        },
        "summary": summary,
        "rows": rows_out,
    }


def daily_levers(*, top_blocker: str, rows: list[Mapping[str, Any]]) -> list[str]:
    levers: list[str] = []
    if top_blocker in {"bucket_or_quote_mismatch", "selected_strategy_bucket_quote_missing", "strategy_not_selected_by_preflip"}:
        levers.append("repair_bucket_quote_alignment_before_any_filter_change")
    if any(row.get("frontier_blocker") == "signal_cancelled_or_not_active" for row in rows):
        levers.append("audit_cancelled_preflip_reasons_by_city_before_opening_paper")
    if any(row.get("frontier_blocker") == "brain_not_confirming" for row in rows):
        levers.append("drill_down_brain_uncertain_weather_features")
    if any(row.get("frontier_blocker") in {"price_too_expensive", "price_too_tiny"} for row in rows):
        levers.append("separate_price_quality_from_model_quality")
    if not levers:
        levers.append("wait_for_fresh_in_window_row_with_real_quote")
    return levers


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = _summary(payload)
    lines = [
        "# Weather Brain No-Entry PnL Frontier",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only daily PnL diagnostic. No Telegram, live, risk, or order changes.",
        "",
        f"- Movement state: **{s.get('movement_state')}**",
        f"- Supported / soft / collecting / candidates: **{s.get('paper_supported_rows')} / {s.get('paper_soft_supported_rows')} / {s.get('no_conveyor_collecting_rows')} / {s.get('no_conveyor_candidate_rows')}**",
        f"- Active observations / reclassified observations: **{s.get('observation_active_rows')} / {s.get('observation_reclassified_rows')}**",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Go/no-go: **{s.get('go_no_go_verdict')}**",
        f"- Top blocker: **{s.get('top_frontier_blocker')}**",
        f"- Blockers: `{s.get('by_frontier_blocker')}`",
        f"- Safe daily levers: `{s.get('safe_daily_levers')}`",
        "",
        "| Rank | Status | Blocker | ICAO | Strategy | Bucket | Price | Action |",
        "|---:|---|---|---:|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {status} | {blocker} | `{icao}` | {strategy} | {bucket} | {price} | {action} |".format(
                rank=row.get("rank"),
                status=row.get("frontier_status"),
                blocker=row.get("frontier_blocker"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                bucket=row.get("strategy_bucket"),
                price=row.get("entry_price"),
                action=row.get("safe_next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-json", type=Path, default=PAPER_JSON)
    parser.add_argument("--no-conveyor-json", type=Path, default=NO_CONVEYOR_JSON)
    parser.add_argument("--observation-fate-json", type=Path, default=OBSERVATION_FATE_JSON)
    parser.add_argument("--strict-json", type=Path, default=STRICT_JSON)
    parser.add_argument("--go-no-go-json", type=Path, default=GO_NO_GO_JSON)
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--output-csv", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()
    payload = build_payload(
        paper_json=args.paper_json,
        no_conveyor_json=args.no_conveyor_json,
        observation_fate_json=args.observation_fate_json,
        strict_json=args.strict_json,
        go_no_go_json=args.go_no_go_json,
    )
    write_outputs(payload, output_json=args.output_json, output_md=args.output_md, output_csv=args.output_csv)
    s = payload["summary"]
    print(
        "weather_brain_no_entry_pnl_frontier_board "
        f"state={s['movement_state']} supported={s['paper_supported_rows']} "
        f"collecting={s['no_conveyor_collecting_rows']} candidates={s['no_conveyor_candidate_rows']} "
        f"top_blocker={s['top_frontier_blocker']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
