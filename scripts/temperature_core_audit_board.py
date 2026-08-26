#!/usr/bin/env python3
"""Weather-first temperature core audit board.

This report is the first control table for the main weather core. It joins the
thermal trace, local day state, source/runtime repair state, and bucket
probability surfaces into one row per active city.

Read-only: no live flags, no risk limits, no orders.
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

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_thermal_core import (  # noqa: E402
    build_thermal_core_snapshot_from_rows,
    c_to_f,
    current_local_date,
    infer_market_unit,
    market_bucket_for_c,
    parse_utc,
    read_jsonl_for_feature_keys,
    safe_float,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CITY_PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
SOURCE_REPAIR_JSON = ANALYSIS_DIR / "source_runtime_repair_progress.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_CONFLICT_RESOLUTION_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
HERBIE_PROB_JSON = ANALYSIS_DIR / "polymeteo_2_0_herbie_bucket_probabilities_latest.json"
DAY_STATE_JSON = data_file("day_state.json")
FEATURE_LOG_JSONL = data_file("dry_run_feature_log.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
OUTPUT_MD = ANALYSIS_DIR / "temperature_core_audit_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "temperature_core_audit_board.csv"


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
    data = payload.get("rows")
    return [row for row in data if isinstance(row, Mapping)] if isinstance(data, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or row.get("ICAO") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def latest_feature_dates(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return out
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, Mapping):
                continue
            icao = str(row.get("icao") or "").strip().upper()
            day = str(row.get("target_local_date") or "").strip()
            ts = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
            if not icao or not day:
                continue
            old = out.get(f"{icao}__ts")
            if old is None or ts >= old:
                out[icao] = day
                out[f"{icao}__ts"] = ts
    return {key: value for key, value in out.items() if not key.endswith("__ts")}


def herbie_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    surfaces = payload.get("surfaces")
    if not isinstance(surfaces, list):
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for surface in surfaces:
        if not isinstance(surface, Mapping):
            continue
        icao = str(surface.get("icao") or surface.get("station") or "").strip().upper()
        if not icao:
            continue
        current = out.get(icao)
        key = str(surface.get("generated_at_utc") or surface.get("cycle_utc") or "")
        old_key = str((current or {}).get("generated_at_utc") or (current or {}).get("cycle_utc") or "")
        if current is None or key >= old_key:
            out[icao] = surface
    return out


def as_unit_value(value_c: float | None, unit: str) -> float | None:
    if value_c is None:
        return None
    return c_to_f(value_c) if unit == "F" else float(value_c)


def rounded_bucket(value: float | None) -> int | None:
    if value is None:
        return None
    return int(math.floor(float(value) + 0.5))


def next_bucket_distance(*, observed_c: float | None, unit: str) -> tuple[int | None, float | None]:
    observed = as_unit_value(observed_c, unit)
    if observed is None:
        return None, None
    current_bucket = rounded_bucket(observed)
    if current_bucket is None:
        return None, None
    next_bucket = current_bucket + 1
    return next_bucket, round(next_bucket - observed, 3)


def required_rate(distance: float | None, hours_left: float | None) -> float | None:
    if distance is None or hours_left is None or hours_left <= 0:
        return None
    return round(max(0.0, float(distance)) / max(float(hours_left), 0.25), 3)


def day_state_info(day_state: Mapping[str, Any], icao: str) -> Mapping[str, Any]:
    city = day_state.get(icao)
    if not isinstance(city, Mapping):
        return {}
    info = city.get("last_day_state_info")
    return info if isinstance(info, Mapping) else {}


def issue_tokens(row: Mapping[str, Any] | None) -> set[str]:
    raw = str((row or {}).get("issues") or "")
    return {token.strip() for token in raw.replace(",", "|").split("|") if token.strip()}


NON_HARD_GATES = {"", "advisory_watch", "source_clear"}


def is_hard_gate(value: Any) -> bool:
    return str(value or "") == "source_repair_required"


def choose_normalized_source(
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    response_gate = str((source_response or {}).get("brain_gate_recommendation") or "")
    resolution_gate = str((source_resolution or {}).get("brain_gate_recommendation") or "")
    if response_gate in NON_HARD_GATES and is_hard_gate(resolution_gate):
        return source_response
    if resolution_gate in NON_HARD_GATES and is_hard_gate(response_gate):
        return source_resolution
    return source_resolution or source_response


def normalized_source_value(
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None,
    *,
    response_key: str,
    resolution_key: str | None = None,
) -> Any:
    resolution_key = resolution_key or response_key
    preferred = choose_normalized_source(source_response, source_resolution)
    if preferred is source_resolution:
        resolution_value = (source_resolution or {}).get(resolution_key)
        if resolution_value not in (None, "", [], {}):
            return resolution_value
        return (source_response or {}).get(response_key)
    response_value = (source_response or {}).get(response_key)
    if response_value not in (None, "", [], {}):
        return response_value
    return (source_resolution or {}).get(resolution_key)


def effective_source_grade(
    passport: Mapping[str, Any],
    source_response: Mapping[str, Any] | None,
    source_resolution: Mapping[str, Any] | None = None,
) -> str:
    preferred = choose_normalized_source(source_response, source_resolution)
    preferred_grade = str((preferred or {}).get("effective_brain_grade") or "").upper()
    if preferred_grade in {"A", "B", "C", "D", "F"}:
        return preferred_grade
    resolution_grade = str((source_resolution or {}).get("effective_brain_grade") or "").upper()
    if resolution_grade in {"A", "B", "C", "D", "F"}:
        return resolution_grade
    response_grade_normalized = str((source_response or {}).get("effective_brain_grade") or "").upper()
    if response_grade_normalized in {"A", "B", "C", "D", "F"}:
        return response_grade_normalized
    passport_grade = str(passport.get("source_grade") or "").upper()
    response_grade = str((source_response or {}).get("source_grade") or "").upper()
    issues = issue_tokens(source_response)
    if "weak_source_grade_D_obs_support_advisory" in issues and "weak_source_grade_D_live_block" not in issues:
        return "C"
    if "weak_source_grade_D_live_block" in issues:
        return response_grade or "D"
    if response_grade in {"A", "B", "C"}:
        return response_grade
    return passport_grade


def source_blockers(
    repair: Mapping[str, Any] | None,
    passport: Mapping[str, Any],
    source_response: Mapping[str, Any] | None = None,
    source_resolution: Mapping[str, Any] | None = None,
) -> list[str]:
    blockers: list[str] = []
    source_status = str(passport.get("source_status") or "")
    if source_status not in {"", "contract_ok"}:
        if source_status in {"warning", "review", "advisory"}:
            blockers.append(f"note:source_status:{source_status}")
        else:
            blockers.append(f"source_status:{source_status}")
    response_issues = issue_tokens(source_response)
    grade = effective_source_grade(passport, source_response, source_resolution)
    gate = str(normalized_source_value(source_response, source_resolution, response_key="brain_gate_recommendation") or "")
    conflict_class = str(
        normalized_source_value(
            source_response,
            source_resolution,
            response_key="source_conflict_class",
            resolution_key="conflict_class",
        )
        or ""
    )
    gate_reason = str(normalized_source_value(source_response, source_resolution, response_key="brain_gate_reason") or "")
    if repair and str(repair.get("repair_status") or "") == "still_blocked":
        if (
            gate == "source_repair_required"
            or conflict_class == "hard_source_conflict"
            or (not gate and not conflict_class)
        ):
            blockers.append(f"source_repair:{repair.get('repair_lane') or 'unknown'}")
            for item in repair.get("sample_blockers") or []:
                blockers.append(f"source:{item}")
        else:
            blockers.append(f"note:source_repair_stale:{repair.get('repair_lane') or 'unknown'}")
    if grade in {"D", "F"}:
        blockers.append(f"source_grade:{grade}")
    if conflict_class and conflict_class != "no_source_conflict":
        blockers.append(f"note:source_conflict_class:{conflict_class}")
    if gate_reason and gate != "source_repair_required":
        blockers.append(f"note:brain_gate_reason:{gate_reason}")
    if source_response and response_issues and not {"weak_source_grade_D_live_block"} & response_issues:
        for issue in sorted(response_issues):
            if issue.endswith("_advisory") or issue in {"preview_blocked", "nowcast_conflict_advisory"}:
                blockers.append(f"note:source_issue:{issue}")
    return blockers


def core_verdict(blockers: list[str], snapshot: Mapping[str, Any], day_info: Mapping[str, Any], distance: float | None) -> str:
    if any(
        blocker.startswith("source_repair:")
        or blocker.startswith("source:")
        or blocker.startswith("source_grade:")
        or blocker.startswith("source_status:")
        for blocker in blockers
    ):
        return "blocked_source"
    if not snapshot.get("thermal_core_available"):
        return "blocked_missing_trace"
    if snapshot.get("thermal_core_freshness_status") == "stale_for_live":
        return "blocked_missing_trace"
    phase = str(day_info.get("temperature_phase") or "").lower()
    closeout = bool(day_info.get("closeout_mode"))
    thermal_class = str(snapshot.get("thermal_core_class") or "").lower()
    hours_to_peak = safe_float(day_info.get("hours_to_peak"))
    post_peak_stall_h = safe_float(snapshot.get("thermal_core_post_peak_stall_h"))
    has_post_peak_stall = "post_peak_stall" in thermal_class
    pre_peak_override = (
        has_post_peak_stall
        and not closeout
        and phase not in {"past_peak", "closing_day"}
        and hours_to_peak is not None
        and hours_to_peak > 0.75
    )
    if closeout or phase in {"past_peak", "closing_day"} or (
        has_post_peak_stall
        and not pre_peak_override
        and (post_peak_stall_h is None or post_peak_stall_h > 0.0 or hours_to_peak is None or hours_to_peak <= 0.75)
    ):
        return "blocked_late"
    if distance is not None and distance <= 0.35:
        return "paper"
    return "watch"


def build_payload(
    *,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    source_repair_json: Path = SOURCE_REPAIR_JSON,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_conflict_resolution_json: Path = SOURCE_CONFLICT_RESOLUTION_JSON,
    herbie_prob_json: Path = HERBIE_PROB_JSON,
    day_state_json: Path = DAY_STATE_JSON,
    feature_log_jsonl: Path = FEATURE_LOG_JSONL,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passport_payload = read_json(city_passport_json)
    repair_map = by_icao(read_json(source_repair_json))
    source_response_map = by_icao(read_json(source_response_json))
    source_resolution_map = by_icao(read_json(source_conflict_resolution_json))
    day_state = read_json(day_state_json)
    feature_dates = latest_feature_dates(feature_log_jsonl)
    herbie_map = herbie_by_icao(read_json(herbie_prob_json))
    generated = generated_at_utc or now_utc()
    generated_dt = parse_utc(generated)
    passport_rows = rows(passport_payload)
    wanted_keys: set[tuple[str, str]] = set()
    for passport in passport_rows:
        icao = str(passport.get("icao") or "").strip().upper()
        if not icao:
            continue
        city_state = day_state.get(icao) if isinstance(day_state.get(icao), Mapping) else {}
        local_date = str((city_state or {}).get("date") or feature_dates.get(icao) or current_local_date(icao))
        wanted_keys.add((icao, local_date))
    feature_index: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for feature in read_jsonl_for_feature_keys(feature_log_jsonl, wanted_keys):
        icao = str(feature.get("icao") or "").strip().upper()
        day = str(feature.get("target_local_date") or "").strip()
        if icao and day:
            feature_index.setdefault((icao, day), []).append(feature)

    output_rows: list[dict[str, Any]] = []
    for passport in passport_rows:
        icao = str(passport.get("icao") or "").strip().upper()
        if not icao:
            continue
        city_state = day_state.get(icao) if isinstance(day_state.get(icao), Mapping) else {}
        local_date = str((city_state or {}).get("date") or feature_dates.get(icao) or current_local_date(icao))
        unit = str(passport.get("market_unit") or infer_market_unit(icao)).upper()
        snapshot = build_thermal_core_snapshot_from_rows(
            icao=icao,
            local_date=local_date,
            rows=feature_index.get((icao, local_date), []),
            day_state_json=day_state_json,
            now=generated_dt,
        )
        day_info = day_state_info(day_state, icao)
        repair = repair_map.get(icao)
        source_response = source_response_map.get(icao)
        source_resolution = source_resolution_map.get(icao)
        observed_c = safe_float(snapshot.get("thermal_core_day_max_c")) or safe_float(snapshot.get("thermal_core_current_c"))
        current_c = safe_float(snapshot.get("thermal_core_current_c"))
        day_max_c = safe_float(snapshot.get("thermal_core_day_max_c"))
        forecast_c = safe_float(snapshot.get("thermal_core_predicted_max_c"))
        current_bucket = market_bucket_for_c(current_c, unit)
        day_max_bucket = market_bucket_for_c(day_max_c, unit)
        forecast_bucket = market_bucket_for_c(forecast_c, unit)
        next_bucket, distance = next_bucket_distance(observed_c=observed_c, unit=unit)
        hours_left = safe_float(day_info.get("hours_to_peak"))
        req_next = required_rate(distance, hours_left)
        source_grade = effective_source_grade(passport, source_response, source_resolution)
        blockers = source_blockers(repair, passport, source_response, source_resolution)
        if not snapshot.get("thermal_core_available"):
            blockers.append("missing_thermal_trace")
        elif "insufficient_thermal_trace" in str(snapshot.get("thermal_core_class") or ""):
            blockers.append("note:insufficient_thermal_trace")
        if snapshot.get("thermal_core_trace_source") == "day_state_metar":
            blockers.append("note:temperature_trace_bridge:day_state_metar")
        if current_c is None:
            blockers.append("missing_current_temp")
        if day_max_c is None:
            blockers.append("missing_day_max")
        if next_bucket is None:
            blockers.append("missing_next_bucket")
        herbie = herbie_map.get(icao, {})
        verdict = core_verdict(blockers, snapshot, day_info, distance)
        output_rows.append(
            {
                "icao": icao,
                "city": passport.get("city"),
                "local_date": local_date,
                "timezone": passport.get("timezone"),
                "market_unit": unit,
                "current_temp_c": current_c,
                "day_max_c": day_max_c,
                "forecast_tmax_c": forecast_c,
                "model_tmax_c": safe_float(snapshot.get("thermal_core_model_max_c")),
                "herbie_tmax_c": safe_float(herbie.get("source_tmax_mean_c") or herbie.get("forecast_tmax_c")),
                "current_bucket": current_bucket,
                "day_max_bucket": day_max_bucket,
                "forecast_bucket": forecast_bucket,
                "next_bucket": next_bucket,
                "distance_to_next_bucket": distance,
                "hours_to_peak": hours_left,
                "required_rate_to_next_bucket": req_next,
                "time_of_day_phase": day_info.get("time_of_day_phase"),
                "temperature_phase": day_info.get("temperature_phase"),
                "closeout_mode": day_info.get("closeout_mode"),
                "day_state": day_info.get("state"),
                "thermal_class": snapshot.get("thermal_core_class"),
                "thermal_trace_source": snapshot.get("thermal_core_trace_source"),
                "warm_rate_30m_c_h": snapshot.get("thermal_core_warm_rate_30m_c_h"),
                "warm_rate_60m_c_h": snapshot.get("thermal_core_warm_rate_60m_c_h"),
                "warm_rate_120m_c_h": snapshot.get("thermal_core_warm_rate_120m_c_h"),
                "peak_local": snapshot.get("thermal_core_peak_local"),
                "post_peak_stall_h": snapshot.get("thermal_core_post_peak_stall_h"),
                "source_grade": source_grade,
                "passport_source_grade": passport.get("source_grade"),
                "source_response_grade": (source_response or {}).get("source_grade"),
                "source_response_status": (source_response or {}).get("status"),
                "source_response_issues": (source_response or {}).get("issues"),
                "source_response_flags": (source_response or {}).get("source_flags"),
                "source_role": (source_resolution or {}).get("source_role"),
                "primary_observed_source": (source_resolution or {}).get("primary_observed_source"),
                "backup_observed_sources": (source_resolution or {}).get("backup_observed_sources") or [],
                "settlement_reference_source": (source_resolution or {}).get("settlement_reference_source"),
                "settlement_station_hint": (source_resolution or {}).get("settlement_station_hint"),
                "brain_truth_domain": (source_resolution or {}).get("brain_truth_domain"),
                "settlement_detached": (source_resolution or {}).get("settlement_detached"),
                "source_conflict_class": normalized_source_value(
                    source_response,
                    source_resolution,
                    response_key="source_conflict_class",
                    resolution_key="conflict_class",
                ),
                "brain_gate_recommendation": normalized_source_value(
                    source_response,
                    source_resolution,
                    response_key="brain_gate_recommendation",
                ),
                "brain_gate_confidence_cap": normalized_source_value(
                    source_response,
                    source_resolution,
                    response_key="brain_gate_confidence_cap",
                ),
                "brain_gate_reason": normalized_source_value(
                    source_response,
                    source_resolution,
                    response_key="brain_gate_reason",
                ),
                "source_repair_status": (repair or {}).get("repair_status"),
                "source_repair_lane": (repair or {}).get("repair_lane"),
                "repair_clean_samples": (
                    f"{(repair or {}).get('consecutive_pass')}/{(repair or {}).get('required_clean_samples')}"
                    if repair
                    else None
                ),
                "herbie_best_bucket_c": herbie.get("best_bucket_c"),
                "herbie_best_probability": herbie.get("best_probability"),
                "herbie_probability_summary": herbie.get("probability_summary"),
                "core_verdict": verdict,
                "core_blockers": blockers,
                "money_allowed_by_this_report": False,
            }
        )

    output_rows.sort(key=lambda row: (str(row.get("core_verdict")), str(row.get("icao"))))
    by_verdict = Counter(str(row.get("core_verdict")) for row in output_rows)
    blockers = Counter(blocker for row in output_rows for blocker in row.get("core_blockers") or [])
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "temperature_core_audit_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(output_rows),
            "by_core_verdict": dict(by_verdict),
            "top_blockers": dict(blockers.most_common(12)),
            "missing_trace_icaos": [row["icao"] for row in output_rows if "missing_thermal_trace" in row.get("core_blockers", [])],
            "source_blocked_icaos": [row["icao"] for row in output_rows if row.get("core_verdict") == "blocked_source"],
            "watch_icaos": [row["icao"] for row in output_rows if row.get("core_verdict") == "watch"],
            "paper_icaos": [row["icao"] for row in output_rows if row.get("core_verdict") == "paper"],
        },
        "rows": output_rows,
        "source_paths": {
            "city_passport_json": str(city_passport_json),
            "source_repair_json": str(source_repair_json),
            "source_response_json": str(source_response_json),
            "source_conflict_resolution_json": str(source_conflict_resolution_json),
            "herbie_prob_json": str(herbie_prob_json),
            "day_state_json": str(day_state_json),
            "feature_log_jsonl": str(feature_log_jsonl),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Temperature Core Audit Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-first core audit**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By verdict: `{summary.get('by_core_verdict')}`",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        "",
        "| Verdict | ICAO | City | Unit | Current | Day max | Next | Dist | Hours left | Source | Blockers |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {verdict} | `{icao}` | {city} | {unit} | {current} | {daymax} | {next_bucket} | {dist} | {hours} | {source} | {blockers} |".format(
                verdict=row.get("core_verdict"),
                icao=row.get("icao"),
                city=row.get("city"),
                unit=row.get("market_unit"),
                current=row.get("current_temp_c"),
                daymax=row.get("day_max_c"),
                next_bucket=row.get("next_bucket"),
                dist=row.get("distance_to_next_bucket"),
                hours=row.get("hours_to_peak"),
                source=row.get("source_repair_status") or row.get("source_grade"),
                blockers=";".join(row.get("core_blockers") or []),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "current_temp_c",
    "day_max_c",
    "forecast_tmax_c",
    "herbie_tmax_c",
    "current_bucket",
    "day_max_bucket",
    "forecast_bucket",
    "next_bucket",
    "distance_to_next_bucket",
    "hours_to_peak",
    "required_rate_to_next_bucket",
    "time_of_day_phase",
    "temperature_phase",
    "closeout_mode",
    "day_state",
    "thermal_class",
    "source_grade",
    "source_repair_status",
    "source_repair_lane",
    "repair_clean_samples",
    "core_verdict",
    "core_blockers",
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
                writer.writerow(
                    {
                        field: row.get(field)
                        if field != "core_blockers"
                        else ";".join(row.get("core_blockers") or [])
                        for field in CSV_FIELDS
                    }
                )


def run_temperature_core_audit_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_temperature_core_audit_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
