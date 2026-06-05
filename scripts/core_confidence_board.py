#!/usr/bin/env python3
"""Unified weather-first core confidence board.

This board combines the current temperature core, heating path quality, and
weather-variable impact into one operator verdict per city. It deliberately
stops before market execution: no live flags, no limits, no orders.
"""

from __future__ import annotations

import csv
import json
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
TEMPERATURE_CORE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_PATH_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"

OUTPUT_JSON = ANALYSIS_DIR / "core_confidence_board.json"
OUTPUT_MD = ANALYSIS_DIR / "core_confidence_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "core_confidence_board.csv"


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


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def confidence_for(
    *,
    temp: Mapping[str, Any],
    heat: Mapping[str, Any],
    weather: Mapping[str, Any],
    pre: Mapping[str, Any] | None,
    forward: Mapping[str, Any] | None,
) -> tuple[str, str, list[str], int]:
    blockers: list[str] = []
    score = 0
    core_verdict = str(temp.get("core_verdict") or "")
    heating_path = str(heat.get("heating_path") or "")
    early_verdict = str(heat.get("early_signal_verdict") or "")
    weather_trust = str(weather.get("weather_trust_verdict") or "")
    forward_status = str((forward or {}).get("status") or heat.get("forward_status") or "")
    pre_verdict = str((pre or {}).get("verdict") or heat.get("pre_helicopter_verdict") or "")
    distance = safe_float(temp.get("distance_to_next_bucket"))
    hours_left = safe_float(temp.get("hours_to_peak"))
    weather_score = safe_float(weather.get("weather_impact_score"), 0.0) or 0.0

    if core_verdict == "blocked_source":
        return "core_blocked_source", "source_repair_before_any_money", ["source blocks weather-first confidence"], 0
    if core_verdict == "blocked_missing_trace":
        return "core_confidence_low", "collect_temperature_trace", ["missing or stale temperature trace"], 10
    if core_verdict == "blocked_late" or heating_path in {"peak_locked", "stalling"}:
        current_bucket = safe_float(temp.get("current_bucket"))
        day_max_bucket = safe_float(temp.get("day_max_bucket"))
        forecast_bucket = safe_float(temp.get("forecast_bucket"))
        primary_trace_aligned = (
            day_max_bucket is not None
            and (
                current_bucket is None
                or abs(day_max_bucket - current_bucket) <= 1.0
            )
            and (
                forecast_bucket is None
                or abs(day_max_bucket - forecast_bucket) <= 1.0
            )
        )
        source_grade = str(temp.get("source_grade") or "").upper()
        source_ok = source_grade in {"A", "B", "C", ""}
        hard_weather_block = weather_trust in {"weather_warns_against_bucket_chase", "fragile_heating_path_weather_risk"} and weather_score <= -2.5
        if heating_path == "peak_locked" and primary_trace_aligned and source_ok and not hard_weather_block:
            blockers.append("peak_locked_primary_trace_aligned")
            if weather_score < 0:
                blockers.append(f"negative_weather_impact:{weather_score:.3f}")
            return "core_bucket_hold_watch", "bucket_hold_market_catchup_watch", blockers, 48
        return "core_blocked_late", "late_context_only", ["after peak or heating path spent"], 5

    if forward_status == "forward_clean":
        blockers.append("forward_clean_exists_review_only")
        return "core_confidence_high", "manual_micro_package_review", blockers, 95
    if forward_status == "forward_clean_evidence" or early_verdict == "forward_evidence":
        score += 25
        blockers.append("forward_evidence_not_current_clean_signal")

    if heating_path == "accelerating":
        score += 30
    elif heating_path == "building":
        score += 22
    elif heating_path == "preheat":
        score += 12
    elif heating_path == "fragile":
        score += 5
        blockers.append("fragile_heating_path")

    if weather_trust == "supports_early_heating_path":
        score += 25
    elif weather_trust == "weather_context_watch":
        score += 12
    elif weather_trust == "fragile_heating_path_weather_risk":
        score += 4
        blockers.append("weather_fragility_risk")
    elif weather_trust == "weather_warns_against_bucket_chase":
        score -= 18
        blockers.append("weather_warns_against_bucket_chase")
    elif weather_trust == "insufficient_weather_variables":
        blockers.append("insufficient_weather_variables")

    if pre_verdict == "pre_helicopter_rehearsal_candidate":
        score += 18
    elif pre_verdict == "pre_helicopter_watch":
        score += 8
        blockers.append("pre_signal_watch_only")

    if distance is not None and distance <= 0.35:
        score += 8
    elif distance is not None and distance > 1.25:
        blockers.append(f"far_from_next_bucket:{distance:.3f}")
    if hours_left is not None and hours_left < 0.75:
        score -= 12
        blockers.append("too_close_to_peak")
    if weather_score < 0:
        blockers.append(f"negative_weather_impact:{weather_score:.3f}")

    score = max(0, min(100, score))
    if score >= 70 and not any("weather_warns" in item for item in blockers):
        return "core_confidence_high", "watch_for_forward_clean_or_manual_review", blockers, score
    if score >= 45:
        return "core_confidence_medium", "watch_only_wait_market_confirmation", blockers, score
    if score >= 20:
        return "core_confidence_low", "collect_more_weather_or_ladder_evidence", blockers, score
    return "core_watch_only", "do_not_promote_yet", blockers, score


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    heating_path_json: Path = HEATING_PATH_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_closeout_json: Path = FORWARD_CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_map = by_icao(read_json(temperature_core_json))
    heat_map = by_icao(read_json(heating_path_json))
    weather_map = by_icao(read_json(weather_impact_json))
    pre_map = by_icao(read_json(pre_helicopter_json))
    forward_map = by_icao(read_json(forward_closeout_json))
    out_rows: list[dict[str, Any]] = []

    for icao, temp in sorted(temp_map.items()):
        heat = heat_map.get(icao, {})
        weather = weather_map.get(icao, {})
        confidence, action, blockers, score = confidence_for(
            temp=temp,
            heat=heat,
            weather=weather,
            pre=pre_map.get(icao),
            forward=forward_map.get(icao),
        )
        out_rows.append(
            {
                "icao": icao,
                "city": temp.get("city"),
                "local_date": temp.get("local_date"),
                "core_confidence": confidence,
                "core_confidence_score": score,
                "next_action": action,
                "blockers": blockers,
                "core_verdict": temp.get("core_verdict"),
                "heating_path": heat.get("heating_path"),
                "early_signal_verdict": heat.get("early_signal_verdict"),
                "weather_trust_verdict": weather.get("weather_trust_verdict"),
                "weather_impact": weather.get("weather_impact"),
                "weather_impact_score": weather.get("weather_impact_score"),
                "pre_helicopter_verdict": (pre_map.get(icao) or {}).get("verdict") or heat.get("pre_helicopter_verdict"),
                "pre_helicopter_price": (pre_map.get(icao) or {}).get("price") or heat.get("pre_helicopter_price"),
                "forward_status": (forward_map.get(icao) or {}).get("status") or heat.get("forward_status"),
                "distance_to_next_bucket": temp.get("distance_to_next_bucket"),
                "hours_to_peak": temp.get("hours_to_peak"),
                "warm_rate_60m_c_h": temp.get("warm_rate_60m_c_h"),
                "money_allowed_by_this_report": False,
            }
        )

    order = {
        "core_confidence_high": 0,
        "core_confidence_medium": 1,
        "core_bucket_hold_watch": 2,
        "core_confidence_low": 2,
        "core_watch_only": 3,
        "core_blocked_source": 4,
        "core_blocked_late": 5,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("core_confidence")), 9), -int(row.get("core_confidence_score") or 0), str(row.get("icao"))))
    by_conf = Counter(str(row.get("core_confidence")) for row in out_rows)
    by_action = Counter(str(row.get("next_action")) for row in out_rows)
    blockers = Counter(blocker for row in out_rows for blocker in row.get("blockers") or [])
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "core_confidence_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_core_confidence": dict(by_conf),
            "by_next_action": dict(by_action),
            "top_blockers": dict(blockers.most_common(12)),
            "high_confidence_icaos": [row["icao"] for row in out_rows if row.get("core_confidence") == "core_confidence_high"],
            "medium_confidence_icaos": [row["icao"] for row in out_rows if row.get("core_confidence") == "core_confidence_medium"],
            "weather_first_signal_ready": [
                row["icao"]
                for row in out_rows
                if row.get("core_confidence") in {"core_confidence_high", "core_confidence_medium", "core_bucket_hold_watch"}
                and row.get("core_verdict") == "watch"
            ],
            "bucket_hold_watch_icaos": [row["icao"] for row in out_rows if row.get("core_confidence") == "core_bucket_hold_watch"],
            "manual_review_candidates": [
                row["icao"]
                for row in out_rows
                if row.get("next_action") in {"manual_micro_package_review", "watch_for_forward_clean_or_manual_review"}
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "heating_path_json": str(heating_path_json),
            "weather_impact_json": str(weather_impact_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "forward_closeout_json": str(forward_closeout_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Core Confidence Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-first core confidence**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By confidence: `{summary.get('by_core_confidence')}`",
        f"- By action: `{summary.get('by_next_action')}`",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        "",
        "| Confidence | Score | ICAO | City | Action | Core | Path | Weather | Pre | Blockers |",
        "|---|---:|---:|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ";".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {conf} | {score} | `{icao}` | {city} | {action} | {core} | {path} | {weather} | {pre} | {blockers} |".format(
                conf=row.get("core_confidence"),
                score=row.get("core_confidence_score"),
                icao=row.get("icao"),
                city=row.get("city"),
                action=row.get("next_action"),
                core=row.get("core_verdict"),
                path=row.get("heating_path"),
                weather=row.get("weather_trust_verdict"),
                pre=row.get("pre_helicopter_verdict"),
                blockers=blockers,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "core_confidence",
    "core_confidence_score",
    "next_action",
    "blockers",
    "core_verdict",
    "heating_path",
    "early_signal_verdict",
    "weather_trust_verdict",
    "weather_impact",
    "weather_impact_score",
    "pre_helicopter_verdict",
    "pre_helicopter_price",
    "forward_status",
    "distance_to_next_bucket",
    "hours_to_peak",
    "warm_rate_60m_c_h",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["blockers"] = ";".join(str(item) for item in row.get("blockers") or [])
                writer.writerow(flat)


def run_core_confidence_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_core_confidence_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
