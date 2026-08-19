from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from core.city_passport_v2 import (
    REPORT_SCHEMA_VERSION, REQUIRED_CLAIMS, SAFETY, causal_context,
    no_evidence_passport, validate_passport,
)
from work.build_city_passport_v2 import ROOT, build_report, provenance


NOW = datetime(2026, 8, 19, 7, 20, tzinfo=timezone.utc)


def test_all_active_station_cities_have_mandatory_read_only_passport() -> None:
    report = build_report(
        contract_path=ROOT / "config/city_passport_v2.json",
        dna_path=ROOT / "docs/control_cases/city_dna_audit_v1.json",
        profiles_path=ROOT / "config/peak_timing_profiles.json",
        generated_at=NOW,
    )

    assert report["schema_version"] == REPORT_SCHEMA_VERSION
    assert report["coverage"] == {
        "active_station_cities": 50,
        "passport_rows": 50,
        "missing_station_cities": [],
        "duplicate_station_cities": [],
        "all_required_claims_present": True,
        "status": "PROVEN",
    }
    assert report["safety"] == SAFETY
    assert all(row["station_icao"] for row in report["passports"])
    assert not any(row["station_icao"].startswith("CITY:") for row in report["passports"])
    for passport in report["passports"]:
        validate_passport(passport)
        assert set(passport["claims"]) == set(REQUIRED_CLAIMS)
        assert passport["safety"]["decision_influence"] is False
        assert passport["safety"]["bucket_selection_influence"] is False
        assert passport["safety"]["gate_influence"] is False
        assert passport["safety"]["sizing_influence"] is False
        assert passport["safety"]["cohort_influence"] is False
        assert passport["safety"]["pnl_influence"] is False


def test_unknown_claims_are_explicit_no_evidence_not_inferred() -> None:
    report = build_report(
        contract_path=ROOT / "config/city_passport_v2.json",
        dna_path=ROOT / "docs/control_cases/city_dna_audit_v1.json",
        profiles_path=ROOT / "config/peak_timing_profiles.json",
        generated_at=NOW,
    )
    by_station = {row["station_icao"]: row for row in report["passports"]}
    rctp = by_station["RCTP"]

    assert rctp["claims"]["elevation_m"]["value"] is None
    assert rctp["claims"]["elevation_m"]["evidence_grade"] == "NO_EVIDENCE"
    assert rctp["claims"]["terrain_exposure"]["value"] == {
        "coastal": None, "continental": None, "mountain": None,
    }
    assert rctp["claims"]["station_to_market_lag"]["value"] is None
    assert rctp["claims"]["historical_reached_next"]["value"] is None


def test_causal_context_records_card_without_monetary_permission() -> None:
    passport = no_evidence_passport("RPLL", reason="test_fixture")
    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "passports": [passport],
        "safety": dict(SAFETY),
    }

    context = causal_context(report, station="RPLL", captured_at=NOW)

    assert context["status"] == "RECORDED"
    assert context["passport_sha256"] == passport["passport_sha256"]
    assert context["safety"] == SAFETY
    assert context["safety"]["decision_influence"] is False
    assert context["safety"]["monetary_permission"] is False


def test_missing_passport_is_visible_but_never_blocks_or_guesses() -> None:
    context = causal_context({}, station="LTFM", captured_at=NOW)

    assert context["status"] == "NO_EVIDENCE"
    assert context["passport"]["station_icao"] == "LTFM"
    assert all(
        claim["evidence_grade"] == "NO_EVIDENCE"
        for claim in context["passport"]["claims"].values()
    )
    assert context["safety"]["gate_influence"] is False


def test_builder_cli_shape_is_json_serializable(tmp_path: Path) -> None:
    report = build_report(
        contract_path=ROOT / "config/city_passport_v2.json",
        dna_path=ROOT / "docs/control_cases/city_dna_audit_v1.json",
        profiles_path=ROOT / "config/peak_timing_profiles.json",
        generated_at=NOW,
    )
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    assert json.loads(path.read_text(encoding="utf-8"))["coverage"]["status"] == "PROVEN"


def test_provenance_is_stable_when_runtime_root_is_a_release_symlink() -> None:
    value = provenance(
        Path("/opt/weather-hunt/new-chat/config/peak_timing_profiles.json"),
        "stations.RPLL",
    )
    assert value["source"] == "config/peak_timing_profiles.json"
