#!/usr/bin/env python3
from __future__ import annotations

"""Build mandatory read-only City Passport v2 cards for active station cities."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.city_passport_v2 import (
    REPORT_SCHEMA_VERSION, REQUIRED_CLAIMS, SAFETY, SCHEMA_VERSION, digest,
    evidence_claim, validate_passport,
)
from core.market_source_passports import market_source_passport
from core.peak_timing_advisory import ICAO_TIMEZONES
from forecast.source_passports import source_passport_for_station
from work.temperature_units import market_unit_for_station
from work.wu_registry import WU_META


CONTRACT_SCHEMA = "city_passport_v2_contract_v1"


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def provenance(path: Path, field: str, *, note: str = "") -> dict[str, Any]:
    try:
        source = str(path.relative_to(ROOT))
    except ValueError:
        # Runtime ``new-chat`` is a symlink to a release directory.  CLI input
        # paths retain the symlink spelling while ``__file__.resolve()`` uses
        # the release spelling.  Preserve a stable repository-relative label
        # without resolving or weakening the evidence path.
        parts = path.parts
        source = str(path)
        for marker in ("config", "docs", "core", "forecast", "work"):
            if marker in parts:
                source = "/".join(parts[parts.index(marker):])
                break
    value = {"source": source, "field": field}
    if note:
        value["note"] = note
    return value


def load_contract(path: Path) -> tuple[dict[str, Any], str]:
    value = read_json(path)
    if value.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("City Passport v2 contract schema mismatch")
    if value.get("required_claims") != list(REQUIRED_CLAIMS):
        raise ValueError("City Passport v2 required claims changed")
    if value.get("safety") != SAFETY:
        raise ValueError("City Passport v2 contract safety mismatch")
    return value, digest(value)


def active_dna_rows(dna: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows: dict[str, Mapping[str, Any]] = {}
    for raw in dna.get("rows") or []:
        if not isinstance(raw, Mapping):
            continue
        station = str(raw.get("station_icao") or "").strip().upper()
        if not station:
            continue
        if station in rows:
            raise ValueError(f"duplicate active City DNA station: {station}")
        rows[station] = raw
    if not rows:
        raise ValueError("no active station cities in City DNA")
    return [rows[key] for key in sorted(rows)]


def build_passport(
    dna_row: Mapping[str, Any],
    profiles: Mapping[str, Any],
    *,
    dna_path: Path,
    profiles_path: Path,
) -> dict[str, Any]:
    station = str(dna_row.get("station_icao") or "").upper()
    city = str(dna_row.get("city") or station)
    wu = WU_META.get(station) or {}
    market_source = market_source_passport(station, city=city)
    forecast_source = source_passport_for_station(station)
    station_profiles = profiles.get("stations") or {}
    timing = station_profiles.get(station) if isinstance(station_profiles, Mapping) else None
    deep_passports = profiles.get("city_passports") or {}
    deep = deep_passports.get(station) if isinstance(deep_passports, Mapping) else None
    region_key = (profiles.get("station_regions") or {}).get(station)
    region_profile = (profiles.get("regions") or {}).get(region_key) if region_key else None
    timezone_name = str(wu.get("timezone") or ICAO_TIMEZONES.get(station) or "")
    source_known = bool(market_source.settlement_source)

    peak_value: Any = None
    peak_grade = "NO_EVIDENCE"
    peak_sources: list[Mapping[str, Any]] = []
    peak_reason = "no station or regional peak timing profile"
    if isinstance(timing, Mapping):
        peak_value = {
            "median_peak_local": timing.get("median_peak_local"),
            "p10_local": timing.get("p10_local"),
            "p90_local": timing.get("p90_local"),
            "observed_min_peak_local": timing.get("observed_min_peak_local"),
            "observed_max_peak_local": timing.get("observed_max_peak_local"),
            "sample_count": timing.get("sample_count"),
            "timing_variability": timing.get("timing_variability"),
        }
        peak_grade = "PROVEN" if profiles.get("profiles_are_official_clean") is True else "PARTIAL"
        peak_sources = [provenance(profiles_path, f"stations.{station}")]
        peak_reason = "station-specific official-clean historical timing profile"
    elif isinstance(region_profile, Mapping):
        peak_value = {**dict(region_profile), "region": region_key}
        peak_grade = "PARTIAL"
        peak_sources = [provenance(profiles_path, f"regions.{region_key}")]
        peak_reason = "regional fallback; not station-specific"

    dna_grade = str(dna_row.get("evidence_grade") or "NO_EVIDENCE")
    movement_profiles = list(dna_row.get("movement_profiles") or [])
    historical_sources = [provenance(dna_path, f"rows[{station}]")]
    deep_scenarios = list((deep or {}).get("weather_scenarios_to_record") or []) if isinstance(deep, Mapping) else []
    source_diagnostic = dict(dna_row.get("source_passport") or {})
    source_grade = "PROVEN" if source_known and not source_diagnostic else "PARTIAL"

    claims = {
        "settlement_station": evidence_claim(
            {
                "market_station": market_source.market_station,
                "settlement_station": market_source.settlement_station,
                "physical_pass_station": market_source.physical_pass_station,
                "settlement_source": market_source.settlement_source,
                "backend_observation_id": market_source.settlement_backend_observation_id,
                "backend_observation_name": market_source.settlement_backend_observation_name,
                "physical_settlement_role_divergence": market_source.physical_settlement_role_divergence,
            },
            "PROVEN" if source_known else "PARTIAL",
            [{"source": "core/market_source_passports.py", "field": station}],
            "explicit settlement-source contract" if source_known else "station identity exists but settlement source is not explicit",
        ),
        "geography": evidence_claim(
            {"forecast_region": forecast_source.region, "timing_region": region_key},
            "PARTIAL",
            [{"source": "forecast/source_passports.py", "field": station}, provenance(profiles_path, f"station_regions.{station}")],
            "regional contract only; not a surveyed geographic description",
        ),
        "elevation_m": evidence_claim(None, "NO_EVIDENCE", [], "no local primary elevation record; value not inferred"),
        "terrain_exposure": evidence_claim(
            {"coastal": None, "continental": None, "mountain": None},
            "NO_EVIDENCE",
            [],
            "terrain class requires direct city/station evidence; region names and scenario prompts are not proof",
        ),
        "timezone": evidence_claim(
            timezone_name or None,
            "PROVEN" if timezone_name else "NO_EVIDENCE",
            ([{"source": "work/wu_registry.py", "field": f"WU_META.{station}.timezone"}] if wu.get("timezone") else [{"source": "core/peak_timing_advisory.py", "field": f"ICAO_TIMEZONES.{station}"}] if timezone_name else []),
            "explicit station timezone registry" if timezone_name else "timezone absent from local registries",
        ),
        "market_temperature_unit": evidence_claim(
            market_unit_for_station(station),
            "PROVEN",
            [{"source": "work/temperature_units.py", "field": "market_unit_for_station"}],
            "frozen market-unit rule",
        ),
        "bucket_rules": evidence_claim(
            {
                "source_reporting_rule": market_source.source_reporting_rule,
                "market_bucket_rule": market_source.market_bucket_rule,
                "legacy_bucket_rule": market_source.bucket_rule,
            },
            "PROVEN" if source_known else "PARTIAL",
            [{"source": "core/market_source_passports.py", "field": station}],
            "source reporting and market interval rules remain distinct",
        ),
        "typical_heating": evidence_claim(None, "NO_EVIDENCE", [], "peak time does not prove a typical heating trajectory"),
        "peak_window": evidence_claim(peak_value, peak_grade, peak_sources, peak_reason),
        "weather_regimes": evidence_claim(
            {"watch_scenarios": deep_scenarios, "observed_regimes": []},
            "PARTIAL" if deep_scenarios else "NO_EVIDENCE",
            ([provenance(profiles_path, f"city_passports.{station}.weather_scenarios_to_record")] if deep_scenarios else []),
            "watch scenarios are hypotheses to record, not established city regimes",
        ),
        "source_quality_and_lag": evidence_claim(
            {
                "source_contract_status": forecast_source.status,
                "actual_sources": list(forecast_source.actual_sources),
                "source_policy": forecast_source.source_policy,
                "city_dna_source_diagnostic": source_diagnostic,
                "observed_latency_seconds": None,
            },
            source_grade,
            [{"source": "forecast/source_passports.py", "field": station}, *historical_sources],
            "source identities are recorded; an exact latency distribution is not inferred",
        ),
        "historical_reversals": evidence_claim(
            {
                "noise_cases": int(dna_row.get("noise_cases") or 0),
                "movement_profiles": movement_profiles,
                "traits": list(dna_row.get("traits") or []),
            },
            dna_grade if movement_profiles or int(dna_row.get("noise_cases") or 0) else "NO_EVIDENCE",
            historical_sources if movement_profiles or int(dna_row.get("noise_cases") or 0) else [],
            "City DNA evidence grade describes pattern repeatability, not profitability",
        ),
        "historical_reached_next": evidence_claim(None, "NO_EVIDENCE", [], "no normalized reached-next city statistic in current evidence inputs"),
        "station_to_market_lag": evidence_claim(None, "NO_EVIDENCE", [], "no normalized station-to-market lag distribution in current evidence inputs"),
    }
    counts = Counter(str(value["evidence_grade"]) for value in claims.values())
    passport = {
        "schema_version": SCHEMA_VERSION,
        "station_icao": station,
        "city": city,
        "active_identity_source": "city_dna_audit_v1.station_icao",
        "claims": claims,
        "claim_counts": {grade: counts.get(grade, 0) for grade in ("PROVEN", "PARTIAL", "NO_EVIDENCE", "CONTRADICTED")},
        "safety": dict(SAFETY),
    }
    passport["passport_sha256"] = digest(passport)
    validate_passport(passport)
    return passport


def build_report(
    *,
    contract_path: Path,
    dna_path: Path,
    profiles_path: Path,
    generated_at: datetime,
) -> dict[str, Any]:
    _, contract_sha = load_contract(contract_path)
    dna = read_json(dna_path)
    profiles = read_json(profiles_path)
    passports = [
        build_passport(row, profiles, dna_path=dna_path, profiles_path=profiles_path)
        for row in active_dna_rows(dna)
    ]
    stations = [row["station_icao"] for row in passports]
    if len(stations) != len(set(stations)):
        raise ValueError("City Passport v2 output station duplication")
    grade_counts = Counter(
        claim["evidence_grade"]
        for row in passports for claim in row["claims"].values()
    )
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at_utc": generated_at.astimezone(timezone.utc).isoformat(),
        "contract_sha256": contract_sha,
        "coverage": {
            "active_station_cities": len(passports),
            "passport_rows": len(passports),
            "missing_station_cities": [],
            "duplicate_station_cities": [],
            "all_required_claims_present": all(set(row["claims"]) == set(REQUIRED_CLAIMS) for row in passports),
            "status": "PROVEN",
        },
        "claim_evidence_counts": {grade: grade_counts.get(grade, 0) for grade in ("PROVEN", "PARTIAL", "NO_EVIDENCE", "CONTRADICTED")},
        "passports": passports,
        "safety": dict(SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, default=ROOT / "config/city_passport_v2.json")
    parser.add_argument("--city-dna", type=Path, default=ROOT / "docs/control_cases/city_dna_audit_v1.json")
    parser.add_argument("--peak-profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/city_passport_v2/latest.json")
    args = parser.parse_args()
    report = build_report(
        contract_path=args.contract,
        dna_path=args.city_dna,
        profiles_path=args.peak_profiles,
        generated_at=datetime.now(timezone.utc),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    incoming = args.output.with_suffix(args.output.suffix + ".tmp")
    incoming.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    incoming.replace(args.output)
    print(json.dumps({"coverage": report["coverage"], **SAFETY}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
