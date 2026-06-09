#!/usr/bin/env python3
"""Per-city thermal profile audit for launch readiness.

Read-only: no orders and no live flags.  This report explains whether each
city's day is still warming, plateauing, or already spent, and adds simple
weather/city-profile modifiers so trade gates are not blind to physics.
"""

from __future__ import annotations

import csv
import json
import math
import re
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
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_city_profile_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_city_profile_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_city_profile_audit.csv"

COASTAL_OR_MARINE = {"EGLC", "EHAM", "FACT", "HKO", "KHOU", "KLAX", "KMIA", "KSEA", "LFPB", "LLBG", "LTFM", "NZWN", "RJTT", "RKPK", "RKSI", "ZGSZ", "ZSQD", "ZSPD"}
CONTINENTAL_FAST = {"KDAL", "KAUS", "LEMD", "LTAC", "UUWW"}
CONTINENTAL_MIXED = {"EDDM", "EFHK", "EPWA", "KATL", "KLGA", "KORD", "LIMC", "ZUUU"}
US_F = {"KAUS", "KATL", "KDAL", "KHOU", "KLAX", "KLGA", "KMIA", "KORD", "KSEA"}
ASIA = {"HKO", "RJTT", "RKPK", "RKSI", "ZGSZ", "ZSQD", "ZSPD", "ZUUU"}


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


def latest_rows_by_city(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_icao: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        previous = by_icao.get(icao)
        # Corridor rows in one cycle share the same thermal snapshot; keep the
        # strongest/first row but prefer pass rows when present.
        if previous is None:
            by_icao[icao] = row
            continue
        prev_rank = 0 if previous.get("thermal_core_corridor_decision") == "pass_live_corridor" else 1
        rank = 0 if row.get("thermal_core_corridor_decision") == "pass_live_corridor" else 1
        if rank < prev_rank:
            by_icao[icao] = row
    return [by_icao[key] for key in sorted(by_icao)]


def city_profile(icao: str) -> str:
    if icao in US_F:
        return "US/Fahrenheit airport"
    if icao in ASIA:
        return "Asia settlement-airport"
    if icao in COASTAL_OR_MARINE:
        return "marine/coastal brake"
    if icao in CONTINENTAL_FAST:
        return "continental fast-warm"
    if icao in CONTINENTAL_MIXED:
        return "continental mixed"
    return "generic"


def weather_modifiers(condition: Any) -> tuple[list[str], str]:
    text = str(condition or "").upper()
    modifiers: list[str] = []
    if any(token in text for token in ("SKC", "CLR", "FEW")):
        modifiers.append("sun_support")
    if any(token in text for token in ("BKN", "OVC", "VV")):
        modifiers.append("cloud_brake")
    if any(token in text for token in ("RA", "RAIN", "SHRA", "TS")):
        modifiers.append("rain_brake")
    wind_match = re.search(r"WIND\s+([0-9.]+)KT", text)
    wind_kt = safe_float(wind_match.group(1)) if wind_match else None
    if wind_kt is not None and wind_kt >= 12:
        modifiers.append("wind_brake")
    if not modifiers:
        modifiers.append("weather_neutral")
    if "cloud_brake" in modifiers or "rain_brake" in modifiers or "wind_brake" in modifiers:
        posture = "weather_limits_breakout"
    elif "sun_support" in modifiers:
        posture = "weather_supports_warming"
    else:
        posture = "weather_neutral"
    return modifiers, posture


def phase(row: Mapping[str, Any]) -> tuple[str, str]:
    klass = str(row.get("thermal_core_class") or "")
    warm60 = safe_float(row.get("thermal_core_warm_rate_60m_c_h"))
    stall_h = safe_float(row.get("thermal_core_post_peak_stall_h"))
    remaining = safe_float(row.get("thermal_core_expected_remaining_gain_c"))
    peak = safe_float(row.get("thermal_core_peak_hour"))
    if "post_peak_stall" in klass or (stall_h is not None and stall_h >= 0.5):
        return "spent_or_plateau", "peak/stall already visible"
    if "fast_warm" in klass or (warm60 is not None and warm60 >= 3.0):
        return "active_fast_warm", "warming speed is high"
    if "slow_warm" in klass or (warm60 is not None and warm60 <= 0.6):
        if remaining is not None and remaining <= 0.7:
            return "near_plateau", "slow recent warming and little remaining gain"
        return "slow_warm_watch", "slow recent warming but remaining gain is not exhausted"
    if peak is None:
        return "phase_uncertain", "peak time missing"
    return "normal_warm", "no strong thermal phase"


def proof_strength(row: Mapping[str, Any]) -> str:
    phase_name, _ = phase(row)
    peak = safe_float(row.get("thermal_core_peak_hour"))
    stall_h = safe_float(row.get("thermal_core_post_peak_stall_h"))
    age = safe_float(row.get("thermal_core_actual_temp_age_min"))
    if age is not None and age > 60:
        return "blocked_stale_actual"
    if phase_name == "spent_or_plateau" and peak is not None and stall_h is not None and stall_h >= 0.5:
        return "strong_plateau_proof"
    if phase_name in {"spent_or_plateau", "near_plateau"}:
        return "medium_plateau_proof"
    if phase_name == "active_fast_warm":
        return "breakout_risk"
    return "weak_or_open_day"


def action_for(row: Mapping[str, Any], profile: str, weather_posture: str, proof: str) -> str:
    decision = str(row.get("thermal_core_corridor_decision") or "")
    label = str(row.get("thermal_core_label") or "")
    if proof == "blocked_stale_actual":
        return "do_not_trade_refresh_source"
    if decision == "pass_live_corridor" and label == "confirmed_bucket_lag":
        return "paper_or_live_review_confirmed_lag"
    if decision == "pass_live_corridor" and label == "post_peak_upper_NO":
        return "paper_or_live_review_upper_no"
    if proof == "breakout_risk" or weather_posture == "weather_supports_warming":
        return "avoid_upper_no_until_stall"
    if profile == "marine/coastal brake" and proof in {"medium_plateau_proof", "strong_plateau_proof"}:
        return "watch_upper_no_and_confirmed_lag"
    return "collect_and_wait"


def build_rows(source_rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in latest_rows_by_city(source_rows):
        icao = str(row.get("icao") or "").strip().upper()
        profile = city_profile(icao)
        modifiers, weather_posture = weather_modifiers(row.get("thermal_core_weather_condition"))
        phase_name, phase_reason = phase(row)
        proof = proof_strength(row)
        output.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": row.get("local_date"),
                "profile": profile,
                "phase": phase_name,
                "phase_reason": phase_reason,
                "plateau_proof": proof,
                "weather_modifiers": modifiers,
                "weather_posture": weather_posture,
                "action": action_for(row, profile, weather_posture, proof),
                "day_max_c": row.get("thermal_core_day_max_c"),
                "current_c": row.get("thermal_core_current_c"),
                "peak_local": row.get("thermal_core_peak_local"),
                "stall_h": row.get("thermal_core_post_peak_stall_h"),
                "warm30_c_h": row.get("thermal_core_warm_rate_30m_c_h"),
                "warm60_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
                "warm120_c_h": row.get("thermal_core_warm_rate_120m_c_h"),
                "remaining_gain_c": row.get("thermal_core_expected_remaining_gain_c"),
                "actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
                "source_risk": row.get("thermal_core_source_risk"),
                "weather_condition": row.get("thermal_core_weather_condition"),
                "corridor_decision": row.get("thermal_core_corridor_decision"),
                "corridor_permission": row.get("thermal_core_corridor_permission"),
                "corridor_reason": row.get("thermal_core_corridor_reason"),
            }
        )
    return output


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "cities": len(rows),
        "by_phase": dict(Counter(str(row.get("phase")) for row in rows)),
        "by_plateau_proof": dict(Counter(str(row.get("plateau_proof")) for row in rows)),
        "by_profile": dict(Counter(str(row.get("profile")) for row in rows)),
        "by_action": dict(Counter(str(row.get("action")) for row in rows)),
    }


def build_payload(*, input_json: Path = INPUT_JSON, generated_at_utc: Optional[str] = None) -> Dict[str, Any]:
    payload = read_json(input_json, {})
    rows = build_rows(rows_from_payload(payload if isinstance(payload, Mapping) else {}))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_city_profile_audit",
        "read_only": True,
        "source_paths": {"thermal_core_live_corridor": str(input_json)},
        "summary": summarize(rows),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core City Profile Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only profile audit**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- By phase: `{summary.get('by_phase')}`",
        f"- By plateau proof: `{summary.get('by_plateau_proof')}`",
        f"- By action: `{summary.get('by_action')}`",
        "",
        "| City | Profile | Phase | Proof | Weather | Action | Key numbers |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        numbers = (
            f"max={row.get('day_max_c')}C, peak={row.get('peak_local')}, "
            f"stall={row.get('stall_h')}h, warm60={row.get('warm60_c_h')}C/h, "
            f"age={row.get('actual_temp_age_min')}m"
        )
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('profile')} | {row.get('phase')} | "
            f"{row.get('plateau_proof')} | {','.join(row.get('weather_modifiers') or [])} | "
            f"{row.get('action')} | {numbers} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_city_profile_audit(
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
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "profile",
        "phase",
        "plateau_proof",
        "weather_posture",
        "action",
        "day_max_c",
        "current_c",
        "peak_local",
        "stall_h",
        "warm60_c_h",
        "remaining_gain_c",
        "actual_temp_age_min",
        "corridor_decision",
        "corridor_permission",
    ]
    csv_rows = []
    for row in payload.get("rows") or []:
        flat = dict(row)
        flat["weather_modifiers"] = "|".join(str(item) for item in (row.get("weather_modifiers") or []))
        csv_rows.append(flat)
    write_csv(output_csv, csv_rows, fieldnames)
    return payload


def main() -> int:
    payload = run_thermal_core_city_profile_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_city_profile_audit "
        f"cities={summary.get('cities')} "
        f"phases={summary.get('by_phase')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
