#!/usr/bin/env python3
"""Collect public NOAA/AWC observations directly on Server68.

Shadow mode is the default and cannot wake the canonical bridge.  Active mode
uses the same immutable receipt schema as the former transported intake, but
still owns no reached, model, book, paper or economic state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import sys
import urllib.request
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.all_city_source_fast_check_v1 import latest_rows_by_station  # noqa: E402
from core.event_source_authority_v1 import (  # noqa: E402
    NOAA_WRH,
    declared_event_station_dates,
    exact_event_source_authority,
)
from core.noaa_direct_intake_v1 import (  # noqa: E402
    metar_bulletin_time,
    observed_temperature_c,
    project_awc_metar,
    utc_time,
)
from core.peak_timing_advisory import ICAO_TIMEZONES  # noqa: E402
from core.source_first_seen_clock_v1 import advance_first_seen_clock  # noqa: E402


STATE_SCHEMA = "noaa_direct_intake_state_v1"
REPORT_SCHEMA = "noaa_direct_intake_report_v1"
BATCH_SCHEMA = "source_high_water_receipt_pull_batch_v1"
RECEIPT_SCHEMA = "source_high_water_receipt_v1"


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def sha256_json(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()


def eligible_cases(
    source_contract: dict[str, Any], now_utc: datetime,
) -> dict[str, tuple[str, dict[str, Any]]]:
    declared = declared_event_station_dates(source_contract, provider=NOAA_WRH)
    result: dict[str, tuple[str, dict[str, Any]]] = {}
    for station, _declared_date in sorted(declared):
        timezone_name = str(ICAO_TIMEZONES.get(station) or "")
        if not timezone_name:
            continue
        local_date = now_utc.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        authority, _reason = exact_event_source_authority(
            source_contract, station=station, local_date=local_date,
        )
        if authority is None or authority.get("provider") != NOAA_WRH:
            continue
        result[station] = (local_date, authority)
    return result


def seed_cases_from_ladder(state: dict[str, Any], ladder: dict[str, Any]) -> None:
    cases = state.setdefault("cases", {})
    values = ladder.get("aviation_max_by_case")
    values = values if isinstance(values, dict) else {}
    for case_key, row in values.items():
        if case_key in cases or not isinstance(row, dict):
            continue
        value = row.get("retained_station_day_high_water_c")
        try:
            maximum = float(value)
        except (TypeError, ValueError):
            continue
        cases[case_key] = {
            "high_water_c": maximum,
            "seed_authority": "server68_canonical_ladder",
            "seeded_without_transition": True,
        }


def build_receipt(
    *, station: str, local_date: str, old_max: float, new_max: float,
    observation: dict[str, Any], observation_id: str, first_seen_at: str,
    persisted_at: str, mode: str,
) -> dict[str, Any]:
    identity = {
        "station": station,
        "local_date": local_date,
        "previous_max_c": old_max,
        "new_max_c": new_max,
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": first_seen_at,
        "source_persisted_at_utc": persisted_at,
    }
    return {
        "schema_version": RECEIPT_SCHEMA,
        "receipt_id": sha256_json(identity),
        **identity,
        "provider": "metar_noaa_fast_batch",
        "intake_publisher": "server68_noaa_direct_intake_v1",
        "intake_mode": mode,
        "source_first_seen_status": "PROVEN",
        "source_observation": observation,
        "source_observation_sha256": sha256_json(observation),
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def compare_executor_control(
    observations: dict[str, dict[str, Any]], control: dict[str, Any],
    *, now_utc: datetime,
) -> dict[str, Any]:
    matched = 0
    matched_identities: list[str] = []
    direct_ahead: list[dict[str, Any]] = []
    control_ahead: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    for station, direct in sorted(observations.items()):
        row = control.get(station)
        row = row if isinstance(row, dict) else {}
        legacy = row.get("last_good_metar")
        legacy = legacy if isinstance(legacy, dict) else {}
        direct_id = str(direct.get("source_observation_id") or "")
        legacy_id = str(row.get("last_good_metar_observation_id") or "")
        direct_raw = str((direct.get("observation") or {}).get("raw") or "")
        legacy_raw = str(legacy.get("raw") or "")
        direct_observed = str((direct.get("observation") or {}).get("obs_dt") or "")
        legacy_observed = str(legacy.get("obs_dt") or "")
        direct_time = utc_time(direct_observed)
        control_time = utc_time(legacy_observed)
        if control_time is None and legacy_raw:
            control_time = metar_bulletin_time(legacy_raw, now_utc)
        # Older executor projections can leave ``obs_dt`` empty for bulletin
        # days 29-31.  Equal canonical raw METAR rows still carry one exact
        # DDHHMMZ source timestamp, which is what the reached validator uses.
        timestamp_match = direct_observed == legacy_observed or (
            bool(direct_raw) and direct_raw == legacy_raw
        )
        fields = {
            "observation_id": direct_id == legacy_id,
            "raw": direct_raw == legacy_raw,
            "temperature": observed_temperature_c(direct.get("observation") or {})
            == observed_temperature_c(legacy),
            "observed_at": timestamp_match,
        }
        if all(fields.values()):
            matched += 1
            matched_identities.append(f"{station}|{direct_id}")
        elif (
            direct_time is not None and control_time is not None
            and direct_time > control_time
        ):
            direct_ahead.append({
                "station": station,
                "direct_observation_id": direct_id,
                "control_observation_id": legacy_id,
                "direct_observed_at": direct_time.isoformat(),
                "control_observed_at": control_time.isoformat(),
            })
        elif (
            direct_time is not None and control_time is not None
            and control_time > direct_time
        ):
            control_ahead.append({
                "station": station,
                "direct_observation_id": direct_id,
                "control_observation_id": legacy_id,
                "direct_observed_at": direct_time.isoformat(),
                "control_observed_at": control_time.isoformat(),
            })
        else:
            mismatches.append({
                "station": station,
                "field_matches": fields,
                "direct_observation_id": direct_id,
                "control_observation_id": legacy_id,
                "direct_observed_at": direct_observed,
                "control_observed_at": legacy_observed,
            })
    return {
        "compared": len(observations),
        "matched": matched,
        "matched_identities": matched_identities,
        "direct_ahead_count": len(direct_ahead),
        "direct_ahead": direct_ahead,
        "control_ahead_count": len(control_ahead),
        "control_ahead": control_ahead,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
    }


def run_cycle(
    *, rows: list[dict[str, Any]], source_contract: dict[str, Any],
    state: dict[str, Any], ladder_state: dict[str, Any],
    executor_control: dict[str, Any], output_root: Path, mode: str,
    now_utc: datetime,
) -> dict[str, Any]:
    if mode not in {"shadow", "active"}:
        raise ValueError("direct intake mode invalid")
    state = dict(state) if state.get("schema_version") == STATE_SCHEMA else {
        "schema_version": STATE_SCHEMA,
        "cases": {},
        "stations": {},
    }
    seed_cases_from_ladder(state, ladder_state)
    cases = state.setdefault("cases", {})
    station_state = state.setdefault("stations", {})
    case_roster = eligible_cases(source_contract, now_utc)
    by_station = latest_rows_by_station(rows)
    receipt_ids: list[str] = []
    observations: dict[str, dict[str, Any]] = {}
    diagnostics: list[dict[str, Any]] = []
    receipts_root = output_root / "receipts"

    for station, (expected_date, authority) in sorted(case_roster.items()):
        row = by_station.get(station)
        if row is None:
            diagnostics.append({"station": station, "reason": "awc_observation_missing"})
            continue
        observation = project_awc_metar(station, row, received_at_utc=now_utc)
        if observation is None:
            diagnostics.append({"station": station, "reason": "awc_observation_invalid"})
            continue
        observed = utc_time(observation.get("obs_dt"))
        timezone_name = str(ICAO_TIMEZONES.get(station) or "")
        local_date = (
            observed.astimezone(ZoneInfo(timezone_name)).date().isoformat()
            if observed is not None and timezone_name else ""
        )
        if local_date != expected_date:
            diagnostics.append({
                "station": station,
                "reason": "observation_local_date_mismatch",
                "expected_date": expected_date,
                "observation_date": local_date,
            })
            continue
        prior = station_state.get(station)
        prior = prior if isinstance(prior, dict) else {}
        clock = advance_first_seen_clock(
            previous_observation_id=prior.get("source_observation_id"),
            previous_first_seen_at_utc=prior.get("source_first_seen_at_utc"),
            previous_first_seen_by_id=prior.get("source_first_seen_by_id"),
            payload=observation,
            received_at_utc=now_utc.isoformat(),
        )
        observation_id = str(clock.get("source_observation_id") or "")
        if clock.get("status") != "PROVEN" or not observation_id:
            diagnostics.append({"station": station, "reason": "observation_identity_unproven"})
            continue
        station_state[station] = {
            "source_observation_id": observation_id,
            "source_first_seen_at_utc": clock.get("source_first_seen_at_utc"),
            "source_first_seen_by_id": clock.get("source_first_seen_by_id") or {},
            "observed_at_utc": observation.get("obs_dt"),
            "updated_at_utc": now_utc.isoformat(),
        }
        observations[station] = {
            "source_observation_id": observation_id,
            "source_first_seen_at_utc": clock.get("source_first_seen_at_utc"),
            "observation": observation,
            "event_source_authority": {
                key: authority.get(key) for key in (
                    "status", "provider", "station", "local_date", "market_unit",
                    "bucket_rule", "event_slug", "resolution_source_url",
                    "resolution_table_or_field", "contract_hash",
                )
            },
        }
        temperature = observed_temperature_c(observation)
        case_key = f"{station}|{local_date}"
        case = cases.get(case_key)
        case = case if isinstance(case, dict) else {}
        old_max = case.get("high_water_c")
        try:
            old_max = float(old_max)
        except (TypeError, ValueError):
            old_max = None
        if temperature is None:
            diagnostics.append({"station": station, "reason": "temperature_missing"})
            continue
        if old_max is None:
            cases[case_key] = {
                "high_water_c": temperature,
                "source_observation_id": observation_id,
                "seed_authority": "first_direct_observation",
                "seeded_without_transition": True,
            }
            continue
        if temperature <= old_max:
            continue
        persisted = now_utc.isoformat(timespec="seconds")
        receipt = build_receipt(
            station=station, local_date=local_date, old_max=old_max,
            new_max=temperature, observation=observation,
            observation_id=observation_id,
            first_seen_at=str(clock["source_first_seen_at_utc"]),
            persisted_at=persisted, mode=mode,
        )
        receipt_path = receipts_root / f"{receipt['receipt_id']}.json"
        if receipt_path.exists():
            if sha256_json(read_json(receipt_path)) != sha256_json(receipt):
                raise ValueError("immutable direct receipt collision")
        else:
            atomic_json(receipt_path, receipt)
        atomic_json(output_root / "latest.json", receipt)
        receipt_ids.append(str(receipt["receipt_id"]))
        cases[case_key] = {
            "high_water_c": temperature,
            "source_observation_id": observation_id,
            "receipt_id": receipt["receipt_id"],
            "advanced_at_utc": persisted,
        }

    comparison = compare_executor_control(
        observations, executor_control, now_utc=now_utc,
    )
    equivalence = state.setdefault("equivalence_observations", {})
    for identity in comparison.get("matched_identities") or []:
        equivalence.setdefault(identity, {
            "first_matched_at_utc": now_utc.isoformat(),
            "status": "MATCH",
        })
    if len(equivalence) > 1024:
        equivalence = dict(list(equivalence.items())[-1024:])
        state["equivalence_observations"] = equivalence
    state["updated_at_utc"] = now_utc.isoformat()
    state["mode"] = mode
    atomic_json(output_root / "state.json", state)
    atomic_json(output_root / "observations_latest.json", {
        "schema_version": "noaa_direct_observation_snapshot_v1",
        "captured_at_utc": now_utc.isoformat(),
        "observations": observations,
        "safety": {"decision_influence": False, "trading_mutations": 0},
    })
    atomic_json(output_root / "batch.json", {
        "schema_version": BATCH_SCHEMA,
        "receipt_ids": receipt_ids,
        "shadow_only": mode == "shadow",
        "trading_mutations": 0,
    })
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": now_utc.isoformat(),
        "mode": mode,
        "eligible_station_count": len(case_roster),
        "received_station_count": len(observations),
        "new_receipt_count": len(receipt_ids),
        "receipt_ids": receipt_ids,
        "control_comparison": comparison,
        "cumulative_equivalence": {
            "matched_identity_count": len(equivalence),
            "matched_station_count": len({
                identity.split("|", 1)[0] for identity in equivalence
            }),
        },
        "diagnostics": diagnostics,
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "trading_mutations": 0,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }
    atomic_json(output_root / "report.json", report)
    return report


def fetch_rows(stations: list[str], endpoint: str, timeout: float) -> list[dict[str, Any]]:
    url = endpoint + ",".join(stations) + "&format=json&taf=false&hours=2"
    request = urllib.request.Request(url, headers={"User-Agent": "Polymeteo/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        value = json.loads(response.read().decode("utf-8"))
    if not isinstance(value, list):
        raise ValueError("AWC response is not a list")
    return [row for row in value if isinstance(row, dict)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-contract", type=Path, required=True)
    parser.add_argument("--ladder-state", type=Path, required=True)
    parser.add_argument("--executor-control-state", type=Path)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument(
        "--mode", choices=("shadow", "active"),
        default=os.environ.get("POLYMETEO_NOAA_DIRECT_INTAKE_MODE", "shadow"),
    )
    parser.add_argument(
        "--endpoint",
        default="https://aviationweather.gov/api/data/metar?ids=",
    )
    parser.add_argument("--timeout", type=float, default=5.0)
    args = parser.parse_args()
    now_utc = datetime.now(timezone.utc)
    source_contract = read_json(args.source_contract)
    roster = eligible_cases(source_contract, now_utc)
    if not roster:
        raise SystemExit("no eligible NOAA event-contract cases")
    rows = fetch_rows(sorted(roster), args.endpoint, args.timeout)
    report = run_cycle(
        rows=rows,
        source_contract=source_contract,
        state=read_json(args.output_root / "state.json"),
        ladder_state=read_json(args.ladder_state),
        executor_control=(
            read_json(args.executor_control_state)
            if args.executor_control_state else {}
        ),
        output_root=args.output_root,
        mode=args.mode,
        now_utc=now_utc,
    )
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
