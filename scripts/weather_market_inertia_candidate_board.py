#!/usr/bin/env python3
"""Read-only candidate board for weather market-inertia upper-NO patterns.

This board makes RKSI-like rows visible without promoting them. It reads the
existing weather-brain paper simulator/current history, then surfaces cheap NO
rows where the strategy bucket is above the weather/thermal primary bucket.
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
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
PAPER_HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_candidate_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_candidate_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_candidate_board.csv"

UPPER_NO_STRATEGIES = {
    "post_peak_upper_NO",
    "pre_peak_stall_upper_NO",
    "bucket_flip_upper_NO",
    "bucket_flip_upper_NO_reversal",
    "bucket_flip_upper_NO_compression",
}
CHEAP_NO_MAX_PRICE = 0.02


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def case_key(row: Mapping[str, Any]) -> str:
    existing = str(row.get("paper_case_history_key") or "").strip()
    if existing:
        return existing
    parts = [
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
        str(bucket_int(row.get("strategy_bucket")) or ""),
    ]
    return "|".join(parts)


def merged_rows(current_payload: Mapping[str, Any], history_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for row in rows(history_payload):
        key = case_key(row)
        if key:
            by_key[key] = dict(row)
    for row in rows(current_payload):
        key = case_key(row)
        if not key:
            continue
        merged = dict(by_key.get(key, {}))
        merged.update(dict(row))
        merged.setdefault("paper_case_history_key", key)
        by_key[key] = merged
    return list(by_key.values())


def entry_no_price(row: Mapping[str, Any]) -> float | None:
    price = safe_float(row.get("entry_price"))
    if price is not None:
        return price
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    if no_price is not None:
        return no_price
    yes_price = safe_float(row.get("preflip_candidate_market_yes_price"))
    if yes_price is not None:
        return round(max(0.0, 1.0 - yes_price), 6)
    return None


def row_outcome_class(row: Mapping[str, Any]) -> str:
    outcome = str(row.get("paper_outcome") or row.get("outcome") or "")
    if outcome == "paper_win":
        return "supported_win"
    if outcome == "paper_loss":
        return "supported_loss"
    if outcome == "paper_blocked_replay_would_win":
        return "blocked_would_win"
    if outcome == "paper_blocked_replay_would_lose":
        return "blocked_would_lose"
    if outcome == "paper_pending_truth":
        return "pending_truth"
    return "open_or_unscored"


def lane_for(row: Mapping[str, Any]) -> str:
    permission = str(row.get("paper_permission") or row.get("current_permission") or "")
    if permission == "paper_sim_weather_supported":
        return "strict_supported"
    if permission == "paper_sim_weather_supported_soft":
        return "soft_supported"
    if permission == "paper_trial_weather_supported":
        return "trial_supported"
    if permission.startswith("paper_blocked"):
        return "blocked_replay"
    if permission == "paper_watch_only_brain_uncertain":
        return "watch_only"
    return permission or "unknown"


def blocker_flags(row: Mapping[str, Any]) -> list[str]:
    flags: list[str] = []
    if row.get("source_hard_repair_required"):
        flags.append("source_hard_repair_required")
    for blocker in row.get("telegram_blockers") or []:
        text = str(blocker)
        if text in {"source_block", "active_p0", "active_p1"}:
            flags.append(text)
    diagnostic = str(row.get("diagnostic_blocker_class") or "")
    if diagnostic in {"source", "policy"}:
        flags.append(f"diagnostic_{diagnostic}")
    return sorted(set(flags))


def candidate_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    strategy = str(row.get("strategy") or "").strip()
    side = str(row.get("side") or "").strip().upper()
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary_bucket = bucket_int(row.get("brain_primary_bucket") or row.get("weather_primary_bucket"))
    price = entry_no_price(row)
    if strategy not in UPPER_NO_STRATEGIES or side != "NO":
        return None
    if strategy_bucket is None or primary_bucket is None:
        return None
    if strategy_bucket <= primary_bucket:
        return None
    if price is None or price > CHEAP_NO_MAX_PRICE:
        return None

    truth_bucket = bucket_int(row.get("truth_bucket"))
    bucket_gap = strategy_bucket - primary_bucket
    truth_gap = strategy_bucket - truth_bucket if truth_bucket is not None else None
    return {
        "candidate_class": "upper_no_peak_stall_misprice",
        "lane": lane_for(row),
        "outcome_class": row_outcome_class(row),
        "icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": strategy,
        "side": side,
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary_bucket,
        "runner_buckets": row.get("brain_runner_buckets") or [],
        "truth_bucket": truth_bucket,
        "bucket_gap_above_primary": bucket_gap,
        "truth_gap_below_strategy": truth_gap,
        "entry_no_price": round(price, 6),
        "paper_permission": row.get("paper_permission") or row.get("current_permission"),
        "paper_outcome": row.get("paper_outcome") or row.get("outcome"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd") or row.get("pnl_usd")),
        "paper_case_history_key": row.get("paper_case_history_key") or case_key(row),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict") or row.get("current_brain_verdict"),
        "timing_label": row.get("paper_timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "candidate_bucket_source": row.get("candidate_bucket_source"),
        "source_board": row.get("source_board"),
        "blocker_flags": blocker_flags(row),
        "read_only": True,
    }


def build_rows(current_payload: Mapping[str, Any], history_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out = [candidate for row in merged_rows(current_payload, history_payload) if (candidate := candidate_row(row))]
    outcome_order = {
        "supported_win": 0,
        "supported_loss": 1,
        "blocked_would_win": 2,
        "blocked_would_lose": 3,
        "pending_truth": 4,
        "open_or_unscored": 5,
    }
    out.sort(
        key=lambda row: (
            outcome_order.get(str(row.get("outcome_class")), 9),
            str(row.get("icao")),
            str(row.get("local_date")),
            str(row.get("strategy")),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    outcomes = Counter(str(row.get("outcome_class")) for row in out_rows)
    lanes = Counter(str(row.get("lane")) for row in out_rows)
    strategies = Counter(str(row.get("strategy")) for row in out_rows)
    closed = outcomes["supported_win"] + outcomes["supported_loss"] + outcomes["blocked_would_win"] + outcomes["blocked_would_lose"]
    supported_closed = outcomes["supported_win"] + outcomes["supported_loss"]
    supported_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in out_rows if str(row.get("outcome_class")).startswith("supported_")), 4)
    avg_price = None
    if out_rows:
        avg_price = round(sum(safe_float(row.get("entry_no_price"), 0.0) or 0.0 for row in out_rows) / len(out_rows), 6)
    one_bucket_below = sum(1 for row in out_rows if row.get("truth_gap_below_strategy") == 1)
    return {
        "rows": len(out_rows),
        "closed_or_replay_closed_rows": closed,
        "supported_closed_rows": supported_closed,
        "supported_wins": outcomes["supported_win"],
        "supported_losses": outcomes["supported_loss"],
        "supported_pnl_usd": supported_pnl,
        "supported_win_rate": round(outcomes["supported_win"] / supported_closed, 4) if supported_closed else None,
        "blocked_would_win_rows": outcomes["blocked_would_win"],
        "blocked_would_lose_rows": outcomes["blocked_would_lose"],
        "pending_truth_rows": outcomes["pending_truth"],
        "avg_entry_no_price": avg_price,
        "truth_one_bucket_below_rows": one_bucket_below,
        "by_outcome_class": dict(sorted(outcomes.items())),
        "by_lane": dict(sorted(lanes.items())),
        "by_strategy": dict(sorted(strategies.items())),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "next_action": "collect read-only closeouts; do not promote until the lane has enough closed evidence",
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    paper_history_json: Path = PAPER_HISTORY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    current_payload = read_json(paper_json)
    history_payload = read_json(paper_history_json)
    out_rows = build_rows(current_payload, history_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_candidate_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "thresholds": {
            "cheap_no_max_price": CHEAP_NO_MAX_PRICE,
            "upper_no_strategies": sorted(UPPER_NO_STRATEGIES),
        },
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "paper_json": str(paper_json),
            "paper_history_json": str(paper_history_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Candidate Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only research candidates**. No promotion, no Telegram/live eligibility.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Supported closed: **{summary.get('supported_closed_rows')}**",
        f"- Supported W/L: **{summary.get('supported_wins')}/{summary.get('supported_losses')}**",
        f"- Supported PnL: **{summary.get('supported_pnl_usd')}**",
        f"- Blocked would-win / would-lose: **{summary.get('blocked_would_win_rows')}/{summary.get('blocked_would_lose_rows')}**",
        f"- Avg entry NO price: **{summary.get('avg_entry_no_price')}**",
        f"- Truth one bucket below: **{summary.get('truth_one_bucket_below_rows')}**",
        f"- By lane: `{summary.get('by_lane')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "| Outcome | Lane | ICAO | Date | Strategy | Bucket | Primary | Truth | NO entry | Permission |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {outcome} | {lane} | `{icao}` | {date} | {strategy} | {bucket} | {primary} | {truth} | {price} | {permission} |".format(
                outcome=row.get("outcome_class"),
                lane=row.get("lane"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                bucket=row.get("strategy_bucket"),
                primary=row.get("weather_primary_bucket"),
                truth=row.get("truth_bucket"),
                price=row.get("entry_no_price"),
                permission=row.get("paper_permission"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "candidate_class",
    "lane",
    "outcome_class",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "truth_bucket",
    "bucket_gap_above_primary",
    "truth_gap_below_strategy",
    "entry_no_price",
    "paper_permission",
    "paper_outcome",
    "paper_pnl_usd",
    "weather_brain_gate",
    "brain_verdict",
    "timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "candidate_bucket_source",
    "source_board",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_candidate_board(
    *,
    paper_json: Path = PAPER_JSON,
    paper_history_json: Path = PAPER_HISTORY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(paper_json=paper_json, paper_history_json=paper_history_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_candidate_board()
    summary = payload.get("summary") or {}
    print(
        "weather_market_inertia_candidate_board "
        f"rows={summary.get('rows')} "
        f"supported_closed={summary.get('supported_closed_rows')} "
        f"blocked_would_win={summary.get('blocked_would_win_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
