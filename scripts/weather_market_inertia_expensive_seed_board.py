#!/usr/bin/env python3
"""Read-only board for upper-NO rows rejected by expensive seed prices.

This board explains why the fast quote radar is not even polling many fresh
upper-NO rows. It does not fetch markets, promote rows, send Telegram, change
live flags, change risk, or place orders.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_market_inertia_fast_quote_radar import (  # noqa: E402
    PAPER_JSON,
    SEED_NO_MAX_PRICE,
    bucket_int,
    entry_no_price,
    local_date_fresh,
    primary_bucket,
    read_json,
    rows,
    safe_float,
    target_reject_reason,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_expensive_seed_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_expensive_seed_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_expensive_seed_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def price_band(price: float | None) -> str:
    if price is None:
        return "missing"
    if price <= SEED_NO_MAX_PRICE:
        return "targetable"
    if price < 0.25:
        return "expensive_soft"
    if price < 0.75:
        return "expensive_mid"
    if price < 0.95:
        return "expensive_high"
    return "repriced_extreme"


def timing_group(row: Mapping[str, Any]) -> str:
    permission = str(row.get("paper_permission") or "")
    timing = str(row.get("paper_timing_label") or row.get("timing_label") or "")
    signal = str(row.get("preflip_signal_status") or "")
    diagnostic = str(row.get("diagnostic_blocker_reason_group") or "")
    if permission == "paper_blocked_after_fact_market_moved" or diagnostic == "after_fact_market_already_moved":
        return "after_fact_market_moved"
    if timing == "late_hold":
        return "late_hold"
    if timing == "entry_window":
        return "entry_window"
    if timing == "watch_only":
        return "watch_only"
    if timing == "too_early_preheat":
        return "too_early_preheat"
    if signal == "cancelled":
        return "cancelled_other"
    return timing or "unknown"


def likely_cause(row: Mapping[str, Any], price: float | None, gap: int | None) -> str:
    timing = timing_group(row)
    if timing in {"after_fact_market_moved", "late_hold"}:
        return "arrived_late_or_after_reprice"
    if price is not None and price >= 0.95:
        return "market_already_prices_no_as_safe"
    if gap is not None and gap >= 4:
        return "wide_upper_bucket_market_not_disputed"
    if timing in {"watch_only", "cancelled_other"}:
        return "signal_cancelled_before_tradeable_watch"
    if timing == "entry_window":
        return "entry_window_but_price_not_cheap"
    return "review_price_vs_bucket"


def expensive_seed_row(row: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any] | None:
    if target_reject_reason(row, generated_at_utc) != "seed_no_price_too_high":
        return None
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    gap = strategy_bucket - primary if strategy_bucket is not None and primary is not None else None
    price = entry_no_price(row)
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "bucket_gap_above_primary": gap,
        "seed_no_price": None if price is None else round(float(price), 6),
        "seed_price_band": price_band(price),
        "timing_group": timing_group(row),
        "likely_cause": likely_cause(row, price, gap),
        "paper_permission": row.get("paper_permission"),
        "paper_timing_label": row.get("paper_timing_label") or row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "price_context_candidate_bucket_source": row.get("price_context_candidate_bucket_source"),
        "entry_price": safe_float(row.get("entry_price")),
        "entry_price_source": row.get("entry_price_source"),
        "entry_price_defaulted": bool(row.get("entry_price_defaulted")),
        "read_only": True,
    }


def build_rows(paper_payload: Mapping[str, Any], generated_at_utc: str | None) -> list[dict[str, Any]]:
    out = [item for row in rows(paper_payload) if (item := expensive_seed_row(row, generated_at_utc))]
    out.sort(
        key=lambda row: (
            str(row.get("likely_cause")),
            -float(row.get("seed_no_price") or 0.0),
            str(row.get("icao")),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]], paper_payload: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any]:
    by_timing = Counter(str(row.get("timing_group")) for row in out_rows)
    by_cause = Counter(str(row.get("likely_cause")) for row in out_rows)
    by_band = Counter(str(row.get("seed_price_band")) for row in out_rows)
    top_icaos = Counter(str(row.get("icao")) for row in out_rows)
    fresh_upper = 0
    for row in rows(paper_payload):
        if (
            str(row.get("strategy") or "") in {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
            and str(row.get("side") or "").upper() == "NO"
            and local_date_fresh(row, generated_at_utc)
        ):
            fresh_upper += 1
    return {
        "rows": len(out_rows),
        "fresh_upper_no_rows": fresh_upper,
        "seed_no_max_price": SEED_NO_MAX_PRICE,
        "by_timing_group": dict(by_timing.most_common(12)),
        "by_likely_cause": dict(by_cause.most_common(12)),
        "by_seed_price_band": dict(by_band.most_common(12)),
        "top_icaos": [icao for icao, _ in top_icaos.most_common(12)],
        "next_action": "inspect arrived_late_or_after_reprice first; do not loosen live or price gates from this board",
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    out_rows = build_rows(paper_payload, generated)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_expensive_seed_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows, paper_payload, generated),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "orders_sent_by_this_board": 0,
        },
        "source_paths": {"paper_json": str(paper_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Expensive Seed Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only expensive-seed diagnosis**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Fresh upper-NO rows: **{s.get('fresh_upper_no_rows')}**",
        f"- By timing: `{s.get('by_timing_group')}`",
        f"- By likely cause: `{s.get('by_likely_cause')}`",
        f"- By price band: `{s.get('by_seed_price_band')}`",
        f"- Top ICAOs: `{s.get('top_icaos')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Cause | Timing | ICAO | Date | Bucket | Primary | Gap | Seed NO | Permission |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('likely_cause')} | {row.get('timing_group')} | `{row.get('icao')}` | "
            f"{row.get('local_date')} | {row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | "
            f"{row.get('bucket_gap_above_primary')} | {row.get('seed_no_price')} | {row.get('paper_permission')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "seed_no_price",
    "seed_price_band",
    "timing_group",
    "likely_cause",
    "paper_permission",
    "paper_timing_label",
    "preflip_signal_status",
    "diagnostic_blocker_reason_group",
    "weather_brain_gate",
    "brain_verdict",
    "preflip_bucket_link_status",
    "price_context_candidate_bucket_source",
    "entry_price",
    "entry_price_source",
    "entry_price_defaulted",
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


def run_weather_market_inertia_expensive_seed_board(
    *,
    paper_json: Path = PAPER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(paper_json=paper_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_expensive_seed_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_expensive_seed_board "
        f"rows={s.get('rows')} "
        f"late={s.get('by_likely_cause', {}).get('arrived_late_or_after_reprice', 0)} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
