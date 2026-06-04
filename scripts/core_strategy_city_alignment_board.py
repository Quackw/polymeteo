#!/usr/bin/env python3
"""Cross-city alignment board for weather core and strategy decisions.

This is the bridge the product needs: one table across many cities showing
whether the weather core confirms, weakly supports, conflicts with, or is
missing for each strategy decision. It is read-only and never approves money,
places orders, changes live flags, or changes risk limits.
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
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
STRATEGY_FOCUS_JSON = ANALYSIS_DIR / "strategy_focus_execution_board.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_MONITOR_JSON = ANALYSIS_DIR / "strategy_forward_monitor.json"

OUTPUT_JSON = ANALYSIS_DIR / "core_strategy_city_alignment_board.json"
OUTPUT_MD = ANALYSIS_DIR / "core_strategy_city_alignment_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "core_strategy_city_alignment_board.csv"

PRINTED = "printed_bucket_market_lag_v2"
PRE_PEAK = "pre_peak_stall_upper_NO"
TARGET_STRATEGIES = {PRINTED, PRE_PEAK}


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


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def strategy_of(row: Mapping[str, Any]) -> str:
    return str(row.get("strategy") or row.get("label") or row.get("thermal_core_label") or "")


def bucket_of(row: Mapping[str, Any]) -> int | None:
    bucket = safe_float(
        row.get("bucket")
        or row.get("bucket_c")
        or row.get("sample_bucket_c")
        or row.get("inferred_bucket")
    )
    return int(round(bucket)) if bucket is not None else None


def core_key(row: Mapping[str, Any]) -> tuple[str, int | None]:
    return str(row.get("icao") or "").upper(), bucket_of(row)


def build_core_index(core_payload: Mapping[str, Any]) -> dict[tuple[str, int | None], Mapping[str, Any]]:
    out: dict[tuple[str, int | None], Mapping[str, Any]] = {}
    for row in rows(core_payload):
        key = core_key(row)
        if key[0] and key[1] is not None:
            out[key] = row
    return out


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def build_bucket_hint_index(*payloads: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    hints: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for payload in payloads:
        for row in rows(payload):
            key = pair_key(row)
            bucket = bucket_of(row)
            if not key[0] or not key[1] or key[2] not in {"YES", "NO"} or bucket is None:
                continue
            current = hints.get(key)
            current_score = safe_float((current or {}).get("score"), 0.0) or 0.0
            new_score = safe_float(row.get("score"), 0.0) or 0.0
            if current is None or new_score >= current_score:
                hints[key] = row
    return hints


def enrich_decision_bucket(
    decision: Mapping[str, Any],
    bucket_hints: Mapping[tuple[str, str, str], Mapping[str, Any]],
) -> dict[str, Any]:
    enriched = dict(decision)
    if bucket_of(enriched) is not None:
        return enriched
    hint = bucket_hints.get(pair_key(enriched))
    hinted_bucket = bucket_of(hint or {})
    if hinted_bucket is None:
        return enriched
    enriched["inferred_bucket"] = hinted_bucket
    enriched["bucket_inferred_from"] = (hint or {}).get("source_report") or (hint or {}).get("verdict") or "current_pre_or_forward_monitor"
    enriched["bucket_inference_price"] = (hint or {}).get("current_price")
    return enriched


def nearest_core(core_index: Mapping[tuple[str, int | None], Mapping[str, Any]], icao: str, bucket: int | None) -> Mapping[str, Any] | None:
    if not icao:
        return None
    if bucket is None:
        return None
    if bucket is not None:
        exact = core_index.get((icao, bucket))
        if exact:
            return exact
        candidates = [
            (abs((key_bucket or -999) - bucket), row)
            for (key_icao, key_bucket), row in core_index.items()
            if key_icao == icao and key_bucket is not None and abs(key_bucket - bucket) <= 1
        ]
        if candidates:
            return sorted(candidates, key=lambda item: item[0])[0][1]
    return None


def classify_alignment(strategy: str, decision: Mapping[str, Any], core: Mapping[str, Any] | None) -> tuple[str, str, int]:
    if bucket_of(decision) is None:
        return "strategy_without_bucket_core_link", "strategy row has city context but no concrete bucket to join with core", 20
    if core is None:
        return "strategy_without_core", "strategy row has no matching core bucket/city context", 20
    verdict = str(core.get("market_verdict") or "")
    heating = str(core.get("heating_path") or "")
    core_conf = str(core.get("core_confidence") or "")
    core_prob = safe_float(core.get("core_probability"), 0.0) or 0.0
    decision_name = str(decision.get("decision") or "")

    if decision_name.startswith("blocked_by_source"):
        return "source_blocks_alignment", "city/source layer blocks strategy even if core has context", 25
    if decision_name == "blocked_by_late_price" or verdict == "after_fact_price":
        return "late_or_after_fact", "core/market context is after-fact; learning only", 30

    if strategy == PRINTED:
        if verdict in {"core_market_edge_strong_watch", "core_market_edge_watch"}:
            return "core_strategy_aligned", "weather core confirms cheap YES bucket edge", 90
        if verdict == "core_market_edge_unconfirmed":
            return "core_supports_needs_market_confirmation", "core sees YES edge but ladder/lift still unconfirmed", 70
        if verdict in {"market_richer_than_core", "core_probability_too_low"}:
            return "core_conflicts_strategy", "market/strategy wants YES but core does not support that bucket", 15
        return "core_neutral_strategy_watch", "core context exists but does not strongly confirm the YES lag", 45

    if strategy == PRE_PEAK:
        if verdict in {"market_richer_than_core", "core_probability_too_low"}:
            return "core_strategy_aligned", "core says upper YES is rich/low-probability; supports upper NO", 90
        if heating in {"stalling", "peak_locked", "fragile"} and core_prob <= 0.35:
            return "core_supports_stall_watch", "heating path supports upper-NO thesis, but keep in watch/paper", 70
        if verdict in {"core_market_edge_strong_watch", "core_market_edge_watch"}:
            return "core_conflicts_strategy", "core supports YES bucket edge, which conflicts with upper NO", 15
        if core_conf in {"core_blocked_late", "core_blocked_source"}:
            return "core_context_only", "core is blocked/context-only; do not use for money", 35
        return "core_neutral_strategy_watch", "core does not clearly confirm or reject upper-NO thesis", 45

    return "unsupported_strategy", "strategy is outside this alignment board", 0


def build_row(decision: Mapping[str, Any], core: Mapping[str, Any] | None) -> dict[str, Any]:
    strategy = strategy_of(decision)
    alignment, reason, score = classify_alignment(strategy, decision, core)
    return {
        "alignment": alignment,
        "alignment_reason": reason,
        "alignment_score": score,
        "icao": str(decision.get("icao") or "").upper(),
        "city": decision.get("city") or (core or {}).get("city"),
        "strategy": strategy,
        "side": decision.get("side"),
        "bucket": decision.get("bucket") if decision.get("bucket") not in (None, "") else decision.get("inferred_bucket"),
        "bucket_inferred_from": decision.get("bucket_inferred_from"),
        "bucket_inference_price": decision.get("bucket_inference_price"),
        "strategy_decision": decision.get("decision"),
        "strategy_next_action": decision.get("next_action"),
        "strategy_price": decision.get("price"),
        "core_bucket": (core or {}).get("bucket"),
        "core_probability": (core or {}).get("core_probability"),
        "core_market_verdict": (core or {}).get("market_verdict"),
        "core_edge": (core or {}).get("core_minus_yes_edge"),
        "core_confidence": (core or {}).get("core_confidence"),
        "heating_path": (core or {}).get("heating_path"),
        "weather_trust_verdict": (core or {}).get("weather_trust_verdict"),
        "ladder_ok": (core or {}).get("ladder_ok"),
        "recent_lift_ok": (core or {}).get("recent_lift_ok"),
        "blockers": listify(decision.get("blockers"))[:8],
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
    }


def summarize(out_rows: Sequence[Mapping[str, Any]], focus_payload: Mapping[str, Any]) -> dict[str, Any]:
    by_alignment = Counter(str(row.get("alignment")) for row in out_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in out_rows)
    aligned = [row for row in out_rows if row.get("alignment") == "core_strategy_aligned"]
    conflicts = [row for row in out_rows if row.get("alignment") == "core_conflicts_strategy"]
    missing = [row for row in out_rows if row.get("alignment") == "strategy_without_core"]
    missing_bucket = [row for row in out_rows if row.get("alignment") == "strategy_without_bucket_core_link"]
    city_count = len({row.get("icao") for row in out_rows if row.get("icao")})
    focus_summary = focus_payload.get("summary") if isinstance(focus_payload.get("summary"), Mapping) else {}
    return {
        "rows": len(out_rows),
        "cities": city_count,
        "by_alignment": dict(by_alignment),
        "by_strategy": dict(by_strategy),
        "core_strategy_aligned": len(aligned),
        "core_conflicts": len(conflicts),
        "strategy_without_core": len(missing),
        "strategy_without_bucket_core_link": len(missing_bucket),
        "focus_lane_status": focus_summary.get("lane_status"),
        "top_aligned": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "core_probability": row.get("core_probability"),
                "core_verdict": row.get("core_market_verdict"),
                "strategy_decision": row.get("strategy_decision"),
            }
            for row in aligned[:12]
        ],
        "top_conflicts": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "reason": row.get("alignment_reason"),
                "core_verdict": row.get("core_market_verdict"),
            }
            for row in conflicts[:12]
        ],
    }


def build_payload(
    *,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    strategy_focus_json: Path = STRATEGY_FOCUS_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_monitor_json: Path = FORWARD_MONITOR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    core_payload = read_json(core_vs_market_json)
    decision_payload = read_json(strategy_decision_json)
    focus_payload = read_json(strategy_focus_json)
    pre_payload = read_json(pre_helicopter_json)
    forward_payload = read_json(forward_monitor_json)
    core_index = build_core_index(core_payload)
    bucket_hints = build_bucket_hint_index(pre_payload, forward_payload)
    out_rows: list[dict[str, Any]] = []
    for decision in rows(decision_payload):
        strategy = strategy_of(decision)
        if strategy not in TARGET_STRATEGIES:
            continue
        decision = enrich_decision_bucket(decision, bucket_hints)
        icao = str(decision.get("icao") or "").upper()
        bucket = bucket_of(decision)
        core = nearest_core(core_index, icao, bucket)
        out_rows.append(build_row(decision, core))

    order = {
        "core_strategy_aligned": 0,
        "core_supports_needs_market_confirmation": 1,
        "core_supports_stall_watch": 2,
        "core_neutral_strategy_watch": 3,
        "late_or_after_fact": 4,
        "source_blocks_alignment": 5,
        "strategy_without_core": 6,
        "strategy_without_bucket_core_link": 7,
        "core_context_only": 8,
        "core_conflicts_strategy": 9,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("alignment")), 99), -safe_int(row.get("alignment_score")), str(row.get("icao")), str(row.get("strategy"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "core_strategy_city_alignment_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "money_allowed_by_this_report": False,
        "summary": summarize(out_rows, focus_payload),
        "rows": out_rows,
        "source_paths": {
            "core_vs_market_json": str(core_vs_market_json),
            "strategy_decision_json": str(strategy_decision_json),
            "strategy_focus_json": str(strategy_focus_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "forward_monitor_json": str(forward_monitor_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Core Strategy City Alignment Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only core-to-strategy alignment across cities**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Cities: **{summary.get('cities')}**",
        f"- By alignment: `{summary.get('by_alignment')}`",
        f"- By strategy: `{summary.get('by_strategy')}`",
        "",
        "| Alignment | ICAO | City | Strategy | Side | Bucket | Decision | Core bucket | Core P | Core verdict | Heating | Next |",
        "|---|---|---|---|---:|---:|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {alignment} | `{icao}` | {city} | `{strategy}` | {side} | {bucket} | {decision} | {core_bucket} | {core_p} | {core_verdict} | {heating} | {next_action} |".format(
                alignment=row.get("alignment"),
                icao=row.get("icao"),
                city=row.get("city") or "",
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                decision=row.get("strategy_decision"),
                core_bucket=row.get("core_bucket"),
                core_p=row.get("core_probability"),
                core_verdict=row.get("core_market_verdict"),
                heating=row.get("heating_path"),
                next_action=row.get("strategy_next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "alignment",
    "alignment_reason",
    "alignment_score",
    "icao",
    "city",
    "strategy",
    "side",
    "bucket",
    "bucket_inferred_from",
    "bucket_inference_price",
    "strategy_decision",
    "strategy_price",
    "core_bucket",
    "core_probability",
    "core_market_verdict",
    "core_edge",
    "core_confidence",
    "heating_path",
    "weather_trust_verdict",
    "ladder_ok",
    "recent_lift_ok",
    "blockers",
    "money_allowed_by_this_report",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["blockers"] = json.dumps(row.get("blockers") or [], ensure_ascii=False)
            writer.writerow(flat)


def run_core_strategy_city_alignment_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_core_strategy_city_alignment_board()
    summary = payload["summary"]
    print(
        "core_strategy_city_alignment_board "
        f"rows={summary['rows']} "
        f"cities={summary['cities']} "
        f"aligned={summary['core_strategy_aligned']} "
        f"conflicts={summary['core_conflicts']}"
    )


if __name__ == "__main__":
    main()
