#!/usr/bin/env python3
"""Read-only probability-surface worklist for strict evidence blockers.

This report narrows probability-surface diagnostics to rows already blocked by
the strict evidence-quality board. It joins bucket probability, market, and
observed-trace context without changing model logic, gates, paper permissions,
Telegram, risk, or live flags.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_brain_strict_evidence_quality_board.json"
SOURCE_FRESHNESS_JSON = ANALYSIS_DIR / "weather_brain_strict_source_freshness_worklist.json"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_probability_surface_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_probability_surface_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_probability_surface_worklist.csv"

CSV_FIELDS = [
    "rank",
    "priority",
    "probability_surface_state",
    "surface_repair_lane",
    "next_safe_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "evidence_status",
    "evidence_gaps",
    "strategy_bucket",
    "observed_bucket",
    "observed_vs_strategy_bucket_delta",
    "nowcast_replay_readiness",
    "probability_method",
    "herbie_surface_status",
    "herbie_surface_local_date",
    "surface_concentration",
    "surface_entropy",
    "surface_width",
    "best_bucket",
    "best_probability",
    "strategy_bucket_probability",
    "strategy_bucket_market_verdict",
    "strategy_bucket_market_yes_price",
    "strategy_probability_gap",
    "core_confidence",
    "probability_summary",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def as_float(value: Any) -> float | None:
    if value in (None, "", "n/a", "—"):
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def as_int(value: Any) -> int | None:
    parsed = as_float(value)
    return int(round(parsed)) if parsed is not None else None


def split_tokens(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        if isinstance(value, list):
            out.update(as_text(item) for item in value if as_text(item))
            continue
        text = as_text(value)
        if not text:
            continue
        out.update(part.strip() for part in text.replace(";", "|").split("|") if part.strip())
    return out


def row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (as_text(row.get("icao")).upper(), as_text(row.get("local_date")))


def strategy_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (*row_key(row), as_text(row.get("strategy")))


def index_latest(source_rows: Iterable[Mapping[str, Any]], *, by_strategy: bool = False) -> dict[tuple[str, ...], Mapping[str, Any]]:
    out: dict[tuple[str, ...], Mapping[str, Any]] = {}
    for row in source_rows:
        key = strategy_key(row) if by_strategy else row_key(row)
        if key[0] and key[1]:
            out[key] = row
    return out


def core_market_index(source_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str, int], Mapping[str, Any]]:
    out: dict[tuple[str, str, int], Mapping[str, Any]] = {}
    for row in source_rows:
        bucket = as_int(row.get("bucket"))
        icao, local_date = row_key(row)
        if icao and local_date and bucket is not None:
            out[(icao, local_date, bucket)] = row
    return out


def probability_for_bucket(bucket_row: Mapping[str, Any], bucket: int | None) -> float | None:
    if bucket is None:
        return None
    probabilities = bucket_row.get("probabilities")
    if isinstance(probabilities, Mapping):
        return as_float(probabilities.get(str(bucket)) if str(bucket) in probabilities else probabilities.get(bucket))
    return None


def surface_state(bucket_row: Mapping[str, Any], evidence_gaps: set[str]) -> str:
    method = as_text(bucket_row.get("probability_method"))
    herbie_status = as_text(bucket_row.get("herbie_surface_status"))
    if method == "herbie_probability_surface" and herbie_status == "matched_current_local_date":
        return "current_herbie_surface"
    if method == "fallback_forecast_bucket_normal" and herbie_status == "stale_local_date_available":
        return "fallback_stale_herbie_surface"
    if method == "fallback_forecast_bucket_normal":
        return "fallback_probability_surface"
    if "fallback_probability_surface" in evidence_gaps:
        return "fallback_probability_surface"
    return "surface_unknown"


def repair_lane(state: str, strategy_probability: float | None, replay_readiness: str) -> str:
    if replay_readiness == "nowcast_replay_blocks_strategy_bucket":
        return "observed_trace_blocks_strategy_probability"
    if state == "fallback_stale_herbie_surface":
        return "refresh_current_herbie_probability_surface"
    if state == "fallback_probability_surface":
        return "replace_fallback_probability_surface"
    if strategy_probability is not None and strategy_probability < 0.20:
        return "strategy_bucket_probability_too_low"
    return "probability_surface_watch"


def priority_for(lane: str) -> str:
    if lane in {
        "observed_trace_blocks_strategy_probability",
        "refresh_current_herbie_probability_surface",
        "replace_fallback_probability_surface",
    }:
        return "P1"
    if lane == "strategy_bucket_probability_too_low":
        return "P2"
    return "P3"


def next_safe_action(lane: str) -> str:
    if lane == "observed_trace_blocks_strategy_probability":
        return "keep strict blocked until observed bucket catches up or strategy bucket is re-selected"
    if lane == "refresh_current_herbie_probability_surface":
        return "refresh current-date Herbie/model probability surface before strict paper promotion"
    if lane == "replace_fallback_probability_surface":
        return "replace fallback-only probability surface before strict paper promotion"
    if lane == "strategy_bucket_probability_too_low":
        return "keep row review-only until strategy bucket probability strengthens"
    return "keep probability surface under watch; do not change strict gates"


def compact_row(
    evidence: Mapping[str, Any],
    *,
    rank: int,
    source_row: Mapping[str, Any] | None,
    bucket_row: Mapping[str, Any] | None,
    market_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    source_row = source_row or {}
    bucket_row = bucket_row or {}
    market_row = market_row or {}
    evidence_gaps = split_tokens(evidence.get("evidence_gaps"))
    strategy_bucket = as_int(evidence.get("strategy_bucket") or source_row.get("strategy_bucket"))
    observed_bucket = as_int(source_row.get("observed_bucket"))
    replay_readiness = as_text(source_row.get("nowcast_replay_readiness"))
    strategy_probability = probability_for_bucket(bucket_row, strategy_bucket)
    if strategy_probability is None:
        strategy_probability = as_float(market_row.get("core_probability"))
    best_probability = as_float(bucket_row.get("best_probability"))
    state = surface_state(bucket_row, evidence_gaps)
    lane = repair_lane(state, strategy_probability, replay_readiness)

    return {
        "rank": rank,
        "priority": priority_for(lane),
        "probability_surface_state": state,
        "surface_repair_lane": lane,
        "next_safe_action": next_safe_action(lane),
        "icao": evidence.get("icao"),
        "city": evidence.get("city") or bucket_row.get("city"),
        "local_date": evidence.get("local_date"),
        "strategy": evidence.get("strategy"),
        "evidence_status": evidence.get("evidence_status"),
        "evidence_gaps": evidence.get("evidence_gaps"),
        "strategy_bucket": strategy_bucket,
        "observed_bucket": observed_bucket,
        "observed_vs_strategy_bucket_delta": source_row.get("observed_vs_strategy_bucket_delta"),
        "nowcast_replay_readiness": replay_readiness,
        "probability_method": bucket_row.get("probability_method") or evidence.get("probability_method"),
        "herbie_surface_status": bucket_row.get("herbie_surface_status"),
        "herbie_surface_local_date": bucket_row.get("herbie_surface_local_date"),
        "surface_concentration": bucket_row.get("surface_concentration"),
        "surface_entropy": bucket_row.get("surface_entropy"),
        "surface_width": bucket_row.get("surface_width"),
        "best_bucket": bucket_row.get("best_bucket"),
        "best_probability": best_probability,
        "strategy_bucket_probability": strategy_probability,
        "strategy_bucket_market_verdict": market_row.get("market_verdict"),
        "strategy_bucket_market_yes_price": market_row.get("market_yes_price"),
        "strategy_probability_gap": (
            None if best_probability is None or strategy_probability is None else round(best_probability - strategy_probability, 6)
        ),
        "core_confidence": bucket_row.get("core_confidence") or evidence.get("core_confidence"),
        "probability_summary": bucket_row.get("probability_summary"),
    }


def build_payload() -> dict[str, Any]:
    evidence_payload = read_json(EVIDENCE_JSON)
    source_payload = read_json(SOURCE_FRESHNESS_JSON)
    bucket_payload = read_json(BUCKET_PROBABILITY_JSON)
    market_payload = read_json(CORE_VS_MARKET_JSON)

    evidence_rows = [
        row
        for row in rows(evidence_payload)
        if "fallback_probability_surface" in split_tokens(row.get("evidence_gaps"))
        or as_text(row.get("probability_method")).startswith("fallback_")
        or as_text(row.get("preflip_probability_method")).startswith("fallback_")
    ]
    source_by_strategy = index_latest(rows(source_payload), by_strategy=True)
    bucket_by_key = index_latest(rows(bucket_payload))
    market_by_bucket = core_market_index(rows(market_payload))

    work_rows = []
    for idx, row in enumerate(evidence_rows[:50], start=1):
        key = row_key(row)
        skey = strategy_key(row)
        strategy_bucket = as_int(row.get("strategy_bucket") or source_by_strategy.get(skey, {}).get("strategy_bucket"))
        work_rows.append(
            compact_row(
                row,
                rank=idx,
                source_row=source_by_strategy.get(skey),
                bucket_row=bucket_by_key.get(key),
                market_row=market_by_bucket.get((key[0], key[1], strategy_bucket or -999)),
            )
        )

    by_state = Counter(as_text(row.get("probability_surface_state")) for row in work_rows)
    by_lane = Counter(as_text(row.get("surface_repair_lane")) for row in work_rows)
    by_priority = Counter(as_text(row.get("priority")) for row in work_rows)
    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_probability_surface_worklist",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "gate_changes": False,
        "source_paths": {
            "evidence": str(EVIDENCE_JSON),
            "source_freshness": str(SOURCE_FRESHNESS_JSON),
            "bucket_probability": str(BUCKET_PROBABILITY_JSON),
            "core_vs_market": str(CORE_VS_MARKET_JSON),
        },
        "summary": {
            "evidence_source_generated_at_utc": evidence_payload.get("generated_at_utc"),
            "probability_rows": len(work_rows),
            "by_priority": dict(by_priority.most_common()),
            "by_probability_surface_state": dict(by_state.most_common()),
            "by_surface_repair_lane": dict(by_lane.most_common()),
            "next_action": "refresh/replace fallback probability surface only after observed trace and source evidence support the strategy bucket",
        },
        "rows": work_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Probability Surface Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes, no gate changes.",
        "",
        f"- Probability rows: **{s.get('probability_rows')}**",
        f"- Priorities: `{s.get('by_priority')}`",
        f"- Surface states: `{s.get('by_probability_surface_state')}`",
        f"- Repair lanes: `{s.get('by_surface_repair_lane')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | Priority | ICAO | Strategy | Surface | Lane | Strategy probability | Next action |",
        "|---:|---|---|---|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {priority} | `{icao}` | {strategy} | {surface} | {lane} | {prob} | {action} |".format(
                rank=row.get("rank"),
                priority=row.get("priority"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                surface=row.get("probability_surface_state"),
                lane=row.get("surface_repair_lane"),
                prob=row.get("strategy_bucket_probability"),
                action=row.get("next_safe_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    s = payload["summary"]
    print(
        "weather_brain_strict_probability_surface_worklist "
        f"rows={s['probability_rows']} lanes={s['by_surface_repair_lane']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
