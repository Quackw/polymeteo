#!/usr/bin/env python3
"""Append-only closeout/replay for Today Strategy Desk rows.

This keeps the compact desk honest: every displayed NO/watch idea is stored,
then later matched to confirmed weather closeout. It is shadow-only and does
not place orders or alter live BUY/WAIT/NO strength.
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
from scripts.polymeteo_2_0_no_avoid_closeout import closeout_index, is_closeout_final, read_jsonl  # noqa: E402
from scripts.polymeteo_2_0_no_strategy_replay import no_profit  # noqa: E402


TODAY_DESK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
SOURCE_CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
HISTORY_JSONL = BASE_DIR / "data" / "polymeteo2_today_strategy_desk_history.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_desk_replay.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_desk_replay.md"
RISK_UNIT = 100.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference_date_iso(reference_date: Optional[str] = None) -> str:
    if reference_date:
        return reference_date
    return datetime.now(timezone.utc).date().isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) for row in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )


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
        parsed *= 100
    return f"{parsed:.1f}%"


def desk_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(round_half_up(row.get("bucket_c")) if row.get("bucket_c") is not None else ""),
        str(row.get("battle_side") or row.get("desk_action") or "WATCH").upper(),
    )


def normalize_today_rows(rows: Sequence[Mapping[str, Any]], *, seen_at_utc: str) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        bucket = round_half_up(row.get("bucket_c"))
        if not icao or not local_date or bucket is None:
            continue
        battle_side = str(row.get("battle_side") or "").upper()
        if battle_side not in {"NO", "WATCH", "WAIT", "OBSERVE"}:
            battle_side = "NO" if str(row.get("priority") or "") in {"high", "medium"} else "WATCH"
        output.append(
            {
                "mode": "shadow_only",
                "source": "today_strategy_desk",
                "candidate_key": "|".join((icao, local_date, str(bucket), battle_side)),
                "first_seen_at_utc": seen_at_utc,
                "last_seen_at_utc": seen_at_utc,
                "seen_count": 1,
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": local_date,
                "bucket_c": bucket,
                "battle_side": battle_side,
                "battle_label": row.get("battle_label"),
                "priority": row.get("priority"),
                "desk_action": row.get("desk_action"),
                "priority_score": row.get("priority_score"),
                "yes_probability": row.get("yes_probability"),
                "no_price": row.get("no_price"),
                "edge_pct": row.get("edge_pct"),
                "watch_instruction": row.get("watch_instruction"),
                "why_model_no": row.get("why_model_no"),
                "polymarket_url": row.get("polymarket_url"),
            }
        )
    return output


def merge_history(
    existing_rows: Sequence[Mapping[str, Any]],
    today_rows: Sequence[Mapping[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    merged: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {
        desk_key(row): dict(row) for row in existing_rows if desk_key(row)[0] and desk_key(row)[1] and desk_key(row)[2]
    }
    inserted = 0
    updated = 0
    for row in today_rows:
        key = desk_key(row)
        if key in merged:
            current = merged[key]
            first_seen = current.get("first_seen_at_utc") or row.get("first_seen_at_utc")
            seen_count = int(current.get("seen_count") or 0) + 1
            current.update(dict(row))
            current["first_seen_at_utc"] = first_seen
            current["seen_count"] = seen_count
            merged[key] = current
            updated += 1
        else:
            merged[key] = dict(row)
            inserted += 1
    rows = sorted(merged.values(), key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or ""), float(row.get("bucket_c") or 0.0)))
    return rows, {"inserted": inserted, "updated": updated, "total_history_rows": len(rows)}


def _is_closeout_eligible(row: Mapping[str, Any], *, reference_date: str) -> bool:
    local_date = str(row.get("local_date") or "")
    return bool(local_date) and local_date < reference_date


def classify_no_outcome(
    row: Mapping[str, Any],
    settlement_yes: Optional[bool],
    *,
    reference_date: str,
) -> str:
    if settlement_yes is None:
        return "missing_closeout" if _is_closeout_eligible(row, reference_date=reference_date) else "pending"
    edge = safe_float(row.get("edge_pct")) or 0.0
    if abs(edge) < 3.0:
        return "NO_neutral"
    return "NO_lose" if settlement_yes else "NO_win_real"


def close_replay_rows(
    history_rows: Sequence[Mapping[str, Any]],
    *,
    closeouts: Mapping[Tuple[str, str], Mapping[str, Any]],
    reference_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ref_date = reference_date_iso(reference_date)
    rows: List[Dict[str, Any]] = []
    for row in history_rows:
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        closeout = closeouts.get(key)
        fact_max = safe_float((closeout or {}).get("day_max")) if closeout else None
        fact_bucket = round_half_up(fact_max)
        bucket = round_half_up(row.get("bucket_c"))
        has_final = bool(closeout and is_closeout_final(closeout) and fact_bucket is not None and bucket is not None)
        settlement_yes: Optional[bool]
        if has_final:
            settlement_yes = fact_bucket == bucket
        else:
            settlement_yes = None

        battle_side = str(row.get("battle_side") or "WATCH").upper()
        no_outcome = (
            classify_no_outcome(row, settlement_yes, reference_date=ref_date)
            if battle_side == "NO"
            else None
        )
        watch_outcome = None
        if battle_side != "NO":
            if settlement_yes is None:
                watch_outcome = "pending" if not _is_closeout_eligible(row, reference_date=ref_date) else "missing_closeout"
            else:
                watch_outcome = "watch_yes_would_win" if settlement_yes else "watch_yes_would_lose"
        pnl = no_profit(row.get("no_price"), no_outcome, risk_unit=RISK_UNIT) if no_outcome else None
        item = dict(row)
        item.update(
            {
                "closeout_available": has_final,
                "closeout_status": (closeout or {}).get("audit_status") if closeout else None,
                "closeout_timestamp_utc": (closeout or {}).get("timestamp_utc") if closeout else None,
                "weather_fact_max_c": fact_max,
                "weather_fact_bucket_c": fact_bucket,
                "settlement_yes": settlement_yes,
                "desk_no_outcome": no_outcome,
                "desk_watch_outcome": watch_outcome,
                "risk_unit": RISK_UNIT,
                "pnl_per_100": pnl,
                "closeout_reference": "source_closeout_audit" if closeout else None,
            }
        )
        rows.append(item)
    return rows


def _unique(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    seen: set[Tuple[str, str, str, str]] = set()
    output: List[Mapping[str, Any]] = []
    for row in rows:
        key = desk_key(row)
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def summarize(
    rows: Sequence[Mapping[str, Any]],
    *,
    merge_stats: Mapping[str, int],
    reference_date: Optional[str] = None,
    raw_today_rows: int = 0,
    normalized_today_rows: int = 0,
    existing_history_rows: int = 0,
) -> Dict[str, Any]:
    ref_date = reference_date_iso(reference_date)
    unique_rows = _unique(rows)
    no_rows = [row for row in unique_rows if str(row.get("battle_side") or "").upper() == "NO"]
    closed_no = [row for row in no_rows if row.get("desk_no_outcome") in {"NO_win_real", "NO_lose", "NO_neutral"}]
    pnl_values = [safe_float(row.get("pnl_per_100")) or 0.0 for row in closed_no if safe_float(row.get("pnl_per_100")) is not None]
    eligible = [row for row in unique_rows if _is_closeout_eligible(row, reference_date=ref_date)]
    closed_eligible = [row for row in eligible if row.get("closeout_available")]
    by_city: Dict[str, Dict[str, Any]] = {}
    for row in unique_rows:
        icao = str(row.get("icao") or "")
        item = by_city.setdefault(
            icao,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "rows": 0,
                "no_wins": 0,
                "no_losses": 0,
                "pnl": 0.0,
            },
        )
        item["rows"] += 1
        item["pnl"] += safe_float(row.get("pnl_per_100")) or 0.0
        if row.get("desk_no_outcome") == "NO_win_real":
            item["no_wins"] += 1
        if row.get("desk_no_outcome") == "NO_lose":
            item["no_losses"] += 1
    for item in by_city.values():
        item["pnl"] = round(float(item["pnl"]), 2)
    return {
        "history_rows": len(unique_rows),
        "reference_date": ref_date,
        "merge": dict(merge_stats),
        "eligible_closeout_coverage": round(len(closed_eligible) / len(eligible), 4) if eligible else None,
        "closed_eligible": len(closed_eligible),
        "eligible": len(eligible),
        "pending_or_not_due": sum(1 for row in unique_rows if not _is_closeout_eligible(row, reference_date=ref_date)),
        "no_signals": len(no_rows),
        "closed_no_signals": len(closed_no),
        "total_pnl_per_100": round(sum(pnl_values), 2),
        "avg_pnl_per_closed_no": round(sum(pnl_values) / len(pnl_values), 2) if pnl_values else None,
        "by_priority": dict(Counter(str(row.get("priority") or "") for row in unique_rows)),
        "by_battle_side": dict(Counter(str(row.get("battle_side") or "") for row in unique_rows)),
        "by_no_outcome": dict(Counter(str(row.get("desk_no_outcome") or "") for row in unique_rows if row.get("desk_no_outcome"))),
        "by_watch_outcome": dict(Counter(str(row.get("desk_watch_outcome") or "") for row in unique_rows if row.get("desk_watch_outcome"))),
        "by_city": sorted(by_city.values(), key=lambda item: (-float(item["pnl"]), str(item["icao"]))),
        "quality": {
            "raw_today_rows": raw_today_rows,
            "normalized_today_rows": normalized_today_rows,
            "skipped_today_rows": max(0, raw_today_rows - normalized_today_rows),
            "existing_history_rows": existing_history_rows,
            "history_rows_after_merge": len(unique_rows),
            "eligible_rows": len(eligible),
            "closed_eligible_rows": len(closed_eligible),
            "pending_or_not_due": sum(1 for row in unique_rows if not _is_closeout_eligible(row, reference_date=ref_date)),
            "missing_eligible_rows": max(0, len(eligible) - len(closed_eligible)),
            "no_rows_without_price": sum(1 for row in no_rows if safe_float(row.get("no_price")) is None),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Today Desk Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. Stores desk signals, closes them later, and computes risk=100 NO PnL.",
        "",
        "## Summary",
        "",
        f"- History rows: **{summary.get('history_rows')}**",
        f"- Closeout coverage for due rows: **{pct(summary.get('eligible_closeout_coverage'))}** ({summary.get('closed_eligible')}/{summary.get('eligible')})",
        f"- NO signals: **{summary.get('closed_no_signals')} closed / {summary.get('no_signals')} total**",
        f"- Total NO PnL per risk=100: **{money(summary.get('total_pnl_per_100'))}**",
        f"- NO outcomes: `{summary.get('by_no_outcome')}`",
        f"- Watch outcomes: `{summary.get('by_watch_outcome')}`",
        "",
        "## Data Quality",
        "",
    ]
    quality = summary.get("quality") if isinstance(summary.get("quality"), Mapping) else {}
    if quality:
        lines.extend(
            [
                f"- Today rows raw/normalized: **{quality.get('raw_today_rows')} / {quality.get('normalized_today_rows')}**",
                f"- Today rows skipped: **{quality.get('skipped_today_rows')}**",
                f"- History rows before/after merge: **{quality.get('existing_history_rows')} / {quality.get('history_rows_after_merge')}**",
                f"- Eligible rows closed/missing: **{quality.get('closed_eligible_rows')} / {quality.get('missing_eligible_rows')}**",
                f"- Pending/not due: **{quality.get('pending_or_not_due')}**",
                f"- NO rows without price: **{quality.get('no_rows_without_price')}**",
                "",
            ]
        )
    lines.extend(
        [
        "## Desk Rows",
        "",
        "| Date | City | Bucket | Side | Priority | YES | NO | Outcome | PnL | Fact |",
        "|---|---|---:|---|---|---:|---:|---|---:|---:|",
        ]
    )
    for row in payload.get("rows") or []:
        outcome = row.get("desk_no_outcome") or row.get("desk_watch_outcome") or "pending"
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('battle_side')} | {row.get('priority')} | {pct(row.get('yes_probability'))} | "
            f"{pct(row.get('no_price'))} | {outcome} | {money(row.get('pnl_per_100'))} | "
            f"{row.get('weather_fact_bucket_c') if row.get('weather_fact_bucket_c') is not None else 'n/a'} |"
        )
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- Entry price is the desk snapshot NO price, not guaranteed executable fill.",
            "- Current-day/future-local rows remain pending and are not scored as proof.",
            "- This report measures whether the displayed desk was useful, not whether live execution was possible.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_today_desk_replay(
    *,
    today_desk_json: Path = TODAY_DESK_JSON,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    history_jsonl: Path = HISTORY_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    generated_at = now_utc()
    today_payload = read_json(today_desk_json, {})
    raw_today_rows = today_payload.get("rows") if isinstance(today_payload.get("rows"), list) else []
    today_rows = normalize_today_rows(raw_today_rows, seen_at_utc=generated_at)
    existing_history_rows = read_jsonl(history_jsonl)
    history_rows, merge_stats = merge_history(existing_history_rows, today_rows)
    write_jsonl(history_jsonl, history_rows)
    rows = close_replay_rows(history_rows, closeouts=closeout_index(read_jsonl(source_closeout_jsonl)))
    payload = {
        "generated_at_utc": generated_at,
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "today_strategy_desk": str(today_desk_json),
            "history_jsonl": str(history_jsonl),
            "source_closeout_audit": str(source_closeout_jsonl),
        },
        "summary": summarize(
            rows,
            merge_stats=merge_stats,
            raw_today_rows=len(raw_today_rows),
            normalized_today_rows=len(today_rows),
            existing_history_rows=len(existing_history_rows),
        ),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_today_desk_replay()
    summary = payload.get("summary") or {}
    print(
        "today_desk_replay "
        f"history={summary.get('history_rows')} "
        f"closed_no={summary.get('closed_no_signals')} "
        f"pnl={summary.get('total_pnl_per_100')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
