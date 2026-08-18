#!/usr/bin/env python3
"""Event-driven, observation-only fast heating state.

Consumes the minute WU state and emits one assessment per *new station
observation*.  Repeated wrapper refreshes never manufacture a new trend.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.fast_causal_heating_v1 import (  # noqa: E402
    attach_calibrated_remaining_gain,
    climatological_phase,
    observed_heating_assessment,
)


STATE_SCHEMA = "fast_causal_heating_state_v1"
REPORT_SCHEMA = "fast_causal_heating_report_v1"
SAFETY = {
    "paper_only": True, "shadow_only": True, "decision_influence": False,
    "orders_sent": False, "telegram_sent": False,
    "live_changed": False, "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def sha256_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def to_c(value: Any, unit: str) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return (result - 32.0) * 5.0 / 9.0 if unit.upper() == "F" else result


def normalize(row: dict[str, Any]) -> dict[str, Any] | None:
    station = str(row.get("station") or "").upper()
    local_date = str(row.get("observed_local_date") or "")
    observed = str(row.get("observed_at_utc") or "")
    captured = str(row.get("captured_at_utc") or row.get("received_at_utc") or "")
    if not station or not local_date or not observed or not captured:
        return None
    unit = str(row.get("native_unit") or "C")
    current_c = row.get("temp_c")
    maximum_native = row.get("effective_local_day_max_native")
    if maximum_native is None:
        maximum_native = row.get("local_day_max_native")
    maximum_c = to_c(maximum_native, unit)
    if current_c is None:
        current_c = to_c(row.get("temp_native"), unit)
    if current_c is None or maximum_c is None:
        return None
    return {
        "station": station,
        "local_date": local_date,
        "observed_at_utc": observed,
        "captured_at_utc": captured,
        "observed_local_time": row.get("observed_local_time"),
        "current_temp_c": round(float(current_c), 3),
        "observed_max_c": round(float(maximum_c), 3),
        "source": "wu_fast_current",
        "source_row_sha256": sha256_json(row),
    }


def initialize_state(contract_sha256: str, reference: datetime) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": "FAST_CAUSAL_HEATING_V1",
        "activation_boundary_utc": reference.isoformat(),
        "contract_sha256": contract_sha256,
        "history": {},
        "latest_assessments": {},
        "processed_observation_count": 0,
        "safety": dict(SAFETY),
    }


def process(
    source: dict[str, Any], state: dict[str, Any], contract: dict[str, Any],
    *, reference: datetime, profiles: dict[str, Any] | None = None,
    calibration: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    history = dict(state.get("history") or {})
    latest = dict(state.get("latest_assessments") or {})
    appended: list[dict[str, Any]] = []
    rows = source.get("last_cycle") if isinstance(source.get("last_cycle"), list) else []
    max_age = float(contract["freshness"]["max_station_age_minutes"])
    station_profiles = (
        profiles.get("stations")
        if isinstance((profiles or {}).get("stations"), dict) else {}
    )
    for raw in rows:
        if not isinstance(raw, dict) or raw.get("fetch_status") != "ok":
            continue
        current = normalize(raw)
        if current is None:
            continue
        key = f"{current['station']}|{current['local_date']}"
        slot = history.get(key) if isinstance(history.get(key), dict) else {}
        previous = slot.get("latest") if isinstance(slot.get("latest"), dict) else None
        if previous and previous.get("observed_at_utc") == current["observed_at_utc"]:
            continue
        assessment = observed_heating_assessment(
            current, previous,
            computed_at_utc=reference.isoformat(),
            max_station_age_minutes=max_age,
        )
        profile = (
            station_profiles.get(current["station"])
            if isinstance(station_profiles.get(current["station"]), dict) else {}
        )
        phase = climatological_phase(current.get("observed_local_time"), profile)
        assessment = attach_calibrated_remaining_gain(
            assessment, phase=phase, calibration=calibration or {},
        )
        assessment["observation_id"] = sha256_json({
            "station": current["station"], "local_date": current["local_date"],
            "observed_at_utc": current["observed_at_utc"],
            "source_row_sha256": current["source_row_sha256"],
        })
        assessment["activation_boundary_utc"] = state["activation_boundary_utc"]
        assessment["contract_sha256"] = state["contract_sha256"]
        history[key] = {"previous": previous, "latest": current}
        latest[key] = assessment
        appended.append(assessment)
    result = dict(state)
    result.update({
        "updated_at_utc": reference.isoformat(),
        "history": history,
        "latest_assessments": latest,
        "processed_observation_count": int(state.get("processed_observation_count") or 0) + len(appended),
        "last_cycle_new_observations": len(appended),
    })
    return result, appended


def run(args: argparse.Namespace, *, reference: datetime | None = None) -> dict[str, Any]:
    reference = reference or datetime.now(timezone.utc)
    contract = read_json(args.config)
    contract_sha256 = sha256_json(contract)
    state = read_json(args.state)
    if not state:
        state = initialize_state(contract_sha256, reference)
    if state.get("schema_version") != STATE_SCHEMA or state.get("contract_sha256") != contract_sha256:
        raise ValueError("fast causal heating state/contract identity mismatch")
    next_state, appended = process(
        read_json(args.source), state, contract, reference=reference,
        profiles=read_json(args.profiles), calibration=read_json(args.calibration),
    )
    atomic_json(args.state, next_state)
    append_jsonl(args.journal, appended)
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "activation_boundary_utc": next_state["activation_boundary_utc"],
        "new_observations": len(appended),
        "total_observations": next_state["processed_observation_count"],
        "stations": len(next_state["latest_assessments"]),
        "verdicts": {
            verdict: sum(
                row.get("verdict") == verdict
                for row in next_state["latest_assessments"].values()
            )
            for verdict in (
                "HEATING_CONTINUES", "HEATING_LIMITED", "COOLING_STARTED",
                "OBSERVATION_PENDING", "NO_EVIDENCE",
            )
        },
        "safety": dict(SAFETY),
    }
    atomic_json(args.report, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "config/fast_causal_heating_v1.json")
    parser.add_argument("--source", type=Path, default=ROOT / "outputs/wu_fast_current_state.json")
    parser.add_argument("--profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json")
    parser.add_argument("--calibration", type=Path, default=ROOT / "config/fast_causal_heating_remaining_gain_calibration_v1.json")
    parser.add_argument("--state", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/state.json")
    parser.add_argument("--journal", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/journal.jsonl")
    parser.add_argument("--report", type=Path, default=ROOT / "outputs/fast_causal_heating_v1/latest.json")
    args = parser.parse_args()
    print(json.dumps(run(args), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
