#!/usr/bin/env python3
"""Paper-first simulator for weather-core helicopter watch-priority rows.

This is the bridge from "we saw a helicopter" to "could a bot have traded it".
It uses the evidence queue and promotion matrix, but remains read-only: no real
orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PROMOTION_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_paper_first_simulator.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_paper_first_simulator.md"

STAKE_USD = 1.0
MIN_REALISTIC_ENTRY_PRICE = 0.01
MAX_REALISTIC_ENTRY_PRICE = 0.25
TAKE_PROFIT_PRICE = 0.90
STOP_PRICE = 0.02
PROMOTION_BUCKETS_ALLOWED = {"watch_priority", "paper_first_candidate"}
HISTORICAL_BACKFILL_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO", "confirmed_bucket_lag"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def promotion_pairs(promotion_payload: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    for row in promotion_payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("promotion_bucket") or "") not in PROMOTION_BUCKETS_ALLOWED:
            continue
        out.add(pair_key(row))
    return out


def selection_reason(row: Mapping[str, Any], promoted_pairs: set[tuple[str, str, str]]) -> str | None:
    pair = pair_key(row)
    if pair in promoted_pairs:
        return "current_promotion_pair"
    if str(row.get("strategy") or "") in HISTORICAL_BACKFILL_STRATEGIES:
        return "historical_strategy_backfill"
    return None


def simulated_exit(row: Mapping[str, Any]) -> tuple[float | None, str]:
    max_price = safe_float(row.get("max_future_price"))
    last_price = safe_float(row.get("last_future_price"))
    outcome = str(row.get("outcome") or "")
    if max_price is not None and max_price >= TAKE_PROFIT_PRICE:
        return TAKE_PROFIT_PRICE, "take_profit"
    if outcome == "helicopter" and max_price is not None:
        return max_price, "helicopter_mark"
    if outcome == "died":
        return max(last_price if last_price is not None else 0.0, 0.0), "died_exit"
    if last_price is not None:
        return last_price, "mark_to_last"
    return None, "open_no_quote"


def simulate_row(row: Mapping[str, Any]) -> dict[str, Any]:
    entry = safe_float(row.get("entry_price_used"))
    if entry is None:
        entry = safe_float(row.get("entry_price"))
    exit_price, exit_policy = simulated_exit(row)
    future_points = int(row.get("future_quote_points") or 0)
    realistic_entry = (
        entry is not None
        and MIN_REALISTIC_ENTRY_PRICE <= entry <= MAX_REALISTIC_ENTRY_PRICE
        and future_points >= 2
    )
    shares = (STAKE_USD / entry) if entry and entry > 0 else 0.0
    pnl = (shares * ((exit_price or 0.0) - entry)) if entry is not None and exit_price is not None and shares else None
    if not realistic_entry:
        trade_quality = "not_realistic_entry"
    elif pnl is not None and pnl > 0:
        trade_quality = "paper_win"
    elif pnl is not None:
        trade_quality = "paper_loss_or_flat"
    else:
        trade_quality = "paper_open"
    return {
        "paper_trade_id": "|".join(
            [
                str(row.get("evidence_id") or ""),
                "paper_first",
            ]
        ),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket_c": row.get("bucket_c"),
        "source_grade": row.get("source_grade"),
        "outcome": row.get("outcome"),
        "entry_price": entry,
        "exit_price": exit_price,
        "exit_policy": exit_policy,
        "stake_usd": STAKE_USD,
        "shares": round(shares, 6) if shares else 0.0,
        "paper_pnl_usd": round(pnl, 4) if pnl is not None else None,
        "max_future_price": row.get("max_future_price"),
        "move_from_entry_to_max": row.get("move_from_entry_to_max"),
        "future_quote_points": future_points,
        "realistic_entry": realistic_entry,
        "trade_quality": trade_quality,
    }


def build_payload(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    promotion_json: Path = PROMOTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    evidence = read_json(evidence_json)
    promotion = read_json(promotion_json)
    pairs = promotion_pairs(promotion)
    rows = []
    for row in evidence.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        why = selection_reason(row, pairs)
        if why is None:
            continue
        simulated = simulate_row(row)
        simulated["selection_reason"] = why
        rows.append(simulated)
    by_quality = Counter(str(row.get("trade_quality")) for row in rows)
    by_strategy = Counter(str(row.get("strategy")) for row in rows)
    by_selection_reason = Counter(str(row.get("selection_reason")) for row in rows)
    realistic_rows = [row for row in rows if row.get("realistic_entry")]
    closed_realistic = [row for row in realistic_rows if row.get("paper_pnl_usd") is not None]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd")) or 0.0 for row in closed_realistic), 4)
    wins = sum(1 for row in closed_realistic if (safe_float(row.get("paper_pnl_usd")) or 0.0) > 0)
    losses = sum(1 for row in closed_realistic if (safe_float(row.get("paper_pnl_usd")) or 0.0) <= 0)
    rows.sort(
        key=lambda row: (
            row.get("trade_quality") != "paper_win",
            -(safe_float(row.get("paper_pnl_usd")) or -999.0),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_paper_first_simulator",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(rows),
            "realistic_entries": len(realistic_rows),
            "closed_realistic_entries": len(closed_realistic),
            "wins": wins,
            "losses_or_flat": losses,
            "paper_pnl_usd": pnl,
            "by_quality": dict(by_quality),
            "by_strategy": dict(by_strategy),
            "by_selection_reason": dict(by_selection_reason),
            "promotion_pairs": len(pairs),
        },
        "rows": rows,
        "thresholds": {
            "stake_usd": STAKE_USD,
            "min_realistic_entry_price": MIN_REALISTIC_ENTRY_PRICE,
            "max_realistic_entry_price": MAX_REALISTIC_ENTRY_PRICE,
            "take_profit_price": TAKE_PROFIT_PRICE,
            "stop_price": STOP_PRICE,
        },
        "source_paths": {
            "evidence_json": str(evidence_json),
            "promotion_json": str(promotion_json),
        },
        "policy": {
            "promotion_buckets_allowed": sorted(PROMOTION_BUCKETS_ALLOWED),
            "historical_backfill_strategies": sorted(HISTORICAL_BACKFILL_STRATEGIES),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Paper-First Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper simulation**. No real orders.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Realistic entries: **{s.get('realistic_entries')}**",
        f"- Closed realistic: **{s.get('closed_realistic_entries')}**",
        f"- Wins/loss-flat: **{s.get('wins')} / {s.get('losses_or_flat')}**",
        f"- Paper PnL: **{s.get('paper_pnl_usd')}**",
        "",
        "| Quality | ICAO | Strategy | Side | Entry | Exit | PnL | Outcome |",
        "|---|---:|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {quality} | `{icao}` | {strategy} | {side} | {entry} | {exit} | {pnl} | {outcome} |".format(
                quality=row.get("trade_quality"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                entry=row.get("entry_price"),
                exit=row.get("exit_price"),
                pnl=row.get("paper_pnl_usd"),
                outcome=row.get("outcome"),
            )
        )
    return "\n".join(lines) + "\n"


def run_weather_core_paper_first_simulator(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    promotion_json: Path = PROMOTION_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(evidence_json=evidence_json, promotion_json=promotion_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_weather_core_paper_first_simulator()
    s = payload["summary"]
    print(
        "weather_core_paper_first_simulator "
        f"rows={s['rows']} realistic={s['realistic_entries']} "
        f"wins={s['wins']} losses={s['losses_or_flat']} pnl={s['paper_pnl_usd']}"
    )


if __name__ == "__main__":
    main()
