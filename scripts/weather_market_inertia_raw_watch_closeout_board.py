#!/usr/bin/env python3
"""Closeout scoreboard for market-inertia raw after-fact watch rows.

This board tracks the diagnostic `raw_after_fact_watch` lane separately from
strict/soft/live lanes. It preserves observed rows, joins truth when available,
and computes paper-only win/loss/PnL for evidence collection.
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
from core.project_thermal_core import infer_market_unit, market_bucket_for_c  # noqa: E402
from scripts.weather_brain_paper_trade_io import latest_truth_by_icao_date  # noqa: E402
from scripts.weather_brain_truth_audit import station_daily_truth_lookup  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.csv"

STAKE_USD = 1.0
SAMPLE_MILESTONES = (10, 25, 40)
RAW_WATCH_STATUSES = {"raw_after_fact_watch", "fast_quote_radar_watch"}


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
    return "|".join(
        [
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            "NO",
            str(bucket_int(row.get("strategy_bucket")) or ""),
        ]
    )


def pnl_for_no(*, win: bool | None, entry_no_price: float | None, stake_usd: float = STAKE_USD) -> float | None:
    if win is None or entry_no_price is None or entry_no_price <= 0:
        return None
    shares = stake_usd / entry_no_price
    exit_price = 1.0 if win else 0.0
    return round(shares * (exit_price - entry_no_price), 4)


def raw_watch_seed(row: Mapping[str, Any], generated_at_utc: str) -> dict[str, Any] | None:
    if str(row.get("watch_status") or "") not in RAW_WATCH_STATUSES:
        return None
    key = case_key(row)
    if not key.strip("|"):
        return None
    entry = safe_float(row.get("entry_no_price"))
    return {
        "raw_watch_case_key": key,
        "first_seen_at_utc": generated_at_utc,
        "last_seen_at_utc": generated_at_utc,
        "closeout_status": "pending_truth",
        "icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": bucket_int(row.get("strategy_bucket")),
        "weather_primary_bucket": bucket_int(row.get("weather_primary_bucket")),
        "bucket_gap_above_primary": bucket_int(row.get("bucket_gap_above_primary")),
        "entry_no_price": None if entry is None else round(entry, 6),
        "liquidity_snapshot_status": row.get("liquidity_snapshot_status"),
        "liquidity_snapshot_error": row.get("liquidity_snapshot_error"),
        "liquidity_snapshot_at_utc": row.get("liquidity_snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": safe_float(row.get("best_yes_ask")),
        "best_no_ask": safe_float(row.get("best_no_ask")),
        "yes_pool_size": safe_float(row.get("yes_pool_size")),
        "no_pool_size": safe_float(row.get("no_pool_size")),
        "paper_permission": row.get("paper_permission"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "watch_reason": row.get("watch_reason"),
        "watch_status": row.get("watch_status"),
        "lane": row.get("lane"),
        "quote_capture_status": row.get("quote_capture_status"),
        "quote_capture_blocker_reason": row.get("quote_capture_blocker_reason"),
        "fast_quote_radar_target_key": row.get("fast_quote_radar_target_key"),
        "read_only": True,
    }


def merge_history(current_rows: Sequence[Mapping[str, Any]], previous_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    current_keys = {
        str(row.get("raw_watch_case_key") or case_key(row))
        for row in current_rows
        if str(row.get("raw_watch_case_key") or case_key(row))
    }
    for row in rows(previous_payload):
        key = str(row.get("raw_watch_case_key") or case_key(row))
        if key:
            merged[key] = dict(row)
    for row in current_rows:
        key = str(row.get("raw_watch_case_key") or case_key(row))
        if not key:
            continue
        if key in merged:
            merged[key]["last_seen_at_utc"] = row.get("last_seen_at_utc") or merged[key].get("last_seen_at_utc")
            for field in (
                "paper_permission",
                "timing_label",
                "preflip_signal_status",
                "preflip_bucket_link_status",
                "quote_capture_status",
                "quote_capture_blocker_reason",
                "watch_status",
                "lane",
                "fast_quote_radar_target_key",
                "liquidity_snapshot_status",
                "liquidity_snapshot_error",
                "liquidity_snapshot_at_utc",
                "event_url",
                "yes_token_id",
                "no_token_id",
                "best_yes_ask",
                "best_no_ask",
                "yes_pool_size",
                "no_pool_size",
            ):
                if row.get(field) not in (None, ""):
                    merged[key][field] = row.get(field)
        else:
            merged[key] = dict(row)
    for key, row in merged.items():
        is_fast_radar = row.get("watch_status") == "fast_quote_radar_watch" or row.get("lane") == "fast_quote_radar"
        if (
            is_fast_radar
            and key not in current_keys
            and row.get("closeout_status") == "pending_truth"
            and row.get("quote_capture_status") == "cheap_no_visible"
        ):
            row["quote_capture_status"] = "stale_fast_quote_radar_watch"
            row["quote_capture_blocker_reason"] = "current fast radar no longer confirms live best NO ask"
    return list(merged.values())


def score_row(row: Mapping[str, Any], truth: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(row)
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    if truth_bucket is None:
        truth_max_c = safe_float(truth.get("truth_max_c"))
        unit = str(row.get("market_unit") or "").strip().upper()
        if unit not in {"C", "F"}:
            unit = infer_market_unit(row.get("icao"), row.get("strategy_bucket"))
        truth_bucket = market_bucket_for_c(truth_max_c, unit) if truth_max_c is not None else None
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    entry_price = safe_float(row.get("entry_no_price"))
    if not truth or truth_bucket is None or str(truth.get("audit_verdict") or "") == "pending_truth":
        outcome = "pending_truth"
        win = None
    elif strategy_bucket is None:
        outcome = "not_scored_no_bucket"
        win = None
    else:
        win = truth_bucket != strategy_bucket
        outcome = "raw_watch_win" if win else "raw_watch_loss"
    out.update(
        {
            "closeout_status": outcome,
            "truth_bucket": truth_bucket,
            "truth_max_c": safe_float(truth.get("truth_max_c")),
            "truth_source": truth.get("truth_source"),
            "truth_audit_verdict": truth.get("audit_verdict"),
            "truth_detected_at_utc": truth.get("detected_at_utc") or truth.get("snapshot_hour_utc"),
            "raw_watch_win": win,
            "paper_pnl_usd": pnl_for_no(win=win, entry_no_price=entry_price),
        }
    )
    return out


def build_scored_rows(
    *,
    early_watch_payload: Mapping[str, Any],
    truth_payload: Mapping[str, Any],
    previous_payload: Mapping[str, Any],
    generated_at_utc: str,
) -> list[dict[str, Any]]:
    seeds = [
        seed
        for row in rows(early_watch_payload)
        if (seed := raw_watch_seed(row, generated_at_utc)) is not None
    ]
    merged = merge_history(seeds, previous_payload)
    truth_by_key = latest_truth_by_icao_date(truth_payload)
    for key, fact in station_daily_truth_lookup().items():
        current = truth_by_key.get(key)
        current_verdict = str((current or {}).get("audit_verdict") or "")
        current_missing = not current or current_verdict == "pending_truth"
        if current_missing:
            truth_by_key[key] = fact
    scored = [
        score_row(row, truth_by_key.get((str(row.get("icao") or "").upper(), str(row.get("local_date") or "")), {}))
        for row in merged
    ]
    order = {"pending_truth": 0, "raw_watch_win": 1, "raw_watch_loss": 2, "not_scored_no_bucket": 3}
    scored.sort(key=lambda row: (order.get(str(row.get("closeout_status")), 9), str(row.get("icao")), str(row.get("local_date"))))
    return scored


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    statuses = Counter(str(row.get("closeout_status")) for row in out_rows)
    lanes = Counter(str(row.get("watch_status") or row.get("lane") or "unknown") for row in out_rows)
    closed = statuses["raw_watch_win"] + statuses["raw_watch_loss"]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in out_rows), 4)
    sample_stage = "collect_to_10"
    if closed >= 40:
        sample_stage = "review_40_closed"
    elif closed >= 25:
        sample_stage = "collect_to_40"
    elif closed >= 10:
        sample_stage = "collect_to_25"
    avg_entry = None
    if out_rows:
        prices = [safe_float(row.get("entry_no_price")) for row in out_rows]
        valid = [price for price in prices if price is not None]
        avg_entry = round(sum(valid) / len(valid), 6) if valid else None
    by_watch_status_closeout: dict[str, dict[str, Any]] = {}
    for watch_status in sorted(lanes):
        lane_rows = [row for row in out_rows if str(row.get("watch_status") or row.get("lane") or "unknown") == watch_status]
        lane_statuses = Counter(str(row.get("closeout_status")) for row in lane_rows)
        lane_closed = lane_statuses["raw_watch_win"] + lane_statuses["raw_watch_loss"]
        lane_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in lane_rows), 4)
        by_watch_status_closeout[watch_status] = {
            "rows": len(lane_rows),
            "closed_rows": lane_closed,
            "pending_truth_rows": lane_statuses["pending_truth"],
            "wins": lane_statuses["raw_watch_win"],
            "losses": lane_statuses["raw_watch_loss"],
            "win_rate": round(lane_statuses["raw_watch_win"] / lane_closed, 4) if lane_closed else None,
            "paper_pnl_usd": lane_pnl,
        }
    return {
        "rows": len(out_rows),
        "closed_rows": closed,
        "pending_truth_rows": statuses["pending_truth"],
        "wins": statuses["raw_watch_win"],
        "losses": statuses["raw_watch_loss"],
        "win_rate": round(statuses["raw_watch_win"] / closed, 4) if closed else None,
        "paper_pnl_usd": pnl,
        "sample_stage": sample_stage,
        "rows_to_10": max(10 - closed, 0),
        "rows_to_25": max(25 - closed, 0),
        "rows_to_40": max(40 - closed, 0),
        "sample_milestones": list(SAMPLE_MILESTONES),
        "avg_entry_no_price": avg_entry,
        "by_closeout_status": dict(sorted(statuses.items())),
        "by_watch_status": dict(sorted(lanes.items())),
        "by_watch_status_closeout": by_watch_status_closeout,
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "next_action": "wait for truth on pending raw-watch rows; keep separate from strict/soft/live",
    }


def build_payload(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    truth_json: Path = TRUTH_JSON,
    previous_json: Path = OUTPUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    early_payload = read_json(early_watch_json)
    truth_payload = read_json(truth_json)
    previous_payload = read_json(previous_json)
    out_rows = build_scored_rows(
        early_watch_payload=early_payload,
        truth_payload=truth_payload,
        previous_payload=previous_payload,
        generated_at_utc=generated,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_raw_watch_closeout_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "stake_usd": STAKE_USD,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "early_watch_json": str(early_watch_json),
            "truth_json": str(truth_json),
            "previous_json": str(previous_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Raw Watch Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only raw-watch closeout**. Separate from strict/soft/live.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Closed / pending: **{s.get('closed_rows')}/{s.get('pending_truth_rows')}**",
        f"- Wins / losses: **{s.get('wins')}/{s.get('losses')}**",
        f"- Win rate: **{s.get('win_rate')}**",
        f"- Paper PnL: **{s.get('paper_pnl_usd')}**",
        f"- Sample stage: **{s.get('sample_stage')}**",
        f"- Rows to 10/25/40: **{s.get('rows_to_10')}/{s.get('rows_to_25')}/{s.get('rows_to_40')}**",
        f"- Avg entry NO: **{s.get('avg_entry_no_price')}**",
        f"- By status: `{s.get('by_closeout_status')}`",
        f"- By watch status: `{s.get('by_watch_status')}`",
        f"- By watch status closeout: `{s.get('by_watch_status_closeout')}`",
        "",
        "| Status | ICAO | Date | Bucket | Primary | Truth | NO entry | PnL | First seen |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('closeout_status')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | {row.get('truth_bucket')} | "
            f"{row.get('entry_no_price')} | {row.get('paper_pnl_usd')} | {row.get('first_seen_at_utc')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "raw_watch_case_key",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "closeout_status",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "entry_no_price",
    "liquidity_snapshot_status",
    "liquidity_snapshot_error",
    "liquidity_snapshot_at_utc",
    "event_url",
    "yes_token_id",
    "no_token_id",
    "best_yes_ask",
    "best_no_ask",
    "yes_pool_size",
    "no_pool_size",
    "truth_bucket",
    "truth_max_c",
    "truth_source",
    "truth_audit_verdict",
    "truth_detected_at_utc",
    "raw_watch_win",
    "paper_pnl_usd",
    "paper_permission",
    "timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "weather_brain_gate",
    "watch_reason",
    "watch_status",
    "lane",
    "quote_capture_status",
    "quote_capture_blocker_reason",
    "fast_quote_radar_target_key",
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


def run_weather_market_inertia_raw_watch_closeout_board(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    truth_json: Path = TRUTH_JSON,
    previous_json: Path = OUTPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(early_watch_json=early_watch_json, truth_json=truth_json, previous_json=previous_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_raw_watch_closeout_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_raw_watch_closeout_board "
        f"rows={s.get('rows')} closed={s.get('closed_rows')} "
        f"wins={s.get('wins')} losses={s.get('losses')} pnl={s.get('paper_pnl_usd')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
