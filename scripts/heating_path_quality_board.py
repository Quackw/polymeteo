#!/usr/bin/env python3
"""Heating path quality board for the temperature core.

This board answers a narrower question than the general temperature core audit:
does the city still have a real heating path, and can a signal be considered
early rather than after-fact?

Read-only: no live flags, no risk limits, no orders.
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
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
FORWARD_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"

OUTPUT_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
OUTPUT_MD = ANALYSIS_DIR / "heating_path_quality_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "heating_path_quality_board.csv"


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


def classify_heating_path(row: Mapping[str, Any]) -> tuple[str, list[str]]:
    blockers: list[str] = []
    verdict = str(row.get("core_verdict") or "")
    thermal_class = str(row.get("thermal_class") or "").lower()
    temp_phase = str(row.get("temperature_phase") or "").lower()
    day_state = str(row.get("day_state") or "").lower()
    closeout = bool(row.get("closeout_mode"))
    hours_left = safe_float(row.get("hours_to_peak"))
    post_peak_stall_h = safe_float(row.get("post_peak_stall_h"))
    warm30 = safe_float(row.get("warm_rate_30m_c_h"), 0.0) or 0.0
    warm60 = safe_float(row.get("warm_rate_60m_c_h"), 0.0) or 0.0
    warm120 = safe_float(row.get("warm_rate_120m_c_h"), 0.0) or 0.0
    distance = safe_float(row.get("distance_to_next_bucket"))
    required = safe_float(row.get("required_rate_to_next_bucket"))
    has_post_peak_stall = "post_peak_stall" in thermal_class
    pre_peak_override = (
        has_post_peak_stall
        and not closeout
        and temp_phase not in {"past_peak", "closing_day"}
        and hours_left is not None
        and hours_left > 0.75
    )
    has_non_post_peak_stall = "stall" in thermal_class and not has_post_peak_stall

    if verdict == "blocked_source":
        blockers.append("source_blocked")
    if verdict == "blocked_missing_trace":
        blockers.append("missing_temperature_trace")
    if closeout or temp_phase in {"past_peak", "closing_day"} or (
        has_post_peak_stall
        and not pre_peak_override
        and (post_peak_stall_h is None or post_peak_stall_h > 0.0 or hours_left is None or hours_left <= 0.75)
    ):
        blockers.append("after_peak_or_closeout")
        return "peak_locked", blockers
    if has_non_post_peak_stall or "stall" in day_state:
        blockers.append("stall_detected")
        return "stalling", blockers
    if hours_left is not None and hours_left <= 0.25:
        blockers.append("no_peak_time_left")
        return "peak_locked", blockers
    if distance is None:
        blockers.append("missing_bucket_distance")
    if required is not None and warm60 < required:
        blockers.append(f"warm_rate_below_required:{warm60:.3f}<{required:.3f}")

    if warm30 >= 2.0 and warm60 >= 1.2 and (hours_left is None or hours_left >= 0.75):
        return "accelerating", blockers
    if warm60 >= 0.6 and (hours_left is None or hours_left >= 1.0):
        return "building", blockers
    if warm60 > 0.0 and (warm30 <= 0.15 or warm120 > warm60 + 0.4):
        blockers.append("momentum_fragile")
        return "fragile", blockers
    if temp_phase in {"morning_build", "pre_sunrise"} or "pre" in day_state:
        return "preheat", blockers
    if warm60 <= 0.0:
        blockers.append("no_current_heating")
        return "fragile", blockers
    return "building", blockers


def early_signal_verdict(row: Mapping[str, Any], path: str, blockers: list[str], pre: Mapping[str, Any] | None, forward: Mapping[str, Any] | None) -> tuple[str, list[str], str]:
    reasons = list(blockers)
    pre_verdict = str((pre or {}).get("verdict") or "")
    forward_status = str((forward or {}).get("status") or "")
    distance = safe_float(row.get("distance_to_next_bucket"))
    hours_left = safe_float(row.get("hours_to_peak"))

    if forward_status == "forward_clean":
        return "forward_clean", reasons, "already has clean forward closeout proof; still review-only here"
    if forward_status == "forward_clean_evidence":
        return "forward_evidence", reasons, "has evidence of early signal, but not a current clean trade signal"
    if path in {"peak_locked", "stalling"}:
        return "not_early", reasons, "heating path is spent or after peak"
    if "source_blocked" in reasons or "missing_temperature_trace" in reasons:
        return "not_early", reasons, "source/trace blocks heating-path confidence"
    if hours_left is not None and hours_left < 0.75:
        reasons.append("too_close_to_peak")
        return "not_early", reasons, "not enough time left to call this an early signal"
    if pre_verdict == "pre_helicopter_rehearsal_candidate" and path in {"building", "accelerating"}:
        return "early_rehearsal", reasons, "current pre-helicopter signal agrees with active heating path"
    if pre_verdict == "pre_helicopter_watch" and path in {"building", "accelerating", "preheat"}:
        return "early_watch", reasons, "watch signal exists, but needs lift/ladder confirmation"
    if path == "accelerating" and distance is not None and distance <= 1.0:
        return "weather_core_watch", reasons, "weather path is strong enough to watch market lag"
    if path in {"building", "preheat"}:
        return "watch_only", reasons, "heating path exists, but no current market/forward confirmation"
    return "not_early", reasons, "heating path is fragile or unconfirmed"


def build_payload(
    *,
    temperature_core_json: Path = TEMPERATURE_CORE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    forward_closeout_json: Path = FORWARD_CLOSEOUT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    temp_payload = read_json(temperature_core_json)
    pre_map = by_icao(read_json(pre_helicopter_json))
    forward_map = by_icao(read_json(forward_closeout_json))
    out_rows: list[dict[str, Any]] = []

    for row in rows(temp_payload):
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        path, path_blockers = classify_heating_path(row)
        early_verdict, early_blockers, explanation = early_signal_verdict(
            row,
            path,
            path_blockers,
            pre_map.get(icao),
            forward_map.get(icao),
        )
        pre = pre_map.get(icao, {})
        forward = forward_map.get(icao, {})
        out_rows.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "market_unit": row.get("market_unit"),
                "heating_path": path,
                "early_signal_verdict": early_verdict,
                "explanation": explanation,
                "current_temp_c": row.get("current_temp_c"),
                "day_max_c": row.get("day_max_c"),
                "next_bucket": row.get("next_bucket"),
                "distance_to_next_bucket": row.get("distance_to_next_bucket"),
                "hours_to_peak": row.get("hours_to_peak"),
                "required_rate_to_next_bucket": row.get("required_rate_to_next_bucket"),
                "warm_rate_30m_c_h": row.get("warm_rate_30m_c_h"),
                "warm_rate_60m_c_h": row.get("warm_rate_60m_c_h"),
                "warm_rate_120m_c_h": row.get("warm_rate_120m_c_h"),
                "temperature_phase": row.get("temperature_phase"),
                "day_state": row.get("day_state"),
                "thermal_class": row.get("thermal_class"),
                "core_verdict": row.get("core_verdict"),
                "pre_helicopter_verdict": pre.get("verdict"),
                "pre_helicopter_price": pre.get("price") or pre.get("current_price"),
                "pre_helicopter_score": pre.get("score"),
                "forward_status": forward.get("status"),
                "blockers": early_blockers,
                "money_allowed_by_this_report": False,
            }
        )

    verdict_order = {
        "forward_clean": 0,
        "forward_evidence": 1,
        "early_rehearsal": 2,
        "early_watch": 3,
        "weather_core_watch": 4,
        "watch_only": 5,
        "not_early": 6,
    }
    out_rows.sort(key=lambda item: (verdict_order.get(str(item.get("early_signal_verdict")), 9), str(item.get("icao"))))
    by_path = Counter(str(row.get("heating_path")) for row in out_rows)
    by_verdict = Counter(str(row.get("early_signal_verdict")) for row in out_rows)
    blockers = Counter(blocker for row in out_rows for blocker in row.get("blockers") or [])
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "heating_path_quality_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_heating_path": dict(by_path),
            "by_early_signal_verdict": dict(by_verdict),
            "top_blockers": dict(blockers.most_common(12)),
            "early_rehearsal_icaos": [row["icao"] for row in out_rows if row.get("early_signal_verdict") == "early_rehearsal"],
            "early_watch_icaos": [row["icao"] for row in out_rows if row.get("early_signal_verdict") == "early_watch"],
            "weather_core_watch_icaos": [row["icao"] for row in out_rows if row.get("early_signal_verdict") == "weather_core_watch"],
            "forward_clean_icaos": [row["icao"] for row in out_rows if row.get("early_signal_verdict") == "forward_clean"],
        },
        "rows": out_rows,
        "source_paths": {
            "temperature_core_json": str(temperature_core_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "forward_closeout_json": str(forward_closeout_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Heating Path Quality Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only heating-path quality audit**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By heating path: `{summary.get('by_heating_path')}`",
        f"- By early signal verdict: `{summary.get('by_early_signal_verdict')}`",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        "",
        "| Verdict | Path | ICAO | City | Temp | Next | Dist | Hours | Warm60 | Pre | Blockers |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ";".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {verdict} | {path} | `{icao}` | {city} | {temp} | {next_bucket} | {dist} | {hours} | {warm60} | {pre} | {blockers} |".format(
                verdict=row.get("early_signal_verdict"),
                path=row.get("heating_path"),
                icao=row.get("icao"),
                city=row.get("city"),
                temp=row.get("current_temp_c"),
                next_bucket=row.get("next_bucket"),
                dist=row.get("distance_to_next_bucket"),
                hours=row.get("hours_to_peak"),
                warm60=row.get("warm_rate_60m_c_h"),
                pre=row.get("pre_helicopter_verdict"),
                blockers=blockers,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "heating_path",
    "early_signal_verdict",
    "current_temp_c",
    "day_max_c",
    "next_bucket",
    "distance_to_next_bucket",
    "hours_to_peak",
    "required_rate_to_next_bucket",
    "warm_rate_30m_c_h",
    "warm_rate_60m_c_h",
    "warm_rate_120m_c_h",
    "temperature_phase",
    "day_state",
    "thermal_class",
    "core_verdict",
    "pre_helicopter_verdict",
    "pre_helicopter_price",
    "pre_helicopter_score",
    "forward_status",
    "blockers",
    "explanation",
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


def run_heating_path_quality_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_heating_path_quality_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
