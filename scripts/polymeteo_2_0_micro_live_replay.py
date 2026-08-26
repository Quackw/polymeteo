#!/usr/bin/env python3
"""Replay manually logged micro-live entries against confirmed closeout facts.

This is analytics-only. It does not execute trades and does not change live
BUY/WAIT/NO strength.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from trading.project_micro_live_entries import MICRO_LIVE_ENTRIES_JSONL  # noqa: E402
from scripts.polymeteo_2_0_no_avoid_closeout import closeout_index, is_closeout_final, read_jsonl  # noqa: E402


SOURCE_CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_micro_live_replay.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_micro_live_replay.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference_date_iso(reference_date: Optional[str] = None) -> str:
    if reference_date:
        return reference_date
    return datetime.now(timezone.utc).date().isoformat()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def money(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"${parsed:,.2f}"


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1:
        parsed *= 100.0
    return f"{parsed:.1f}%"


def entry_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str, str]:
    return (
        str(row.get("timestamp_utc") or ""),
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(round_half_up(row.get("bucket_c")) if row.get("bucket_c") is not None else ""),
        str(row.get("side") or "").upper(),
    )


def _unique(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    seen: set[Tuple[str, str, str, str, str]] = set()
    output: List[Mapping[str, Any]] = []
    for row in rows:
        key = entry_key(row)
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def _is_closeout_eligible(row: Mapping[str, Any], *, reference_date: str) -> bool:
    local_date = str(row.get("local_date") or "")
    return bool(local_date) and local_date < reference_date


def is_real_live_entry(row: Mapping[str, Any]) -> bool:
    if row.get("paper_execution") is True or row.get("no_auto_execution") is True:
        return False
    if row.get("real_polymarket_order_sent") is True:
        return True
    return str(row.get("mode") or "").lower() in {"auto_bot_live", "manual_live", "live"}


def compact_trade_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "bucket_c": row.get("bucket_c"),
        "side": row.get("side"),
        "price": row.get("price"),
        "stake_usd": row.get("stake_usd"),
        "timestamp_utc": row.get("timestamp_utc"),
        "micro_outcome": row.get("micro_outcome"),
        "pnl_usd": row.get("pnl_usd"),
        "polymarket_order_status": row.get("polymarket_order_status"),
        "polymarket_order_status_raw": row.get("polymarket_order_status_raw"),
    }


def trade_pnl(side: Any, price: Any, stake: Any, settlement_yes: Optional[bool]) -> Optional[float]:
    if settlement_yes is None:
        return None
    side_text = str(side or "").upper()
    parsed_price = safe_float(price)
    parsed_stake = safe_float(stake)
    if side_text not in {"YES", "NO"} or parsed_price is None or parsed_stake is None:
        return None
    if not (0.0 < parsed_price < 1.0) or parsed_stake <= 0:
        return None
    side_won = settlement_yes if side_text == "YES" else not settlement_yes
    if side_won:
        return round(parsed_stake / parsed_price - parsed_stake, 2)
    return round(-parsed_stake, 2)


def classify_outcome(row: Mapping[str, Any], settlement_yes: Optional[bool], *, reference_date: str) -> str:
    if settlement_yes is None:
        return "missing_closeout" if _is_closeout_eligible(row, reference_date=reference_date) else "pending"
    side = str(row.get("side") or "").upper()
    if side == "YES":
        return "YES_win" if settlement_yes else "YES_lose"
    if side == "NO":
        return "NO_lose" if settlement_yes else "NO_win"
    return "unknown_side"


def close_entry_rows(
    entries: Sequence[Mapping[str, Any]],
    *,
    closeouts: Mapping[Tuple[str, str], Mapping[str, Any]],
    reference_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ref_date = reference_date_iso(reference_date)
    rows: List[Dict[str, Any]] = []
    for row in entries:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        closeout = closeouts.get((icao, local_date))
        bucket = round_half_up(row.get("bucket_c"))
        fact_max = safe_float((closeout or {}).get("day_max")) if closeout else None
        fact_bucket = round_half_up(fact_max)
        has_final = bool(closeout and is_closeout_final(closeout) and bucket is not None and fact_bucket is not None)
        settlement_yes: Optional[bool] = fact_bucket == bucket if has_final else None
        outcome = classify_outcome(row, settlement_yes, reference_date=ref_date)
        pnl = trade_pnl(row.get("side"), row.get("price"), row.get("stake_usd"), settlement_yes)
        item = dict(row)
        item.update(
            {
                "closeout_available": has_final,
                "closeout_status": (closeout or {}).get("audit_status") if closeout else None,
                "closeout_timestamp_utc": (closeout or {}).get("timestamp_utc") if closeout else None,
                "weather_fact_max_c": fact_max,
                "weather_fact_bucket_c": fact_bucket,
                "settlement_yes": settlement_yes,
                "micro_outcome": outcome,
                "pnl_usd": pnl,
                "roi_on_stake": round(pnl / float(row.get("stake_usd")), 4)
                if pnl is not None and safe_float(row.get("stake_usd"))
                else None,
                "closeout_reference": "source_closeout_audit" if closeout else None,
            }
        )
        rows.append(item)
    return rows


def summarize(
    rows: Sequence[Mapping[str, Any]],
    *,
    reference_date: Optional[str] = None,
    input_entries_read: Optional[int] = None,
) -> Dict[str, Any]:
    ref_date = reference_date_iso(reference_date)
    unique_rows = _unique(rows)
    closed = [row for row in unique_rows if row.get("micro_outcome") in {"YES_win", "YES_lose", "NO_win", "NO_lose"}]
    pending = [row for row in unique_rows if row.get("micro_outcome") == "pending"]
    missing = [row for row in unique_rows if row.get("micro_outcome") == "missing_closeout"]
    pnl_values = [safe_float(row.get("pnl_usd")) or 0.0 for row in closed if safe_float(row.get("pnl_usd")) is not None]
    stake_values = [safe_float(row.get("stake_usd")) or 0.0 for row in closed if safe_float(row.get("stake_usd")) is not None]
    by_side = Counter(str(row.get("side") or "").upper() for row in unique_rows)
    by_outcome = Counter(str(row.get("micro_outcome") or "") for row in unique_rows)
    real_live = [row for row in unique_rows if is_real_live_entry(row)]
    real_live_closed = [
        row for row in real_live if row.get("micro_outcome") in {"YES_win", "YES_lose", "NO_win", "NO_lose"}
    ]
    real_live_open = [
        row for row in real_live if row.get("micro_outcome") in {"pending", "missing_closeout"}
    ]
    real_live_pnl = round(sum(safe_float(row.get("pnl_usd")) or 0.0 for row in real_live_closed), 2)
    real_live_closed_stake = round(sum(safe_float(row.get("stake_usd")) or 0.0 for row in real_live_closed), 2)
    real_live_open_stake = round(sum(safe_float(row.get("stake_usd")) or 0.0 for row in real_live_open), 2)
    real_live_filled = [
        row for row in real_live if str(row.get("polymarket_order_status") or "").lower() == "filled"
    ]
    open_entries = [
        {
            "icao": row.get("icao"),
            "city": row.get("city") or row.get("icao"),
            "local_date": row.get("local_date"),
            "bucket_c": row.get("bucket_c"),
            "side": row.get("side"),
            "price": row.get("price"),
            "stake_usd": row.get("stake_usd"),
            "timestamp_utc": row.get("timestamp_utc"),
            "status": row.get("micro_outcome"),
        }
        for row in unique_rows
        if row.get("micro_outcome") in {"pending", "missing_closeout"}
    ]
    closed_entries = [
        {
            "icao": row.get("icao"),
            "city": row.get("city") or row.get("icao"),
            "local_date": row.get("local_date"),
            "bucket_c": row.get("bucket_c"),
            "side": row.get("side"),
            "price": row.get("price"),
            "stake_usd": row.get("stake_usd"),
            "micro_outcome": row.get("micro_outcome"),
            "pnl_usd": row.get("pnl_usd"),
        }
        for row in closed
    ]
    real_live_by_city: Dict[str, Dict[str, Any]] = {}
    real_live_grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in real_live:
        real_live_grouped[str(row.get("icao") or "").upper()].append(row)
    for icao, values in real_live_grouped.items():
        city_closed = [
            row for row in values if row.get("micro_outcome") in {"YES_win", "YES_lose", "NO_win", "NO_lose"}
        ]
        city_open = [row for row in values if row.get("micro_outcome") in {"pending", "missing_closeout"}]
        city_pnl = sum(safe_float(row.get("pnl_usd")) or 0.0 for row in city_closed)
        city_stake = sum(safe_float(row.get("stake_usd")) or 0.0 for row in city_closed)
        real_live_by_city[icao] = {
            "entries": len(values),
            "closed": len(city_closed),
            "open": len(city_open),
            "pnl_usd": round(city_pnl, 2),
            "roi_on_stake": round(city_pnl / city_stake, 4) if city_stake else None,
            "by_outcome": dict(Counter(str(row.get("micro_outcome") or "") for row in values)),
            "by_polymarket_order_status": dict(
                Counter(str(row.get("polymarket_order_status") or "unknown") for row in values)
            ),
        }
    by_city: Dict[str, Dict[str, Any]] = {}
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in unique_rows:
        grouped[str(row.get("icao") or "").upper()].append(row)
    for icao, values in grouped.items():
        city_closed = [row for row in values if row.get("micro_outcome") in {"YES_win", "YES_lose", "NO_win", "NO_lose"}]
        city_pnl = sum(safe_float(row.get("pnl_usd")) or 0.0 for row in city_closed)
        city_stake = sum(safe_float(row.get("stake_usd")) or 0.0 for row in city_closed)
        by_city[icao] = {
            "entries": len(values),
            "closed": len(city_closed),
            "pnl_usd": round(city_pnl, 2),
            "roi_on_stake": round(city_pnl / city_stake, 4) if city_stake else None,
            "by_outcome": dict(Counter(str(row.get("micro_outcome") or "") for row in values)),
        }
    total_pnl = round(sum(pnl_values), 2)
    total_stake = round(sum(stake_values), 2)
    return {
        "reference_date": ref_date,
        "entries": len(unique_rows),
        "closed": len(closed),
        "pending": len(pending),
        "missing_closeout": len(missing),
        "total_stake_usd": total_stake,
        "total_pnl_usd": total_pnl,
        "roi_on_stake": round(total_pnl / total_stake, 4) if total_stake else None,
        "by_side": dict(by_side),
        "by_outcome": dict(by_outcome),
        "by_city": by_city,
        "real_live": {
            "entries": len(real_live),
            "closed": len(real_live_closed),
            "open": len(real_live_open),
            "filled": len(real_live_filled),
            "closed_stake_usd": real_live_closed_stake,
            "open_stake_usd": real_live_open_stake,
            "total_pnl_usd": real_live_pnl,
            "roi_on_closed_stake": round(real_live_pnl / real_live_closed_stake, 4)
            if real_live_closed_stake
            else None,
            "worst_case_open_pnl_usd": round(-real_live_open_stake, 2),
            "by_outcome": dict(Counter(str(row.get("micro_outcome") or "") for row in real_live)),
            "by_polymarket_order_status": dict(
                Counter(str(row.get("polymarket_order_status") or "unknown") for row in real_live)
            ),
            "by_execution_status": dict(
                Counter(str(row.get("execution_status") or "unknown") for row in real_live)
            ),
            "by_city": real_live_by_city,
            "open_entries": [compact_trade_row(row) for row in real_live_open[:20]],
            "recent_closed_entries": [compact_trade_row(row) for row in real_live_closed[-20:]],
            "closeout_gap_entries": [
                compact_trade_row(row)
                for row in real_live
                if row.get("micro_outcome") == "missing_closeout"
            ][:20],
        },
        "open_entries": open_entries[:20],
        "recent_closed_entries": closed_entries[-20:],
        "quality": {
            "input_entries_read": len(unique_rows) if input_entries_read is None else input_entries_read,
            "unique_entries": len(unique_rows),
            "duplicate_entries_removed": max(0, (len(unique_rows) if input_entries_read is None else input_entries_read) - len(unique_rows)),
            "pending_entries": len(pending),
            "missing_closeout_entries": len(missing),
            "closed_entries": len(closed),
            "rows_without_icao": sum(1 for row in unique_rows if not str(row.get("icao") or "").strip()),
            "rows_without_local_date": sum(1 for row in unique_rows if not str(row.get("local_date") or "").strip()),
            "rows_without_bucket": sum(1 for row in unique_rows if round_half_up(row.get("bucket_c")) is None),
            "rows_with_invalid_price_or_stake": sum(
                1
                for row in unique_rows
                if safe_float(row.get("price")) is None or safe_float(row.get("stake_usd")) is None
            ),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Micro Live Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **manual logging / analytics only**. No live execution.",
        "",
        "## Summary",
        "",
        f"- Entries: **{summary.get('entries', 0)}**",
        f"- Closed: **{summary.get('closed', 0)}**",
        f"- Pending: **{summary.get('pending', 0)}**",
        f"- Missing closeout: **{summary.get('missing_closeout', 0)}**",
        f"- Stake closed: **{money(summary.get('total_stake_usd'))}**",
        f"- PnL: **{money(summary.get('total_pnl_usd'))}**",
        f"- ROI on stake: **{pct(summary.get('roi_on_stake'))}**",
        f"- Outcomes: `{summary.get('by_outcome', {})}`",
        "",
        "## Real Live Orders",
        "",
    ]
    real_live = summary.get("real_live") if isinstance(summary.get("real_live"), Mapping) else {}
    if real_live:
        lines.extend(
            [
                f"- Real live entries: **{real_live.get('entries', 0)}**",
                f"- Closed: **{real_live.get('closed', 0)}**",
                f"- Open / missing closeout: **{real_live.get('open', 0)}**",
                f"- Filled: **{real_live.get('filled', 0)}**",
                f"- Closed stake: **{money(real_live.get('closed_stake_usd'))}**",
                f"- Real live PnL: **{money(real_live.get('total_pnl_usd'))}**",
                f"- ROI on closed stake: **{pct(real_live.get('roi_on_closed_stake'))}**",
                f"- Open stake: **{money(real_live.get('open_stake_usd'))}**",
                f"- Worst-case open PnL: **{money(real_live.get('worst_case_open_pnl_usd'))}**",
                f"- Outcomes: `{real_live.get('by_outcome', {})}`",
                f"- CLOB statuses: `{real_live.get('by_polymarket_order_status', {})}`",
                "",
                "| City | Date | Bucket | Side | Price | Stake | Outcome | PnL | CLOB |",
                "|---|---|---:|---|---:|---:|---|---:|---|",
            ]
        )
        for row in real_live.get("recent_closed_entries") or []:
            lines.append(
                f"| {row.get('city')} / {row.get('icao')} | {row.get('local_date')} | {row.get('bucket_c')} | "
                f"{row.get('side')} | {pct(row.get('price'))} | {money(row.get('stake_usd'))} | "
                f"{row.get('micro_outcome')} | {money(row.get('pnl_usd'))} | {row.get('polymarket_order_status')} |"
            )
        if not real_live.get("recent_closed_entries"):
            lines.append("| — | — | — | — | — | — | нет закрытых real-live входов | — | — |")
        lines.append("")
    else:
        lines.extend(["- Real live entries: **0**", ""])
    lines.extend(
        [
        "## Data Quality",
        "",
        ]
    )
    quality = summary.get("quality") if isinstance(summary.get("quality"), Mapping) else {}
    if quality:
        lines.extend(
            [
                f"- Input entries read: **{quality.get('input_entries_read')}**",
                f"- Unique entries: **{quality.get('unique_entries')}**",
                f"- Duplicates removed: **{quality.get('duplicate_entries_removed')}**",
                f"- Missing closeout entries: **{quality.get('missing_closeout_entries')}**",
                f"- Invalid price/stake rows: **{quality.get('rows_with_invalid_price_or_stake')}**",
                f"- Missing fields: ICAO **{quality.get('rows_without_icao')}**, date **{quality.get('rows_without_local_date')}**, bucket **{quality.get('rows_without_bucket')}**",
                "",
            ]
        )
    lines.extend(
        [
        "## Open Entries",
        "",
        "| City | Date | Bucket | Side | Price | Stake | Status |",
        "|---|---|---:|---|---:|---:|---|",
        ]
    )
    for row in summary.get("open_entries") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('local_date')} | {row.get('bucket_c')} | "
            f"{row.get('side')} | {pct(row.get('price'))} | {money(row.get('stake_usd'))} | {row.get('status')} |"
        )
    if not summary.get("open_entries"):
        lines.append("| — | — | — | — | — | — | нет открытых micro-live входов |")
    lines.extend(
        [
        "",
        "## Recent Closed",
        "",
        "| City | Date | Bucket | Side | Price | Stake | Outcome | PnL |",
        "|---|---|---:|---|---:|---:|---|---:|",
        ]
    )
    for row in summary.get("recent_closed_entries") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('local_date')} | {row.get('bucket_c')} | "
            f"{row.get('side')} | {pct(row.get('price'))} | {money(row.get('stake_usd'))} | "
            f"{row.get('micro_outcome')} | {money(row.get('pnl_usd'))} |"
        )
    if not summary.get("recent_closed_entries"):
        lines.append("| — | — | — | — | — | — | нет закрытых micro-live входов | — |")
    lines.extend(
        [
        "",
        "## By City",
        "",
        "| City | Entries | Closed | PnL | ROI | Outcomes |",
        "|---|---:|---:|---:|---:|---|",
        ]
    )
    by_city = summary.get("by_city") if isinstance(summary.get("by_city"), dict) else {}
    for icao, row in sorted(by_city.items()):
        lines.append(
            f"| {icao} | {row.get('entries', 0)} | {row.get('closed', 0)} | "
            f"{money(row.get('pnl_usd'))} | {pct(row.get('roi_on_stake'))} | "
            f"`{row.get('by_outcome', {})}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_micro_live_replay(
    *,
    entries_jsonl: Path = MICRO_LIVE_ENTRIES_JSONL,
    closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    entries = read_jsonl(entries_jsonl)
    rows = close_entry_rows(
        entries,
        closeouts=closeout_index(read_jsonl(closeout_jsonl)),
        reference_date=reference_date,
    )
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "manual_micro_live_analytics_only",
        "schema_version": 1,
        "source_paths": {
            "entries": str(entries_jsonl),
            "closeout": str(closeout_jsonl),
        },
        "summary": summarize(rows, reference_date=reference_date, input_entries_read=len(entries)),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_micro_live_replay()
    summary = payload.get("summary") or {}
    print(
        "micro_live_replay "
        f"entries={summary.get('entries', 0)} closed={summary.get('closed', 0)} "
        f"pnl={summary.get('total_pnl_usd')} report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
