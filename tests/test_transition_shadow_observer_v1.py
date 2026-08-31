from __future__ import annotations

from copy import deepcopy
import gzip
import inspect
import json
from pathlib import Path

import pytest

import core.transition_shadow_observer_v1 as observer_module
from core.transition_shadow_observer_v1 import observe_bundle
import work.run_transition_shadow_observer_v1 as runner_module
from tests.test_transition_dataset_adapters_v2 import busan_bundle
from tests.test_transition_shadow_probability_v1 import registry
from work.run_transition_shadow_observer_v1 import run


def complete_bundle() -> dict:
    value = busan_bundle()
    request = value["request"]
    request.update({
        "observed_at_utc": "2026-08-21T10:10:10Z",
        "captured_at_utc": "2026-08-21T10:10:20Z",
    })
    event = value["atomic_probability_passport"]["events"][0]
    event["captured_at_utc"] = "2026-08-21T10:10:30Z"
    event["model"] = {
        "forecast_mean_c": 34.0,
        "values_c": [33.5, 34.0],
        "forecast_run_provenance": {
            "a": {
                "cycle_utc": "2026-08-21T06:00:00Z",
                "generated_at_utc": "2026-08-21T08:00:00Z",
            },
        },
    }
    event["weather"] = {
        "running_daily_max_c": 33.0,
        "source_observed_at_utc": "2026-08-21T10:10:10Z",
        "source_snapshot_utc": "2026-08-21T10:10:20Z",
        "aviation_context": {
            "observation_utc": "2026-08-21T10:00:00Z",
            "cloud_cover_category": "CLR",
            "phenomena": [],
            "wind_speed_knots": 5.0,
        },
        "wu_intraday_settlement_station_observation": {
            "fetched_at_utc": "2026-08-21T10:10:20Z",
            "payload_quality_status": "PROVEN",
            "settlement_source_identity_status": "PROVEN",
            "normalized_observations": [
                {"observed_at_utc": "2026-08-21T09:00:00Z", "observed_at_local": "18:00", "temp_native": 31, "native_unit": "C"},
                {"observed_at_utc": "2026-08-21T09:30:00Z", "observed_at_local": "18:30", "temp_native": 32, "native_unit": "C"},
                {"observed_at_utc": "2026-08-21T10:00:00Z", "observed_at_local": "19:00", "temp_native": 33, "native_unit": "C"},
            ],
        },
    }
    value["peak_timing_snapshot"] = {
        "status": "PROVEN",
        "source_cutoff_utc": "2026-08-21T10:00:00Z",
        "as_of_utc": "2026-08-21T10:10:20Z",
        "minutes_to_peak": {"p50": 120.0},
        "phase": "PEAK_WINDOW",
    }
    return value


def profiles() -> dict:
    return {
        "schema_version": "transition_frozen_history_profiles_v1",
        "frozen_at_utc": "2026-08-21T10:09:42+00:00",
        "dataset_sources": {
            "labelled_sha256": registry()["dataset_sources"]["labelled_sha256"],
        },
        "daily_profiles": [{
            "station": "RKPK", "market_date": "2026-08-20",
            "known_at_utc": "2026-08-21T09:00:00+00:00",
            "transition_count": 2, "plateau_terminal_count": 1,
            "reheat_after_120m": True, "maximum_reached_gap_minutes": 180.0,
            "reversal_observed": False,
        }],
        "safety": {
            "paper_only": True, "shadow_only": True,
            "decision_influence": False, "economic_eligible": False,
        },
    }


def profiles_without_station_history() -> dict:
    value = profiles()
    value["daily_profiles"] = []
    return value


def test_unseen_station_gets_research_only_cold_start_but_strict_pair_rejects() -> None:
    source = complete_bundle()
    receipt = observe_bundle(
        registry(), profiles_without_station_history(), source,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )

    assert receipt["status"] == "REJECTED"
    assert receipt["reason_code"] == "SHADOW_PROBABILITY_FEATURES_INCOMPLETE"
    assert receipt["probability_output_count"] == 0
    assert receipt["cold_start_status"] == "RESEARCH_ESTIMATE_AVAILABLE"
    assert receipt["cold_start_probability_output_count"] == 2
    assert {row["model_role"] for row in receipt["cold_start_probability_outputs"]} == {
        "FULL_CONTROL_COLD_START_RESEARCH",
        "SIMPLIFIED_SHADOW_COLD_START_RESEARCH",
    }
    assert all(
        row["safety"]["paper_entry_allowed"] is False
        and row["safety"]["decision_influence"] is False
        and row["status"] == "SHADOW_COLD_START_RESEARCH_ONLY"
        and set(row["imputed_features"]) == {
            "plateau_rate", "reheat_rate", "reversal_rate",
        }
        for row in receipt["cold_start_probability_outputs"]
    )


def test_one_frozen_bundle_produces_exactly_two_non_economic_outputs() -> None:
    source = complete_bundle()
    before = deepcopy(source)
    receipt = observe_bundle(
        registry(), profiles(), source,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    assert receipt["status"] == "SCORED"
    assert receipt["reason_code"] == "TWO_COMPARABLE_SHADOW_OUTPUTS"
    assert receipt["probability_output_count"] == 2
    assert receipt["model_roles"] == ["FULL_CONTROL", "SIMPLIFIED_SHADOW"]
    assert receipt["same_immutable_snapshot"] is True
    assert receipt["reached_event_id"] == source["request"]["request_id"]
    assert receipt["capture_generation_id"] == source["atomic_probability_passport"]["capture_generation_id"]
    assert receipt["atomic_capture_id"]
    assert receipt["transition_evaluation_id"] == receipt["shadow_observation_id"]
    assert receipt["safety"]["fail_open_for_paper_entry"] is True
    assert receipt["safety"]["decision_influence"] is False
    assert source == before


def test_same_station_aviation_sequence_feeds_both_shadows_without_wu_alias() -> None:
    source = complete_bundle()
    weather = source["atomic_probability_passport"]["events"][0]["weather"]
    weather.pop("wu_intraday_settlement_station_observation")
    source["request"].update({
        "causal_temperature_sequence_status": "PROVEN",
        "causal_temperature_sequence": [
            {"observed_at_utc": "2026-08-21T09:00:00Z", "observed_at_local": "2026-08-21T18:00:00+09:00", "temp_native": 31.0, "native_unit": "C"},
            {"observed_at_utc": "2026-08-21T09:30:00Z", "observed_at_local": "2026-08-21T18:30:00+09:00", "temp_native": 32.0, "native_unit": "C"},
            {"observed_at_utc": "2026-08-21T10:00:00Z", "observed_at_local": "2026-08-21T19:00:00+09:00", "temp_native": 33.0, "native_unit": "C"},
        ],
    })

    receipt = observe_bundle(
        registry(), profiles(), source,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )

    assert receipt["status"] == "SCORED"
    assert receipt["model_roles"] == ["FULL_CONTROL", "SIMPLIFIED_SHADOW"]
    assert receipt["same_immutable_snapshot"] is True
    assert receipt["safety"]["decision_influence"] is False


def test_invalid_bundle_gets_visible_rejection_without_probability() -> None:
    source = complete_bundle()
    source["validation"] = {"status": "NO_EVIDENCE", "reasons": ["book"]}
    receipt = observe_bundle(registry(), profiles(), source)
    assert receipt["status"] == "REJECTED"
    assert receipt["reason_code"] == "ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN"
    assert receipt["probability_output_count"] == 0
    assert receipt["safety"]["paper_entry_allowed"] is False


def test_missing_frozen_history_is_explicit_and_never_defaulted() -> None:
    source = complete_bundle()
    no_station_history = profiles()
    no_station_history["daily_profiles"] = []

    receipt = observe_bundle(
        registry(), no_station_history, source,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )

    assert receipt["status"] == "REJECTED"
    assert receipt["reason_code"] == "SHADOW_PROBABILITY_FEATURES_INCOMPLETE"
    assert receipt["feature_diagnostics"]["missing_required_features"] == [
        "historical_plateau_context.rate",
        "historical_reheat_context.rate",
        "historical_reversal_context.rate",
    ]
    assert receipt["feature_diagnostics"]["station_in_frozen_history_profiles"] is False
    assert receipt["feature_diagnostics"]["defaults_inserted"] is False
    assert receipt["feature_diagnostics"]["late_history_used"] is False


def test_pre_boundary_bundle_is_visible_rejection_not_hidden_drop() -> None:
    source = complete_bundle()
    source["request"]["observed_at_utc"] = "2026-08-21T10:08:00Z"
    source["request"]["captured_at_utc"] = "2026-08-21T10:08:10Z"
    source["atomic_probability_passport"]["events"][0][
        "captured_at_utc"
    ] = "2026-08-21T10:08:20Z"
    receipt = observe_bundle(registry(), profiles(), source)
    assert receipt["status"] == "REJECTED"
    assert receipt["reason_code"] == "SHADOW_PROBABILITY_OUTSIDE_FORWARD_BOUNDARY"


def test_observer_module_has_no_economic_runtime_imports() -> None:
    source = inspect.getsource(observer_module)
    for forbidden in (
        "operator_paper_portfolio", "owner_replacement", "execution_engine",
        "notify_", "telegram", "place_order", "risk_layer",
    ):
        assert f"import {forbidden}" not in source
        assert f"from {forbidden}" not in source


def test_future_frozen_history_is_rejected() -> None:
    changed = profiles()
    changed["daily_profiles"][0]["known_at_utc"] = "2026-08-21T10:09:42Z"
    with pytest.raises(ValueError, match="PROFILE_CLOCK_INVALID"):
        observe_bundle(registry(), changed, complete_bundle())


def test_runner_is_append_only_and_idempotent(tmp_path: Path) -> None:
    source = complete_bundle()
    bundle_dir = tmp_path / "captures" / source["request"]["request_id"]
    bundle_dir.mkdir(parents=True)
    with gzip.open(bundle_dir / "evidence_bundle.json.gz", "wt") as output:
        json.dump(source, output)
    registry_path = tmp_path / "registry.json"
    profiles_path = tmp_path / "profiles.json"
    registry_path.write_text(json.dumps(registry()))
    profiles_path.write_text(json.dumps(profiles()))
    journal = tmp_path / "journal.jsonl"
    report = tmp_path / "latest.json"
    first = run(
        bundle_roots=[bundle_dir.parent], registry_path=registry_path,
        profiles_path=profiles_path, journal_path=journal,
        report_path=report, recorded_at_utc="2026-08-21T10:11:00Z",
    )
    second = run(
        bundle_roots=[bundle_dir.parent], registry_path=registry_path,
        profiles_path=profiles_path, journal_path=journal,
        report_path=report, recorded_at_utc="2026-08-21T10:12:00Z",
    )
    assert first["new_receipt_count"] == 1
    assert first["paired_scored_count"] == 1
    assert second["new_receipt_count"] == 0
    assert second["duplicate_receipt_count"] == 1
    assert second["preidentified_duplicate_receipt_count"] == 1
    assert second["paired_scored_count"] == 1
    assert second["new_paired_scored_count"] == 0
    assert len(journal.read_text().splitlines()) == 1
    assert second["safety"]["decision_influence"] is False


def test_known_atomic_request_is_not_decompressed_or_rescored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = complete_bundle()
    request_id = source["request"]["request_id"]
    bundle_dir = tmp_path / "captures" / request_id
    bundle_dir.mkdir(parents=True)
    bundle = bundle_dir / "evidence_bundle.json.gz"
    with gzip.open(bundle, "wt") as output:
        json.dump(source, output)
    registry_path = tmp_path / "registry.json"
    profiles_path = tmp_path / "profiles.json"
    registry_path.write_text(json.dumps(registry()))
    profiles_path.write_text(json.dumps(profiles()))
    journal = tmp_path / "journal.jsonl"
    report = tmp_path / "latest.json"
    run(
        bundle_roots=[bundle_dir.parent], registry_path=registry_path,
        profiles_path=profiles_path, journal_path=journal,
        report_path=report, recorded_at_utc="2026-08-21T10:11:00Z",
    )

    monkeypatch.setattr(
        runner_module, "read_bundle",
        lambda path: (_ for _ in ()).throw(AssertionError("duplicate read")),
    )
    monkeypatch.setattr(
        runner_module, "observe_bundle",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("duplicate score")
        ),
    )
    second = runner_module.run(
        bundle_roots=[bundle_dir.parent], registry_path=registry_path,
        profiles_path=profiles_path, journal_path=journal,
        report_path=report, recorded_at_utc="2026-08-21T10:12:00Z",
    )

    assert second["new_receipt_count"] == 0
    assert second["preidentified_duplicate_receipt_count"] == 1


def test_runner_skips_pre_boundary_files_before_reading_them(tmp_path: Path) -> None:
    old = tmp_path / "captures" / "old"
    old.mkdir(parents=True)
    path = old / "evidence_bundle.json.gz"
    path.write_bytes(b"not-json-and-must-not-be-read")
    import os
    os.utime(path, (1_700_000_000, 1_700_000_000))
    registry_path = tmp_path / "registry.json"
    profiles_path = tmp_path / "profiles.json"
    registry_path.write_text(json.dumps(registry()))
    profiles_path.write_text(json.dumps(profiles()))
    report = run(
        bundle_roots=[old.parent], registry_path=registry_path,
        profiles_path=profiles_path, journal_path=tmp_path / "journal.jsonl",
        report_path=tmp_path / "latest.json",
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    assert report["source_bundle_count"] == 0
    assert report["new_receipt_count"] == 0
