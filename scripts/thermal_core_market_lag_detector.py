#!/usr/bin/env python3
"""Detect market lag against printed thermal-core buckets.

Read-only: no orders and no live flags.  This is the dedicated detector for
cases where the settlement/source bucket is already printed while Polymarket
still offers a cheap YES on that bucket or overprices a neighbor.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_market_lag_detector.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_market_lag_detector.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_market_lag_detector.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def rows_from_payload(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def side_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("thermal_core_corridor_price"), safe_float(row.get("fresh_price"), safe_float(row.get("price"))))


def lag_strength(row: Mapping[str, Any]) -> tuple[str, str]:
    price = side_price(row)
    decision = str(row.get("thermal_core_corridor_decision") or "")
    timing = str(row.get("opportunity_timing") or "")
    blockers = [str(item) for item in (row.get("thermal_core_corridor_blockers") or [])]
    if timing == "missed_repricing_too_late":
        return "missed_too_late", "market already repriced below tradable floor"
    if price is None:
        return "quote_missing", "no fresh side price"
    if decision == "pass_live_corridor" and price <= 0.18:
        return "strong_lag", "printed bucket is cheap enough for micro-live review"
    if decision == "pass_live_corridor":
        return "medium_lag", "printed bucket passes corridor but price is not ultra-cheap"
    if any("price_above" in blocker for blocker in blockers) or price > 0.35:
        return "too_expensive", "market has mostly caught up"
    if any("upper_neighbor_not_overpriced" in blocker for blocker in blockers):
        return "weak_lag", "printed bucket cheapness lacks neighbor mispricing"
    return "blocked_lag", str(row.get("thermal_core_corridor_reason") or "blocked by live proof")


def build_rows(source_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in source_rows:
        if str(row.get("thermal_core_label") or "") != "confirmed_bucket_lag":
            continue
        strength, reason = lag_strength(row)
        price = side_price(row)
        upper_yes = safe_float(row.get("thermal_core_upper_neighbor_yes_probability"))
        output.append(
            {
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city") or row.get("icao"),
                "local_date": row.get("local_date"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "market_unit": row.get("market_unit") or row.get("bucket_unit"),
                "price": price,
                "lag_strength": strength,
                "lag_reason": reason,
                "decision": row.get("thermal_core_corridor_decision"),
                "permission": row.get("thermal_core_corridor_permission"),
                "actual_market_bucket": row.get("actual_market_bucket"),
                "current_market_bucket": row.get("current_market_bucket"),
                "upper_neighbor_bucket": row.get("thermal_core_upper_neighbor_bucket"),
                "upper_neighbor_yes": upper_yes,
                "score": row.get("thermal_core_corridor_score"),
                "opportunity_timing": row.get("opportunity_timing"),
                "actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
                "model_spread_c": row.get("model_spread_c"),
                "reason": row.get("thermal_core_corridor_reason"),
                "polymarket_url": row.get("polymarket_url"),
            }
        )
    output.sort(
        key=lambda row: (
            {
                "strong_lag": 0,
                "medium_lag": 1,
                "weak_lag": 2,
                "blocked_lag": 3,
                "too_expensive": 4,
                "missed_too_late": 5,
                "quote_missing": 6,
            }.get(str(row.get("lag_strength")), 9),
            float(row.get("price") if row.get("price") is not None else 99.0),
            str(row.get("icao") or ""),
        )
    )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "rows": len(rows),
        "by_strength": dict(Counter(str(row.get("lag_strength")) for row in rows)),
        "live_ready_lag": sum(1 for row in rows if row.get("lag_strength") in {"strong_lag", "medium_lag"}),
        "missed_too_late": sum(1 for row in rows if row.get("lag_strength") == "missed_too_late"),
        "too_expensive": sum(1 for row in rows if row.get("lag_strength") == "too_expensive"),
    }


def build_payload(*, input_json: Path = INPUT_JSON, generated_at_utc: Optional[str] = None) -> Dict[str, Any]:
    payload = read_json(input_json, {})
    rows = build_rows(rows_from_payload(payload if isinstance(payload, Mapping) else {}))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_market_lag_detector",
        "read_only": True,
        "source_paths": {"thermal_core_live_corridor": str(input_json)},
        "summary": summarize(rows),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Market Lag Detector",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only market-lag detector**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Live-ready lag rows: **{summary.get('live_ready_lag')}**",
        f"- By strength: `{summary.get('by_strength')}`",
        "",
        "| Strength | City | Bucket | Price | Upper YES | Decision | Reason |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('lag_strength')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} {row.get('market_unit') or ''} | {row.get('price')} | "
            f"{row.get('upper_neighbor_yes')} | {row.get('decision')} | {row.get('lag_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_market_lag_detector(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") or [],
        [
            "lag_strength",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "market_unit",
            "price",
            "upper_neighbor_yes",
            "decision",
            "permission",
            "opportunity_timing",
            "actual_temp_age_min",
            "model_spread_c",
            "lag_reason",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_market_lag_detector()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_market_lag_detector "
        f"rows={summary.get('rows')} "
        f"live_ready={summary.get('live_ready_lag')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
