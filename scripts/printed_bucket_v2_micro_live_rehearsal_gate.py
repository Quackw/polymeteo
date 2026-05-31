#!/usr/bin/env python3
"""Read-only micro-live rehearsal gate for printed_bucket_market_lag_v2.

This is deliberately not a live order gate. It is the last rehearsal layer
between the helicopter/paper-first evidence and any future real-money review.
It answers: which printed-bucket v2 pairs are clean enough to rehearse with the
same constraints a tiny live trade would face, and why the rest are still watch.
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
PAPER_FIRST_JSON = ANALYSIS_DIR / "weather_core_paper_first_simulator.json"
PROMOTION_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
OUTPUT_JSON = ANALYSIS_DIR / "printed_bucket_v2_micro_live_rehearsal_gate.json"
OUTPUT_MD = ANALYSIS_DIR / "printed_bucket_v2_micro_live_rehearsal_gate.md"

TARGET_STRATEGY = "printed_bucket_market_lag_v2"
TARGET_SIDE = "YES"
MIN_REHEARSAL_ENTRY_PRICE = 0.05
MAX_REHEARSAL_ENTRY_PRICE = 0.25
MIN_FUTURE_QUOTE_POINTS = 3
MIN_PAPER_PNL_USD = 1.0
ALLOWED_SOURCE_GRADES = {"A", "B"}
PROMOTION_BUCKETS_ALLOWED = {"watch_priority", "paper_first_candidate"}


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


def promotion_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        out[pair_key(row)] = row
    return out


def blockers_for(row: Mapping[str, Any], promotion_row: Mapping[str, Any] | None) -> list[str]:
    blockers: list[str] = []
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    entry = safe_float(row.get("entry_price"))
    pnl = safe_float(row.get("paper_pnl_usd"))
    future_points = int(row.get("future_quote_points") or 0)
    source_grade = str(row.get("source_grade") or "").upper()
    promotion_bucket = str((promotion_row or {}).get("promotion_bucket") or "")

    if strategy != TARGET_STRATEGY:
        blockers.append("not_printed_bucket_market_lag_v2")
    if side != TARGET_SIDE:
        blockers.append("not_yes_side")
    if promotion_bucket not in PROMOTION_BUCKETS_ALLOWED:
        blockers.append(f"promotion_bucket_not_allowed:{promotion_bucket or 'missing'}")
    if source_grade not in ALLOWED_SOURCE_GRADES:
        blockers.append(f"source_grade_not_allowed:{source_grade or 'missing'}")
    if row.get("trade_quality") != "paper_win":
        blockers.append(f"paper_quality_not_win:{row.get('trade_quality')}")
    if not row.get("realistic_entry"):
        blockers.append("not_realistic_entry")
    if entry is None:
        blockers.append("missing_entry_price")
    elif entry < MIN_REHEARSAL_ENTRY_PRICE:
        blockers.append(f"entry_too_dusty:{entry:.4f}<{MIN_REHEARSAL_ENTRY_PRICE:.2f}")
    elif entry > MAX_REHEARSAL_ENTRY_PRICE:
        blockers.append(f"entry_above_rehearsal_cap:{entry:.4f}>{MAX_REHEARSAL_ENTRY_PRICE:.2f}")
    if future_points < MIN_FUTURE_QUOTE_POINTS:
        blockers.append(f"not_enough_quote_path:{future_points}<{MIN_FUTURE_QUOTE_POINTS}")
    if pnl is None:
        blockers.append("missing_paper_pnl")
    elif pnl < MIN_PAPER_PNL_USD:
        blockers.append(f"paper_pnl_too_small:{pnl:.4f}<{MIN_PAPER_PNL_USD:.2f}")
    return blockers


def classify_row(row: Mapping[str, Any], promotion_row: Mapping[str, Any] | None) -> dict[str, Any]:
    blockers = blockers_for(row, promotion_row)
    promotion_bucket = str((promotion_row or {}).get("promotion_bucket") or "")
    if not blockers:
        verdict = "ready_rehearsal"
        next_action = "allow paper/micro-live rehearsal only; no real order permission from this report"
    elif any(blocker.startswith("source_grade_not_allowed") for blocker in blockers):
        verdict = "source_blocked"
        next_action = "fix or downgrade source before any rehearsal"
    elif "not_realistic_entry" in blockers or any(blocker.startswith("entry_") for blocker in blockers):
        verdict = "watch_price_shape"
        next_action = "keep collecting quote path until entry appears in realistic band"
    else:
        verdict = "watch_only"
        next_action = "keep collecting evidence; do not rehearse yet"
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket_c": row.get("bucket_c"),
        "source_grade": row.get("source_grade"),
        "promotion_bucket": promotion_bucket or None,
        "entry_price": row.get("entry_price"),
        "exit_price": row.get("exit_price"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "future_quote_points": row.get("future_quote_points"),
        "trade_quality": row.get("trade_quality"),
        "outcome": row.get("outcome"),
        "verdict": verdict,
        "blockers": blockers,
        "next_action": next_action,
    }


def build_payload(
    *,
    paper_first_json: Path = PAPER_FIRST_JSON,
    promotion_json: Path = PROMOTION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper = read_json(paper_first_json)
    promotion = read_json(promotion_json)
    promo_by_pair = promotion_lookup(promotion)
    rows: list[dict[str, Any]] = []
    for row in paper.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("strategy") or "") != TARGET_STRATEGY:
            continue
        if str(row.get("side") or "").upper() != TARGET_SIDE:
            continue
        rows.append(classify_row(row, promo_by_pair.get(pair_key(row))))
    rows.sort(
        key=lambda row: (
            row.get("verdict") != "ready_rehearsal",
            -(safe_float(row.get("paper_pnl_usd")) or -999.0),
            str(row.get("icao") or ""),
        )
    )
    by_verdict = Counter(str(row.get("verdict")) for row in rows)
    by_blocker = Counter(blocker for row in rows for blocker in row.get("blockers", []))
    ready_rows = [row for row in rows if row.get("verdict") == "ready_rehearsal"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "printed_bucket_v2_micro_live_rehearsal_gate",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(rows),
            "ready_rehearsal": len(ready_rows),
            "watch_or_blocked": len(rows) - len(ready_rows),
            "by_verdict": dict(by_verdict),
            "top_blockers": dict(by_blocker.most_common(10)),
            "ready_icaos": [str(row.get("icao")) for row in ready_rows],
        },
        "thresholds": {
            "target_strategy": TARGET_STRATEGY,
            "target_side": TARGET_SIDE,
            "min_rehearsal_entry_price": MIN_REHEARSAL_ENTRY_PRICE,
            "max_rehearsal_entry_price": MAX_REHEARSAL_ENTRY_PRICE,
            "min_future_quote_points": MIN_FUTURE_QUOTE_POINTS,
            "min_paper_pnl_usd": MIN_PAPER_PNL_USD,
            "allowed_source_grades": sorted(ALLOWED_SOURCE_GRADES),
            "promotion_buckets_allowed": sorted(PROMOTION_BUCKETS_ALLOWED),
        },
        "rows": rows,
        "source_paths": {
            "paper_first_json": str(paper_first_json),
            "promotion_json": str(promotion_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Printed Bucket v2 Micro-Live Rehearsal Gate",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only rehearsal gate**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Ready rehearsal: **{s.get('ready_rehearsal')}**",
        f"- Watch/blocked: **{s.get('watch_or_blocked')}**",
        f"- Ready ICAOs: `{s.get('ready_icaos')}`",
        f"- Top blockers: `{s.get('top_blockers')}`",
        "",
        "| Verdict | ICAO | Bucket | Entry | PnL | Source | Blockers | Next action |",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {verdict} | `{icao}` | {bucket} | {entry} | {pnl} | {source} | {blockers} | {next_action} |".format(
                verdict=row.get("verdict"),
                icao=row.get("icao"),
                bucket=row.get("bucket_c"),
                entry=row.get("entry_price"),
                pnl=row.get("paper_pnl_usd"),
                source=row.get("source_grade"),
                blockers=blockers,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def run_printed_bucket_v2_micro_live_rehearsal_gate(
    *,
    paper_first_json: Path = PAPER_FIRST_JSON,
    promotion_json: Path = PROMOTION_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(paper_first_json=paper_first_json, promotion_json=promotion_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_printed_bucket_v2_micro_live_rehearsal_gate()
    s = payload["summary"]
    print(
        "printed_bucket_v2_micro_live_rehearsal_gate "
        f"rows={s['rows']} ready={s['ready_rehearsal']} "
        f"watch_or_blocked={s['watch_or_blocked']}"
    )


if __name__ == "__main__":
    main()
