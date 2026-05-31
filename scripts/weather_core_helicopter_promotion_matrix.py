#!/usr/bin/env python3
"""Promotion matrix for weather-core watch candidates that became helicopters.

This report turns the evidence queue into an operator map:
which city+strategy pairs are ready for paper-first promotion, which stay watch,
and which are blocked by source/risk. It is read-only and never places orders.
"""

from __future__ import annotations

import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.md"

MIN_PAPER_HELICOPTERS = 2
MIN_PAPER_RATE = 0.45
MIN_WATCH_RATE = 0.30
SOURCE_BLOCK_GRADES = {"D", "U", "unknown", ""}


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


def group_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def promotion_decision(row: Mapping[str, Any]) -> tuple[str, str]:
    source_grade = str(row.get("source_grade") or "unknown")
    total = int(row.get("total") or 0)
    helicopters = int(row.get("helicopters") or 0)
    helicopter_rate = safe_float(row.get("helicopter_rate")) or 0.0
    died_rate = safe_float(row.get("died_rate")) or 0.0
    avg_move = safe_float(row.get("avg_helicopter_move")) or 0.0
    if source_grade in SOURCE_BLOCK_GRADES:
        return "source_blocked", f"source grade {source_grade} is not trusted for promotion"
    if helicopters >= MIN_PAPER_HELICOPTERS and helicopter_rate >= MIN_PAPER_RATE and died_rate <= 0.45:
        return "paper_first_candidate", "repeat helicopters with acceptable dead rate; paper-first only"
    if helicopters >= 1 and helicopter_rate >= MIN_WATCH_RATE:
        return "watch_priority", "pattern exists, but sample or hit rate is not ready for paper promotion"
    if avg_move >= 0.30:
        return "watch_learning", "partial repricing exists; keep collecting"
    if total:
        return "do_not_promote_yet", "too many dead/pending rows versus helicopters"
    return "no_evidence", "no scored evidence"


def build_payload(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    evidence = read_json(evidence_json)
    grouped: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in evidence.get("rows") or []:
        if isinstance(row, Mapping):
            grouped[group_key(row)].append(row)

    rows: list[dict[str, Any]] = []
    for (icao, strategy, side), items in sorted(grouped.items()):
        if not icao or not strategy or not side:
            continue
        total = len(items)
        helicopters = [row for row in items if row.get("outcome") == "helicopter"]
        died = [row for row in items if row.get("outcome") == "died"]
        pending = [row for row in items if row.get("outcome") in {"pending_quote_path", "developing_or_partial"}]
        moves = [safe_float(row.get("move_from_entry_to_max")) for row in helicopters]
        moves = [move for move in moves if move is not None]
        entry_prices = [safe_float(row.get("entry_price_used")) for row in helicopters]
        entry_prices = [price for price in entry_prices if price is not None]
        source_grades = [str(row.get("source_grade") or "unknown") for row in items]
        source_grade = sorted(source_grades, key=lambda grade: (grade in SOURCE_BLOCK_GRADES, grade))[0] if source_grades else "unknown"
        payload = {
            "icao": icao,
            "city": next((row.get("city") for row in items if row.get("city")), None),
            "strategy": strategy,
            "side": side,
            "source_grade": source_grade,
            "total": total,
            "helicopters": len(helicopters),
            "died": len(died),
            "pending_or_developing": len(pending),
            "helicopter_rate": round(len(helicopters) / total, 4) if total else 0.0,
            "died_rate": round(len(died) / total, 4) if total else 0.0,
            "avg_helicopter_move": round(sum(moves) / len(moves), 4) if moves else None,
            "max_helicopter_move": round(max(moves), 4) if moves else None,
            "best_entry_price": min(entry_prices) if entry_prices else None,
        }
        decision, reason = promotion_decision(payload)
        payload["promotion_bucket"] = decision
        payload["promotion_reason"] = reason
        rows.append(payload)

    priority = {
        "paper_first_candidate": 0,
        "watch_priority": 1,
        "watch_learning": 2,
        "source_blocked": 3,
        "do_not_promote_yet": 4,
        "no_evidence": 5,
    }
    rows.sort(
        key=lambda row: (
            priority.get(str(row.get("promotion_bucket")), 99),
            -(safe_float(row.get("helicopter_rate")) or 0.0),
            -(safe_float(row.get("avg_helicopter_move")) or 0.0),
        )
    )
    by_bucket: dict[str, int] = {}
    for row in rows:
        bucket = str(row.get("promotion_bucket"))
        by_bucket[bucket] = by_bucket.get(bucket, 0) + 1
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_helicopter_promotion_matrix",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(rows),
            "by_promotion_bucket": by_bucket,
            "paper_first_candidates": [row["icao"] for row in rows if row.get("promotion_bucket") == "paper_first_candidate"],
            "watch_priority": [row["icao"] for row in rows if row.get("promotion_bucket") == "watch_priority"],
        },
        "rows": rows,
        "thresholds": {
            "min_paper_helicopters": MIN_PAPER_HELICOPTERS,
            "min_paper_rate": MIN_PAPER_RATE,
            "min_watch_rate": MIN_WATCH_RATE,
        },
        "source_paths": {"evidence_json": str(evidence_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Helicopter Promotion Matrix",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. Paper-first means simulation/evidence only, not real-money.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Paper-first candidates: `{s.get('paper_first_candidates')}`",
        f"- Watch priority: `{s.get('watch_priority')}`",
        "",
        "| Bucket | ICAO | Strategy | Side | Hit | Dead | Avg move | Reason |",
        "|---|---:|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {bucket} | `{icao}` | {strategy} | {side} | {hit:.1f}% ({h}/{t}) | {dead:.1f}% | {move} | {reason} |".format(
                bucket=row.get("promotion_bucket"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                hit=(safe_float(row.get("helicopter_rate")) or 0.0) * 100.0,
                h=row.get("helicopters"),
                t=row.get("total"),
                dead=(safe_float(row.get("died_rate")) or 0.0) * 100.0,
                move=row.get("avg_helicopter_move"),
                reason=row.get("promotion_reason"),
            )
        )
    return "\n".join(lines) + "\n"


def run_helicopter_promotion_matrix(
    *,
    evidence_json: Path = EVIDENCE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(evidence_json=evidence_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_helicopter_promotion_matrix()
    print(
        "weather_core_helicopter_promotion_matrix "
        f"rows={payload['summary']['rows']} "
        f"paper_first={payload['summary']['paper_first_candidates']} "
        f"watch={payload['summary']['watch_priority']}"
    )


if __name__ == "__main__":
    main()
