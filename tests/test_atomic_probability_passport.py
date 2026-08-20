import gzip
import json
from datetime import datetime, timezone
from types import SimpleNamespace

from core.atomic_probability_passport import build_atomic_probability_passport
from scripts.build_atomic_probability_passport import atomic_gzip_json
from work.build_weather_source_authority_audit_v1 import build_audit
from work.capture_temperature_ladder_books import compact_journal_row


NOW = datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc)


def test_atomic_archive_is_compact_and_round_trips(tmp_path) -> None:
    path = tmp_path / "generation.json.gz"
    value = {"capture_generation_id": "g1", "events": [{"icao": "HKO"}]}
    atomic_gzip_json(path, value)
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        assert json.load(stream) == value
    assert path.stat().st_size < len(str(value)) + 100


def calibration(*_args):
    return SimpleNamespace(
        mean_error_c=0.0, std_error_c=0.5, sample_size=20,
        method="station", anchor_models=("ifs", "aifs", "herbie"),
        anchor_sources=("test",), anchor_runs=("causal",),
    )


def row(label, bucket, side, low, high, *, generation="g1", station="HKO", observed=28.9):
    return {
        "token_id": f"{station}-{label}-{side}",
        "condition_id": f"{station}-{label}",
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-03T13:55:00+00:00",
        "icao": station,
        "city": station,
        "local_date": "2026-08-03",
        "event_slug": f"event-{station}",
        "market_unit": "C",
        "bucket_label": label,
        "bucket_c": bucket,
        "bucket_c_normalized": float(bucket),
        "bucket_interval_c": {"low": low, "high": high},
        "side": side,
        "best_bid": 0.2 if side == "YES" else 0.7,
        "best_ask": 0.3 if side == "YES" else 0.8,
        "bid_depth_usd": 10,
        "ask_depth_usd": 12,
        "spread": 0.1,
        "fetch_status": "ok",
        "model_features": {
            "ifs": {"tmax_c": 28.8},
            "aifs": {"tmax_c": 28.9},
            "herbie": {"adjusted_tmax_c": 29.0},
        },
        "weather_facts": {
            "observed_max_c": observed,
            "date_aligned": True,
            "fresh": True,
            "bucket_rule": "one_decimal_floor" if station == "HKO" else None,
            "market_station": station,
            "settlement_station": station,
            "market_source_contract_v10": {
                "source_status": "live_provisional_available",
                "date_aligned": True,
                "source_observed_at_utc": "2026-08-03T13:50:00+00:00",
                "source_snapshot_utc": "2026-08-03T13:55:00+00:00",
                "source_age_minutes": 5.0,
                "market_current_temp_c": observed,
                "market_running_daily_max_c": observed,
                "market_reference_max_c": observed,
                "market_final_daily_max_c": None,
                "hko_current_temp_c": observed,
                "hko_running_daily_max_c": observed,
                "hko_final_daily_max_c": None,
                "vhhh_current_temp_c": 30.5,
                "vhhh_running_daily_max_c": 31.0,
                "vhhh_date_aligned": True,
                "vhhh_observed_at_utc": "2026-08-03T13:45:00+00:00",
                "vhhh_running_max_contract_version": (
                    "vhhh_metar_only_running_max_v1"
                ),
                "vhhh_legacy_contamination_evidence": {"retained": True},
                "hko_vhhh_delta_c": -1.6,
                "hko_vhhh_running_max_delta_c": -2.1,
                "vhhh_decision_influence": False,
                "market_reference_source": "official_operational_source",
                "market_station": station,
                "settlement_station": station,
                "bucket_rule": "one_decimal_floor" if station == "HKO" else "nearest_integer",
                "aviation_context": {"decision_influence": False},
                "legacy_v9_weather_reference": {"observed_max_c": observed},
            },
        },
    }


def payload(*, generation="g1", row_generation="g1", captured="2026-08-03T13:55:00+00:00"):
    rows = []
    intervals = [("≤27", 27, None, 28.0), ("28", 28, 28.0, 29.0), ("29", 29, 29.0, 30.0), ("≥30", 30, 30.0, None)]
    for label, bucket, low, high in intervals:
        rows.append(row(label, bucket, "YES", low, high, generation=row_generation))
        rows.append(row(label, bucket, "NO", low, high, generation=row_generation))
    return {
        "schema_version": "temperature_ladder_books_latest_v2",
        "captured_at_utc": captured,
        "capture_generation_id": generation,
        "rows": rows,
    }


def test_hko_surface_and_four_roles_share_generation() -> None:
    result = build_atomic_probability_passport(payload(), calibration_loader=calibration, reference_utc=NOW)
    event = result["events"][0]
    assert result["snapshot_status"] == "complete"
    assert result["probability_formula_version"] == (
        "market_interval_exact_run_calibrated_normal_v3"
    )
    assert event["source_status"] == "complete"
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "28"
    assert event["ladder_roles"]["current_no"]["bucket_label"] == "28"
    assert event["ladder_roles"]["higher_step_1_yes"]["bucket_label"] == "29"
    assert event["ladder_roles"]["higher_step_2_yes"]["bucket_label"] == "≥30"
    assert event["strategy_roles"]["higher_step_1_no"]["bucket_label"] == "29"
    assert event["strategy_roles"]["higher_step_1_no"]["token_id"] == "HKO-29-NO"
    assert len(event["market_ladder"]) == 8
    assert abs(event["probability_surface"]["total_probability_mass"] - 1.0) < 1e-6
    assert event["decision_influence"] is False
    assert event["capture_generation_id"] == "g1"
    assert event["captured_at_utc"] == "2026-08-03T13:55:00+00:00"
    assert event["weather"]["source_observed_at_utc"] == (
        "2026-08-03T13:50:00+00:00"
    )
    assert event["weather"]["source_snapshot_utc"] == (
        "2026-08-03T13:55:00+00:00"
    )
    assert event["weather"]["hko_current_temp_c"] == 28.9
    assert event["weather"]["hko_running_daily_max_c"] == 28.9
    assert event["weather"]["hko_final_daily_max_c"] is None
    assert event["weather"]["vhhh_current_temp_c"] == 30.5
    assert event["weather"]["vhhh_running_daily_max_c"] == 31.0
    assert event["weather"]["vhhh_date_aligned"] is True
    assert event["weather"]["vhhh_observed_at_utc"] == (
        "2026-08-03T13:45:00+00:00"
    )
    assert event["weather"]["vhhh_running_max_contract_version"] == (
        "vhhh_metar_only_running_max_v1"
    )
    assert event["weather"]["vhhh_legacy_contamination_evidence"] == {
        "retained": True,
    }
    assert event["weather"]["hko_vhhh_delta_c"] == -1.6
    assert event["weather"]["hko_vhhh_running_max_delta_c"] == -2.1
    assert event["weather"]["vhhh_decision_influence"] is False
    assert event["weather"]["aviation_context"]["decision_influence"] is False
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "28"
    assert event["model"]["forecast_models"] == ["ifs", "aifs"]


def test_intraday_settlement_station_proof_survives_atomic_generation() -> None:
    source = payload()
    proof = {
        "schema_version": "wu_intraday_settlement_station_capture_v1",
        "status": "PROVEN",
        "station": "WMKK",
        "local_date": "2026-08-03",
        "native_unit": "C",
        "query_role": "settlement",
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "collector_code_identity_status": "PROVEN",
        "collector_sha256": "c" * 64,
        "expected_observation_id": "WMKK",
        "expected_observation_name": None,
        "observation_ids": ["WMKK"],
        "observation_names": ["Kuala Lumpur"],
        "observation_count": 12,
        "station_day_max_native": 29.0,
        "station_day_max_observed_at_utc": "2026-08-03T13:30:00+00:00",
        "station_day_max_first_seen_at_utc": "2026-08-03T13:45:00+00:00",
        "latest_observation_at_utc": "2026-08-03T13:45:00+00:00",
        "fetched_at_utc": "2026-08-03T13:54:00+00:00",
        "source_payload_sha256": "a" * 64,
        "station_day_max_source_payload_sha256": "a" * 64,
        "provisional_not_final": True,
        "all_observations_retained": True,
        "paper_only": True,
        "new_money_authorized": False,
        "captured_with_book": True,
        "capture_generation_id": "g1",
        "decision_influence": False,
    }
    for item in source["rows"]:
        item["icao"] = "WMKK"
        item["city"] = "Kuala Lumpur"
        item["event_slug"] = "kuala-lumpur-august-3"
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract.update({
            "market_station": "WMKK",
            "settlement_station": "WMKK",
            "bucket_rule": "nearest_integer",
            "wu_intraday_settlement_station_observation": dict(proof),
        })

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]
    atomic_proof = event["weather"][
        "wu_intraday_settlement_station_observation"
    ]

    assert event["capture_generation_id"] == "g1"
    assert atomic_proof == proof
    assert atomic_proof["capture_generation_id"] == "g1"
    assert atomic_proof["decision_influence"] is False
    assert event["intraday_source_row_consistency"]["status"] == "PROVEN"
    assert event["intraday_source_row_consistency"][
        "distinct_proof_fingerprint_count"
    ] == 1


def test_compact_journal_row_preserves_atomic_intraday_decision_semantics() -> None:
    full_source = payload()
    proof = {
        "schema_version": "wu_intraday_settlement_station_capture_v1",
        "status": "PROVEN",
        "station": "WMKK",
        "local_date": "2026-08-03",
        "native_unit": "C",
        "query_role": "settlement",
        "source_payload_sha256": "a" * 64,
        "capture_generation_id": "g1",
        "decision_influence": False,
    }
    for item in full_source["rows"]:
        item["icao"] = "WMKK"
        item["city"] = "Kuala Lumpur"
        item["event_slug"] = "kuala-lumpur-august-3"
        weather = item["weather_facts"]
        weather["wu_intraday_settlement_station_observation"] = dict(proof)
        contract = weather["market_source_contract_v10"]
        contract.update({
            "market_station": "WMKK",
            "settlement_station": "WMKK",
            "bucket_rule": "nearest_integer",
            "wu_intraday_settlement_station_observation": dict(proof),
            "source_provenance": {
                "wu_intraday_settlement_station_observation": dict(proof),
            },
        })

    compact_source = {
        **full_source,
        "rows": [compact_journal_row(row) for row in full_source["rows"]],
    }
    full_result = build_atomic_probability_passport(
        full_source, calibration_loader=calibration, reference_utc=NOW,
    )
    compact_result = build_atomic_probability_passport(
        compact_source, calibration_loader=calibration, reference_utc=NOW,
    )

    assert compact_result == full_result
    event = compact_result["events"][0]
    assert event["weather"][
        "wu_intraday_settlement_station_observation"
    ] == proof
    assert event["intraday_source_row_consistency"]["status"] == "PROVEN"
    assert event["intraday_source_row_consistency"][
        "distinct_proof_fingerprint_count"
    ] == 1


def test_atomic_rejects_intraday_proof_divergence_within_one_book_generation() -> None:
    source = payload()
    base_proof = {
        "schema_version": "wu_intraday_settlement_station_capture_v1",
        "status": "PROVEN",
        "station": "WMKK",
        "local_date": "2026-08-03",
        "native_unit": "C",
        "query_role": "settlement",
        "source_payload_sha256": "a" * 64,
        "capture_generation_id": "g1",
        "decision_influence": False,
    }
    for item in source["rows"]:
        item["icao"] = "WMKK"
        item["city"] = "Kuala Lumpur"
        item["event_slug"] = "kuala-lumpur-august-3"
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract.update({
            "market_station": "WMKK",
            "settlement_station": "WMKK",
            "bucket_rule": "nearest_integer",
            "wu_intraday_settlement_station_observation": dict(base_proof),
        })
    source["rows"][-1]["weather_facts"]["market_source_contract_v10"][
        "wu_intraday_settlement_station_observation"
    ] = {**base_proof, "station": "WSSS"}

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]

    assert result["snapshot_status"] == "source_missing"
    assert "intraday_source_proof_row_mismatch" in result["source_missing"]
    assert result["intraday_row_evidence_mismatches"] == 1
    assert event["source_status"] == "source_missing"
    assert "intraday_source_proof_row_mismatch" in event["source_missing"]
    assert event["intraday_source_row_consistency"]["status"] == "BROKEN"
    assert event["intraday_source_row_consistency"][
        "distinct_proof_fingerprint_count"
    ] == 2


def test_tracked_shadow_token_is_exit_evidence_not_degree_input() -> None:
    source = payload()
    tracked = row("40", 40, "YES", 40.0, 41.0)
    tracked.update({
        "token_id": "frozen-old-token",
        "tracked_shadow_position": True,
        "tracked_position_key": "HKO|2026-08-03",
        "tracked_position_source": "v12_replacement_economics_observer_state",
        "market_roster_target": False,
        "decision_influence": False,
    })
    source["rows"].append(tracked)

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "28"
    assert event["ladder_roles"]["higher_step_2_yes"]["bucket_label"] == "≥30"
    assert len(event["probability_surface"]["rows"]) == 4
    assert len(event["market_ladder"]) == 9
    assert event["retained_position_quotes"] == [{
        **event["market_ladder"][-1],
        "active_paper_position": False,
        "tracked_shadow_position": True,
        "position_key": "HKO|2026-08-03",
        "position_source": "v12_replacement_economics_observer_state",
        "market_roster_target": False,
        "decision_influence": False,
    }]


def test_active_paper_token_outside_roster_is_exit_evidence_not_degree_input() -> None:
    source = payload()
    active = row("40", 40, "YES", 40.0, 41.0)
    active.update({
        "token_id": "legacy-active-token",
        "active_paper_position": True,
        "active_position_key": "HKO|2026-08-03",
        "active_position_source": "airport_degree_transition_shadow_v1_state",
        "market_roster_target": False,
        "decision_influence": False,
    })
    source["rows"].append(active)

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]

    assert [
        item["bucket_label"] for item in event["probability_surface"]["rows"]
    ] == ["≤27", "28", "29", "≥30"]
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "28"
    assert event["ladder_roles"]["higher_step_2_yes"]["bucket_label"] == "≥30"
    assert len(event["market_ladder"]) == 9
    assert event["retained_position_quotes"][0]["token_id"] == "legacy-active-token"
    assert event["retained_position_quotes"][0]["market_roster_target"] is False
    assert event["retained_position_quotes"][0]["decision_influence"] is False


def test_malformed_evidence_only_position_cannot_claim_decision_influence() -> None:
    source = payload()
    malformed = row("40", 40, "YES", 40.0, 41.0)
    malformed.update({
        "token_id": "malformed-active-token",
        "active_paper_position": True,
        "market_roster_target": False,
        "decision_influence": True,
    })
    source["rows"].append(malformed)

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]

    assert len(event["probability_surface"]["rows"]) == 4
    assert event["retained_position_quotes"][0]["token_id"] == "malformed-active-token"
    assert event["retained_position_quotes"][0]["decision_influence"] is False


def test_herbie_requires_explicit_decision_influence_permission() -> None:
    source = payload()
    for item in source["rows"]:
        item["model_features"]["herbie"]["decision_influence"] = True

    result = build_atomic_probability_passport(
        source,
        calibration_loader=calibration,
        reference_utc=NOW,
    )

    assert result["events"][0]["model"]["forecast_models"] == [
        "ifs",
        "aifs",
        "herbie",
    ]


def test_incompatible_gfs_error_memory_cannot_shift_ifs_aifs_herbie_surface() -> None:
    incompatible = SimpleNamespace(
        mean_error_c=4.185,
        std_error_c=1.05,
        sample_size=62,
        method="month",
        anchor_models=("gfs_seamless",),
        anchor_sources=("open_meteo_previous_runs",),
        anchor_runs=("previous_day1",),
        source_path="config/station_error_calibration/RKSI_forecast_error_memory.csv",
        source_sha256="a" * 64,
    )
    source = payload()
    for item in source["rows"]:
        item["icao"] = "RKSI"
        item["city"] = "Seoul"
        item["event_slug"] = "seoul-august-3"
        item["weather_facts"]["market_source_contract_v10"]["market_station"] = "RKSI"
        item["weather_facts"]["market_source_contract_v10"]["settlement_station"] = "RKSI"

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: incompatible,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["calibration_sample_size"] == 0
    assert event["model"]["calibration_method"] == "fallback"
    assert event["model"]["calibration_candidate_sample_size"] == 62
    assert event["model"]["calibration_compatibility"]["status"] == "BROKEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "calibration_anchor_model_incompatible_with_forecast_ensemble"
    )
    assert event["model"]["mean_true_tmax_c"] < 30.0
    assert event["probability_surface"]["status"] == "available"
    assert event["all_observations_retained"] is True


def test_partial_model_overlap_cannot_authorize_a_different_ensemble() -> None:
    different_ensemble = SimpleNamespace(
        mean_error_c=3.0,
        std_error_c=0.5,
        sample_size=25,
        method="all_time",
        anchor_models=("ifs", "aifs"),
        anchor_sources=("test",),
        anchor_runs=("causal",),
    )
    source = payload()
    for item in source["rows"]:
        item["model_features"]["aifs"]["tmax_c"] = None

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: different_ensemble,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["forecast_models"] == ["ifs"]
    assert event["model"]["calibration_sample_size"] == 0
    assert event["model"]["calibration_compatibility"]["status"] == "BROKEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "calibration_anchor_model_incompatible_with_forecast_ensemble"
    )


def test_pre_midnight_station_calibration_cannot_shift_same_day_model_run() -> None:
    station_calibration = SimpleNamespace(
        mean_error_c=3.946,
        std_error_c=1.0,
        sample_size=25,
        method="all_time",
        anchor_models=("ifs", "aifs"),
        anchor_sources=("ecmwf_shadow_histories_day_ahead_ensemble",),
        anchor_runs=("latest_available_before_station_midnight",),
        source_path="config/station_model_calibration_v2/RCSS_forecast_error_memory.csv",
        source_sha256="b" * 64,
    )
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["station_timezone"] = "Asia/Taipei"
        item["model_features"]["ifs"].update({
            "cycle_utc": "2026-08-03T06:00:00+00:00",
            "generated_at_utc": "2026-08-03T12:00:00+00:00",
        })
        item["model_features"]["aifs"].update({
            "cycle_utc": "2026-08-03T06:00:00+00:00",
            "generated_at_utc": "2026-08-03T12:30:00+00:00",
        })

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: station_calibration,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["calibration_candidate_sample_size"] == 25
    assert event["model"]["calibration_sample_size"] == 0
    assert event["model"]["calibration_method"] == "fallback"
    assert event["model"]["calibration_compatibility"]["status"] == "BROKEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "calibration_anchor_run_incompatible_with_forecast_horizon"
    )
    assert event["model"]["calibration_compatibility"][
        "models_after_station_day_start"
    ] == ["aifs", "ifs"]
    assert event["model"]["mean_true_tmax_c"] < 30.0


def test_pre_midnight_station_calibration_applies_to_matching_forecast_run() -> None:
    station_calibration = SimpleNamespace(
        mean_error_c=1.0,
        std_error_c=1.0,
        sample_size=25,
        method="all_time",
        anchor_models=("ifs", "aifs"),
        anchor_sources=("ecmwf_shadow_histories_day_ahead_ensemble",),
        anchor_runs=("latest_available_before_station_midnight",),
        source_path="config/station_model_calibration_v2/RCSS_forecast_error_memory.csv",
        source_sha256="b" * 64,
    )
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["station_timezone"] = "Asia/Taipei"
        item["model_features"]["ifs"].update({
            "cycle_utc": "2026-08-02T06:00:00+00:00",
            "generated_at_utc": "2026-08-02T12:00:00+00:00",
        })
        item["model_features"]["aifs"].update({
            "cycle_utc": "2026-08-02T06:00:00+00:00",
            "generated_at_utc": "2026-08-02T12:30:00+00:00",
        })

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: station_calibration,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["calibration_sample_size"] == 25
    assert event["model"]["calibration_compatibility"]["status"] == "PROVEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "calibration_model_and_anchor_run_match_forecast_ensemble"
    )
    assert event["model"]["mean_true_tmax_c"] > 29.0


def test_exact_run_matched_calibration_applies_to_intraday_forecast() -> None:
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["station_timezone"] = "Asia/Hong_Kong"
        item["model_features"]["ifs"].update({
            "cycle_utc": "2026-08-02T18:00:00+00:00",
            "generated_at_utc": "2026-08-03T01:00:00+00:00",
            "coverage_status": "full_day",
            "first_local_hour": 2,
            "last_local_hour": 23,
            "lead_count": 8,
        })
        item["model_features"]["aifs"].update({
            "cycle_utc": "2026-08-03T00:00:00+00:00",
            "generated_at_utc": "2026-08-03T08:00:00+00:00",
            "coverage_status": "partial_day",
            "first_local_hour": 8,
            "last_local_hour": 20,
            "lead_count": 3,
        })
    matched = SimpleNamespace(
        mean_error_c=2.0,
        std_error_c=1.0,
        sample_size=24,
        method="run_matched_all_time",
        anchor_models=("aifs", "ifs"),
        anchor_sources=("ecmwf_shadow_run_matched_ensemble",),
        anchor_runs=("exact_station_day_run_signature_v1",),
        run_signature=(
            "aifs:+8:partial_day:8-20|ifs:+2:full_day:2-23"
        ),
        source_path="config/station_model_calibration_run_matched_v1/HKO.csv",
        source_sha256="c" * 64,
    )

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: None,
        run_matched_calibration_loader=lambda *_args: matched,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["calibration_sample_size"] == 24
    assert event["model"]["calibration_method"] == "run_matched_all_time"
    assert event["model"]["calibration_compatibility"]["status"] == "PROVEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "calibration_exact_run_signature_matches_forecast"
    )
    assert event["model"]["mean_true_tmax_c"] > 30.0


def test_run_matched_calibration_mismatch_fails_closed() -> None:
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["station_timezone"] = "Asia/Hong_Kong"
        item["model_features"]["ifs"].update({
            "cycle_utc": "2026-08-02T18:00:00+00:00",
            "generated_at_utc": "2026-08-03T01:00:00+00:00",
            "coverage_status": "full_day",
            "first_local_hour": 2,
            "last_local_hour": 23,
        })
        item["model_features"]["aifs"].update({
            "cycle_utc": "2026-08-03T00:00:00+00:00",
            "generated_at_utc": "2026-08-03T08:00:00+00:00",
            "coverage_status": "partial_day",
            "first_local_hour": 8,
            "last_local_hour": 20,
        })
    mismatched = SimpleNamespace(
        mean_error_c=50.0,
        std_error_c=0.25,
        sample_size=24,
        method="run_matched_all_time",
        anchor_models=("aifs", "ifs"),
        anchor_sources=("test",),
        anchor_runs=("exact_station_day_run_signature_v1",),
        run_signature="different-signature",
    )

    result = build_atomic_probability_passport(
        source,
        calibration_loader=lambda *_args: None,
        run_matched_calibration_loader=lambda *_args: mismatched,
        reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["model"]["calibration_sample_size"] == 0
    assert event["model"]["calibration_method"] == "fallback"
    assert event["model"]["calibration_compatibility"]["status"] == "BROKEN"
    assert event["model"]["calibration_compatibility"]["reason"] == (
        "run_matched_calibration_signature_mismatch"
    )


def test_generation_mismatch_is_preserved_not_silently_green() -> None:
    result = build_atomic_probability_passport(
        payload(row_generation="wrong"), calibration_loader=calibration, reference_utc=NOW
    )
    assert result["snapshot_status"] == "source_missing"
    assert result["row_generation_mismatches"] == 8
    assert "row_generation_mismatch" in result["source_missing"]
    assert len(result["events"]) == 1


def test_stale_future_and_missing_quotes_remain_observations() -> None:
    stale = payload(captured="2026-08-03T12:00:00+00:00")
    for item in stale["rows"]:
        item["weather_facts"]["market_source_contract_v10"]["source_age_minutes"] = 120.0
    stale["rows"] = [r for r in stale["rows"] if not (r["bucket_label"] == "29" and r["side"] == "YES")]
    result = build_atomic_probability_passport(stale, calibration_loader=calibration, reference_utc=NOW)
    assert "snapshot_freshness" in result["source_missing"]
    event = result["events"][0]
    assert event["source_status"] == "source_missing"
    assert "weather_freshness" in event["source_missing"]
    assert event["all_observations_retained"] is True


def test_fresh_fetch_cannot_hide_stale_weather_observation() -> None:
    source = payload()
    for item in source["rows"]:
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["source_age_minutes"] = 0.833
        contract["observation_age_minutes"] = 38.0
        contract["fetch_age_minutes"] = 0.833

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["source_status"] == "source_missing"
    assert "weather_freshness" in event["source_missing"]
    assert event["weather"]["source_age_minutes"] == 38.0
    assert event["weather"]["observation_age_minutes"] == 38.0
    assert event["weather"]["fetch_age_minutes"] == 0.833
    assert event["all_observations_retained"] is True


def test_hourly_metar_age_is_honest_but_not_treated_like_fast_wu() -> None:
    source = payload()
    for item in source["rows"]:
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["market_reference_source"] = "accumulated_metar"
        contract["source_age_minutes"] = 0.833
        contract["observation_age_minutes"] = 38.0
        contract["fetch_age_minutes"] = 0.833

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["source_status"] == "complete"
    assert "weather_freshness" not in event["source_missing"]
    assert event["weather"]["observation_age_minutes"] == 38.0
    assert event["weather"]["fetch_age_minutes"] == 0.833
    assert event["weather"]["max_observation_age_minutes"] == 90.0


def test_missing_model_values_does_not_drop_event() -> None:
    source = payload()
    for item in source["rows"]:
        item["model_features"] = {}
    result = build_atomic_probability_passport(source, calibration_loader=calibration, reference_utc=NOW)
    assert len(result["events"]) == 1
    assert result["events"][0]["probability_surface"]["status"] == "source_missing"
    assert "model_values" in result["events"][0]["source_missing"]


def test_future_market_is_pending_not_reported_as_broken_source() -> None:
    source = payload()
    for item in source["rows"]:
        item["local_date"] = "2026-08-04"
        item["weather_facts"]["capture_local_time"] = (
            "2026-08-03T16:00:00+02:00"
        )
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["source_status"] = "date_mismatch"
        contract["date_aligned"] = False
        contract["market_reference_max_c"] = None
        contract["market_running_daily_max_c"] = None
        contract["hko_current_temp_c"] = None
        contract["hko_running_daily_max_c"] = None
        contract["hko_final_daily_max_c"] = None
        contract["vhhh_date_aligned"] = False
        contract["hko_vhhh_delta_c"] = None
        contract["hko_vhhh_running_max_delta_c"] = None

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["source_status"] == "future_event_pending"
    assert event["source_missing"] == []
    assert "settlement_source" in event["source_pending"]
    assert "current_bucket" in event["source_pending"]
    assert event["capture_local_date"] == "2026-08-03"
    assert event["weather"]["hko_current_temp_c"] is None
    assert event["weather"]["hko_running_daily_max_c"] is None
    assert event["weather"]["vhhh_current_temp_c"] == 30.5
    assert event["weather"]["vhhh_running_daily_max_c"] == 31.0
    assert event["weather"]["vhhh_date_aligned"] is False
    assert event["weather"]["hko_vhhh_delta_c"] is None
    assert event["weather"]["hko_vhhh_running_max_delta_c"] is None
    assert event["weather"]["vhhh_decision_influence"] is False
    assert event["all_observations_retained"] is True


def test_past_hko_market_uses_archive_while_official_final_is_pending() -> None:
    source = payload(captured="2026-08-05T18:55:00+00:00")
    for item in source["rows"]:
        item["local_date"] = "2026-08-05"
        item["captured_at_utc"] = "2026-08-05T18:55:00+00:00"
        item["weather_facts"]["capture_local_time"] = (
            "2026-08-06T02:55:00+08:00"
        )
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["market_date"] = "2026-08-05"
        contract["source_status"] = "verified_live_provisional"
        contract["date_aligned"] = True
        contract["source_age_minutes"] = 185.0
        contract["observation_age_minutes"] = 185.0
        contract["market_final_daily_max_c"] = None

    result = build_atomic_probability_passport(
        source,
        calibration_loader=calibration,
        reference_utc=datetime(
            2026, 8, 5, 19, 0, tzinfo=timezone.utc
        ),
    )
    event = result["events"][0]

    assert event["source_status"] == "past_event_pending_closeout"
    assert event["source_missing"] == []
    assert event["source_pending"] == [
        "weather_freshness",
        "official_final",
    ]
    assert event["past_event_pending_closeout"] is True
    assert event["weather"]["running_daily_max_c"] == 28.9
    assert event["all_observations_retained"] is True


def test_past_partial_market_is_not_advertised_as_complete_probability_surface() -> None:
    source = payload(captured="2026-08-05T18:55:00+00:00")
    source["rows"] = [
        item for item in source["rows"] if item["bucket_label"] == "28"
    ]
    for item in source["rows"]:
        item["local_date"] = "2026-08-05"
        item["captured_at_utc"] = "2026-08-05T18:55:00+00:00"
        item["weather_facts"]["capture_local_time"] = (
            "2026-08-06T02:55:00+08:00"
        )
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["market_date"] = "2026-08-05"
        contract["source_status"] = "verified_live_provisional"
        contract["date_aligned"] = True
        contract["market_final_daily_max_c"] = None

    result = build_atomic_probability_passport(
        source,
        calibration_loader=calibration,
        reference_utc=datetime(2026, 8, 5, 19, 0, tzinfo=timezone.utc),
    )
    event = result["events"][0]

    assert event["source_status"] == "past_event_pending_closeout"
    assert event["probability_surface"]["status"] == "partial_market_topology"
    assert event["probability_surface"]["total_probability_mass"] < 1.0
    assert event["all_observations_retained"] is True


def test_active_exit_only_book_is_not_a_complete_probability_surface() -> None:
    source = payload()
    source["rows"] = [
        item for item in source["rows"] if item["bucket_label"] == "28"
    ][:1]
    source["rows"][0]["active_paper_position"] = True
    source["rows"][0]["active_position_key"] = "HKO|2026-08-01"

    result = build_atomic_probability_passport(
        source,
        calibration_loader=calibration,
        reference_utc=datetime(2026, 8, 1, 5, 1, tzinfo=timezone.utc),
    )
    event = result["events"][0]

    assert event["active_position_exit_observation"] is True
    assert event["probability_surface"]["status"] == "partial_market_topology"
    assert event["probability_surface"]["total_probability_mass"] < 1.0
    assert event["all_observations_retained"] is True
    assert event["decision_influence"] is False


def test_old_official_final_is_complete_without_live_weather_freshness() -> None:
    source = payload(captured="2026-08-05T18:55:00+00:00")
    for item in source["rows"]:
        item["local_date"] = "2026-08-05"
        item["captured_at_utc"] = "2026-08-05T18:55:00+00:00"
        item["weather_facts"]["capture_local_time"] = (
            "2026-08-06T02:55:00+08:00"
        )
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["market_date"] = "2026-08-05"
        contract["source_status"] = "final_published"
        contract["date_aligned"] = True
        contract["source_age_minutes"] = 185.0
        contract["observation_age_minutes"] = 185.0
        contract["market_final_daily_max_c"] = 28.9

    result = build_atomic_probability_passport(
        source,
        calibration_loader=calibration,
        reference_utc=datetime(
            2026, 8, 5, 19, 0, tzinfo=timezone.utc
        ),
    )
    event = result["events"][0]

    assert event["source_status"] == "complete"
    assert event["source_missing"] == []
    assert event["source_pending"] == []
    assert event["past_event_pending_closeout"] is False


def test_top_bucket_missing_hotter_steps_is_structural_not_source_failure() -> None:
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["observed_max_c"] = 30.5
        item["weather_facts"]["market_source_contract_v10"]["market_reference_max_c"] = 30.5
        item["weather_facts"]["market_source_contract_v10"]["market_running_daily_max_c"] = 30.5
    result = build_atomic_probability_passport(source, calibration_loader=calibration, reference_utc=NOW)
    event = result["events"][0]
    assert event["source_status"] == "complete"
    assert event["ladder_roles"]["higher_step_1_yes"]["status"] == "market_bucket_not_listed"
    assert event["ladder_roles"]["higher_step_2_yes"]["status"] == "market_bucket_not_listed"
    assert event["market_unavailable_roles"] == ["higher_step_1_yes", "higher_step_2_yes"]


def test_missing_adjacent_degrees_never_relabels_hotter_rows_as_plus_one() -> None:
    rows = []
    intervals = [
        ("36", 36, 35.5, 36.5),
        ("39", 39, 38.5, 39.5),
        ("41", 41, 40.5, 41.5),
    ]
    for label, bucket, low, high in intervals:
        rows.append(
            row(
                label, bucket, "YES", low, high,
                station="RKPK", observed=36.0,
            )
        )
    rows.append(
        row(
            "36", 36, "NO", 35.5, 36.5,
            station="RKPK", observed=36.0,
        )
    )
    source = {
        "schema_version": "temperature_ladder_books_latest_v2",
        "captured_at_utc": "2026-08-03T13:55:00+00:00",
        "capture_generation_id": "g1",
        "rows": rows,
    }

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "36"
    assert event["ladder_roles"]["current_no"]["bucket_label"] == "36"
    assert event["ladder_roles"]["higher_step_1_yes"] == {
        "status": "market_bucket_not_listed",
        "present": False,
    }
    assert event["ladder_roles"]["higher_step_2_yes"] == {
        "status": "market_bucket_not_listed",
        "present": False,
    }
    assert event["source_status"] == "source_missing"
    assert "higher_step_1_yes" in event["source_missing"]
    assert event["market_unavailable_roles"] == [
        "higher_step_1_yes",
        "higher_step_2_yes",
    ]
    assert [item["bucket_label"] for item in event["probability_surface"]["rows"]] == [
        "36", "39", "41",
    ]


def test_fahrenheit_rounding_keeps_physically_adjacent_ranges_connected() -> None:
    rows = []
    intervals = [
        ("≤79", 79, None, 26.388878),
        ("80", 80, 26.388889, 26.944444),
        ("81", 81, 26.944444, 27.5),
    ]
    for label, bucket, low, high in intervals:
        for side in ("YES", "NO"):
            item = row(
                label, bucket, side, low, high,
                station="KATL", observed=26.0,
            )
            item["market_unit"] = "F"
            rows.append(item)
    source = {
        "schema_version": "temperature_ladder_books_latest_v2",
        "captured_at_utc": "2026-08-03T13:55:00+00:00",
        "capture_generation_id": "g1",
        "rows": rows,
    }

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["source_status"] == "complete"
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "≤79"
    assert event["ladder_roles"]["higher_step_1_yes"]["bucket_label"] == "80"
    assert event["ladder_roles"]["higher_step_2_yes"]["bucket_label"] == "81"


def test_settlement_source_max_selects_amsterdam_31_not_legacy_32() -> None:
    rows = []
    intervals = [
        ("≤29", 29, None, 29.5),
        ("30", 30, 29.5, 30.5),
        ("31", 31, 30.5, 31.5),
        ("32", 32, 31.5, 32.5),
        ("≥33", 33, 32.5, None),
    ]
    for label, bucket, low, high in intervals:
        for side in ("YES", "NO"):
            item = row(
                label, bucket, side, low, high,
                station="EHAM", observed=32.0,
            )
            contract = item["weather_facts"]["market_source_contract_v10"]
            contract["market_reference_max_c"] = 31.0
            contract["market_running_daily_max_c"] = 31.0
            contract["market_reference_source"] = "wu_fast_station_day_high_water"
            item["weather_facts"]["observed_max_c"] = 32.0
            rows.append(item)
    source = {
        "schema_version": "temperature_ladder_books_latest_v2",
        "captured_at_utc": "2026-08-03T13:55:00+00:00",
        "capture_generation_id": "g1",
        "rows": rows,
    }

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW
    )
    event = result["events"][0]

    assert event["weather"]["running_daily_max_c"] == 31.0
    assert event["weather"]["legacy_weather_reference"]["observed_max_c"] == 32.0
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "31"
    assert event["ladder_roles"]["current_no"]["bucket_label"] == "31"
    assert event["ladder_roles"]["higher_step_1_yes"]["bucket_label"] == "32"
    probabilities = {
        item["bucket_label"]: item["probability"]
        for item in event["probability_surface"]["rows"]
    }
    assert probabilities["≤29"] == 0.0
    assert probabilities["30"] == 0.0
    assert abs(sum(probabilities.values()) - 1.0) < 1e-6
    assert event["probability_surface"]["conditioning_floor_c"] == 31.0


def test_identity_proven_settlement_high_water_not_operational_max_conditions_surface() -> None:
    source = payload(captured="2026-08-20T08:56:13+00:00")
    for item in source["rows"]:
        item["icao"] = "ZGSZ"
        item["city"] = "Shenzhen"
        item["local_date"] = "2026-08-20"
        item["event_slug"] = "highest-temperature-in-shenzhen-on-august-20-2026"
        item["market_unit"] = "C"
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract.update({
            "date_aligned": True,
            "market_station": "ZGSZ",
            "settlement_station": "ZGSZ",
            "market_reference_max_c": 31.0,
            "market_running_daily_max_c": 31.0,
            "operational_running_daily_max_c": 31.0,
            "official_history_running_daily_max_c": 31.0,
            "wu_intraday_settlement_station_observation": {
                "status": "NO_EVIDENCE",
                "station": "ZGSZ",
                "local_date": "2026-08-20",
                "native_unit": "C",
                "settlement_source_identity_status": "PROVEN",
                "settlement_query_matches_registry": True,
                "observation_ids": ["45035"],
                "positive_yes_proof_candidate": False,
                "rejection_reasons": ["intraday_latest_observation_outside_cadence"],
                "station_day_high_water_evidence": {
                    "station": "ZGSZ",
                    "local_date": "2026-08-20",
                    "native_unit": "C",
                    "settlement_source_identity_status": "PROVEN",
                    "settlement_query_matches_registry": True,
                    "observation_ids": ["45035"],
                    "positive_yes_proof_candidate": False,
                    "station_day_max_native": 30.0,
                },
            },
        })

    result = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )
    event = result["events"][0]

    assert event["weather"]["operational_reference_max_c"] == 31.0
    assert event["weather"]["running_daily_max_c"] == 30.0
    assert event["weather"]["probability_conditioning_floor_c"] == 30.0
    assert event["probability_surface"]["conditioning_floor_c"] == 30.0
    assert event["probability_surface"]["conditioning_floor_source"] == (
        "wu_intraday_retained_settlement_high_water"
    )
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "≥30"
    assert event["decision_influence"] is False

    authority = build_audit(
        book_rows=source["rows"],
        atomic=result,
        registry={
            "ZGSZ": {
                "units": "m",
                "settlement_expected_observation_id": "45035",
                "physical_settlement_role_divergence": "true",
            }
        },
        generated_at_utc="2026-08-20T08:56:14+00:00",
    )["rows"][0]
    assert authority["verdict"] in {"BROKEN", "NO_EVIDENCE"}
    assert authority["new_positive_paper_entry_allowed"] is False


def test_unproven_settlement_identity_cannot_replace_operational_conditioning_floor() -> None:
    source = payload()
    for item in source["rows"]:
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["market_reference_max_c"] = 29.0
        contract["wu_intraday_settlement_station_observation"] = {
            "status": "NO_EVIDENCE",
            "station": "HKO",
            "local_date": "2026-08-03",
            "native_unit": "C",
            "settlement_source_identity_status": "NO_EVIDENCE",
            "settlement_query_matches_registry": True,
            "station_day_high_water_evidence": {
                "station": "HKO",
                "local_date": "2026-08-03",
                "native_unit": "C",
                "settlement_source_identity_status": "NO_EVIDENCE",
                "settlement_query_matches_registry": True,
                "station_day_max_native": 28.0,
            },
        }

    event = build_atomic_probability_passport(
        source, calibration_loader=calibration, reference_utc=NOW,
    )["events"][0]

    assert event["probability_surface"]["conditioning_floor_c"] == 29.0
    assert event["probability_surface"]["conditioning_floor_source"] == (
        "market_reference_max_c"
    )
