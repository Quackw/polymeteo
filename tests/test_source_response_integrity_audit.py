from __future__ import annotations

import json
from datetime import datetime, timezone

from scripts.source_response_integrity_audit import (
    actual_bucket_pending_intraday,
    build_payload,
    classify_forecast_above_daymax,
    classify_grade_pressure,
    classify_row,
    classify_source_conflict,
    clean_observed_support_divergence_advisory,
    effective_metar_age_from_state,
    grade_d_obs_support_advisory,
    late_context_clean_metar_wu_taf_nowcast_advisory,
    late_context_local_hotspot_advisory,
    late_context_pws_metar_support_advisory,
    late_context_metar_wu_support_advisory,
    metar_wu_support_divergence_advisory,
    late_context_wu_primary_support_advisory,
    observation_and_market_fresh,
    soft_wu_metar_divergence_advisory,
    stale_metar_wu_support_divergence_advisory,
    supported_pws_nowcast_conflict_advisory,
    support_only_nowcast_conflict,
    wu_primary_taf_support_advisory,
    wu_primary_taf_missing_support_advisory,
)
from scripts.source_brain_policy import (
    brain_gate_recommendation,
    effective_brain_grade,
    normalized_conflict_class,
)


def test_build_payload_filters_inactive_polymarket_cities(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(
        audit,
        "read_station_assignments",
        lambda: {"STATIONS": {"KBKF": {"polymarket_city": "denver"}, "KDEN": {"polymarket_city": None}}},
    )
    canonical.write_text(
        '{"KBKF":{"date":"2026-05-30","day_max":20},"KDEN":{"date":"2026-05-30","day_max":21}}',
        encoding="utf-8",
    )
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text('{"generated_at":"2026-05-30T12:00:00+00:00","cycle":{"cycle_status":"running","updated_cities":["KBKF"]}}', encoding="utf-8")
    thermal.write_text("icao,city,source_grade,scanned_strikes,actual_bucket,actual_bucket_scanned\nKBKF,Denver,B,20|21,20,true\nKDEN,Old Denver,D,,,\n", encoding="utf-8")
    topology.write_text("icao,local_date,topology_status,open_child_market_count,city\nKBKF,2026-05-30,child_market_open,4,Denver\nKDEN,2026-05-30,missing,0,Old Denver\n", encoding="utf-8")
    preview.write_text(
        "icao,preview_verdict,blocking_gates,blocking_reason\n"
        "KBKF,block_preview,base_config_error,preview gate blocked: city base/config/data contract is not ready\n"
        "KDEN,block_preview,policy_missing,preview gate blocked: nightly policy rows are missing for this city\n",
        encoding="utf-8",
    )
    maturity.write_text("icao,city\n", encoding="utf-8")

    payload = build_payload(now=datetime(2026, 5, 30, 12, 1, tzinfo=timezone.utc))

    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
    assert payload["summary"]["active_polymarket_cities"] == 1
    assert payload["rows"][0]["preview_blocking_gates"] == "base_config_error"
    assert "base/config/data contract" in payload["rows"][0]["preview_blocking_reason"]


def test_build_payload_corrects_stale_policy_missing_with_maturity_base_config(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"KBKF": {"polymarket_city": "denver"}}})
    canonical.write_text('{"KBKF":{"date":"2026-06-09","day_max":25}}', encoding="utf-8")
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text('{"generated_at":"2026-06-09T05:00:00+00:00","cycle":{"cycle_status":"running","updated_cities":["KBKF"]}}', encoding="utf-8")
    thermal.write_text(
        "icao,city,source_grade,scanned_strikes,actual_bucket,actual_bucket_scanned\n"
        "KBKF,Denver,B,24|25|26,25,true\n",
        encoding="utf-8",
    )
    topology.write_text("icao,local_date,topology_status,open_child_market_count,city\nKBKF,2026-06-09,child_market_open,3,Denver\n", encoding="utf-8")
    preview.write_text(
        "icao,preview_verdict,blocking_gates,blocking_reason\n"
        "KBKF,block_preview,policy_missing,preview gate blocked: nightly policy rows are missing for this city\n",
        encoding="utf-8",
    )
    maturity.write_text(
        "icao,city,maturity_stage,trade_readiness,base_status,blocking_reason\n"
        "KBKF,Denver,blocked_or_unknown,blocked,BASE_CONFIG_ERROR,missing_hourly_archive|missing_daily_archive\n",
        encoding="utf-8",
    )

    payload = build_payload(now=datetime(2026, 6, 9, 5, 1, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["preview_blocking_gates"] == "base_config_error"
    assert "base/config/data contract" in row["preview_blocking_reason"]
    assert "missing_hourly_archive" in row["preview_blocking_reason"]
    assert "policy rows are missing" not in row["preview_blocking_reason"]


def test_build_payload_corrects_stale_base_config_with_current_maturity(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"CYYZ": {"polymarket_city": "toronto"}}})
    canonical.write_text('{"CYYZ":{"date":"2026-06-09","day_max":25}}', encoding="utf-8")
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text('{"generated_at":"2026-06-09T05:00:00+00:00","cycle":{"cycle_status":"running","updated_cities":["CYYZ"]}}', encoding="utf-8")
    thermal.write_text(
        "icao,city,source_grade,scanned_strikes,actual_bucket,actual_bucket_scanned\n"
        "CYYZ,Toronto,B,24|25|26,25,true\n",
        encoding="utf-8",
    )
    topology.write_text("icao,local_date,topology_status,open_child_market_count,city\nCYYZ,2026-06-09,child_market_open,3,Toronto\n", encoding="utf-8")
    preview.write_text(
        "icao,preview_verdict,blocking_gates,blocking_reason\n"
        "CYYZ,block_preview,base_config_error,preview gate blocked: city base/config/data contract is not ready\n",
        encoding="utf-8",
    )
    maturity.write_text(
        "icao,city,maturity_stage,trade_readiness,base_status,blocking_reason\n"
        "CYYZ,Toronto,shadow_needs_closeout_proof,not_for_live_yet,SHADOW_BASE_NEEDS_CLOSEOUT_PROOF,Нет достаточного closeout-proof.\n",
        encoding="utf-8",
    )

    payload = build_payload(now=datetime(2026, 6, 9, 5, 1, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["preview_blocking_gates"] == "closeout_review_required"
    assert "closeout review" in row["preview_blocking_reason"]
    assert "base/config/data contract" not in row["preview_blocking_reason"]


def test_build_payload_corrects_stale_forward_wait_with_maturity_promotion_review(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"HKO": {"polymarket_city": "hong-kong"}}})
    canonical.write_text('{"HKO":{"date":"2026-06-09","day_max":28}}', encoding="utf-8")
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text(
        '{"generated_at":"2026-06-09T05:00:00+00:00","cycle":{"cycle_status":"running","updated_cities":["HKO"]}}',
        encoding="utf-8",
    )
    thermal.write_text(
        "icao,city,source_grade,scanned_strikes,actual_bucket,actual_bucket_scanned\n"
        "HKO,Hong Kong,B,27|28|29,28,true\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "HKO,2026-06-09,child_market_open,3,Hong Kong\n",
        encoding="utf-8",
    )
    preview.write_text(
        "icao,preview_verdict,blocking_gates,blocking_reason\n"
        "HKO,block_preview,forward_collection_required,preview gate blocked: city needs 2 more forward snapshot day(s)\n",
        encoding="utf-8",
    )
    maturity.write_text(
        "icao,city,maturity_stage,trade_readiness,forward_snapshot_days,remaining_forward_days,base_status,blocking_reason\n"
        "HKO,hong-kong,shadow_collecting_forward,not_for_live_yet,18,0,SHADOW_BASE_OK_FORWARD_REQUIRED,Forward-пол набран; нужен promotion review.\n",
        encoding="utf-8",
    )

    payload = build_payload(now=datetime(2026, 6, 9, 5, 1, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["preview_verdict"] == "needs_review"
    assert row["preview_blocking_gates"] == "promotion_review_required"
    assert "promotion review" in row["preview_blocking_reason"]
    assert "2 more forward" not in row["preview_blocking_reason"]


def test_build_payload_populates_source_brain_gate_fields(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"KATL": {"polymarket_city": "atlanta"}}})
    canonical.write_text(
        json.dumps(
            {
                "KATL": {
                    "date": "2026-06-05",
                    "day_max": 31,
                    "last_source_qc_info": {
                        "cycle_utc": "2026-06-05T12:00:00+00:00",
                        "source_quality_grade": "D",
                        "stale_flags": ["stale_metar"],
                        "source_conflict_flags": ["consensus_sparse_support"],
                        "metar_age_min": 90,
                        "wu_present": True,
                        "wu_age_min": 4
                    },
                    "last_day_state_info": {"state": "BUILDING", "temperature_phase": "morning_build"}
                }
            }
        ),
        encoding="utf-8",
    )
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text('{"generated_at":"2026-06-05T12:01:00+00:00","cycle":{"cycle_status":"running","updated_cities":["KATL"]}}', encoding="utf-8")
    thermal.write_text(
        "icao,city,source_grade,source_flags,scanned_strikes,actual_bucket,actual_bucket_scanned\n"
        "KATL,Atlanta,D,consensus_sparse_support|metar_duplicate|nearby_partly_stale|stale_metar,30|31|32,31,true\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "KATL,2026-06-05,child_market_open,3,Atlanta\n",
        encoding="utf-8",
    )
    preview.write_text("icao,preview_verdict\nKATL,block_preview\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")

    payload = build_payload(now=datetime(2026, 6, 5, 12, 2, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["source_role"] == "weather_fact_primary"
    assert row["primary_observed_source"] == "metar"
    assert row["source_conflict_class"] == "candidate_for_advisory_downgrade"


def test_build_payload_exposes_source_split_evidence(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"LLBG": {"polymarket_city": "tel-aviv"}}})
    canonical.write_text(
        json.dumps(
            {
                "LLBG": {
                    "date": "2026-06-09",
                    "day_max": 27.0,
                    "last_source_qc_info": {
                        "cycle_utc": "2026-06-09T06:31:00+00:00",
                        "source_quality_grade": "C",
                        "source_conflict_flags": [
                            "consensus_local_bias_detected",
                            "consensus_local_hotspot",
                            "consensus_sparse_support",
                            "pws_metar_divergence",
                        ],
                        "metar_age_min": 5,
                        "metar_observation_key": "06:20Z|27.0",
                        "pws_present": True,
                        "pws_age_min": 0,
                        "pws_observation_key": "2026-06-09T06:31:21Z|22.0",
                        "pws_metar_delta": -5.0,
                        "source_consistency_score": 0.45,
                        "observation_trust_score": 0.58,
                    },
                    "last_source_reliability_info": {
                        "pws_support_rate": 0.0,
                        "pws_metar_divergence_rate": 1.0,
                        "nearby_support_rate": 0.0,
                        "reliability_score": 0.014,
                        "sample_size": 1,
                    },
                    "last_day_state_info": {"state": "BUILDING", "temperature_phase": "morning_build"},
                }
            }
        ),
        encoding="utf-8",
    )
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text('{"generated_at":"2026-06-09T06:32:00+00:00","cycle":{"cycle_status":"running","updated_cities":["LLBG"]}}', encoding="utf-8")
    thermal.write_text(
        "icao,city,source_grade,source_flags,scanned_strikes,actual_bucket,actual_bucket_scanned,movement_status\n"
        "LLBG,Tel Aviv,C,consensus_local_hotspot|pws_metar_divergence,24|25|26|27|28,27,true,normal\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "LLBG,2026-06-09,child_market_open,5,Tel Aviv\n",
        encoding="utf-8",
    )
    preview.write_text("icao,preview_verdict\nLLBG,block_preview\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")

    payload = build_payload(now=datetime(2026, 6, 9, 6, 33, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["fastest_obs_source"] == "pws"
    assert row["pws_metar_delta_c"] == -5.0
    assert row["source_consistency_score"] == 0.45
    assert row["observation_trust_score"] == 0.58
    assert row["pws_support_rate"] == 0.0
    assert row["pws_metar_divergence_rate"] == 1.0
    assert row["source_reliability_score"] == 0.014
    assert row["source_reliability_sample_size"] == 1
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "source_repair_required"
    assert row["brain_gate_confidence_cap"] == 20
    assert row["settlement_detached"] is True
    assert payload["summary"]["brain_gate_counts"]["source_repair_required"] == 1


def test_build_payload_applies_wu_primary_late_context_rule_before_classification(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    registry = tmp_path / "weather_source_registry.json"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"ZUUU": {"polymarket_city": "chengdu"}}})
    canonical.write_text(
        json.dumps(
            {
                "ZUUU": {
                    "date": "2026-06-06",
                    "day_max": 36,
                    "last_source_qc_info": {
                        "cycle_utc": "2026-06-06T12:00:00+00:00",
                        "source_quality_grade": "C",
                        "source_conflict_flags": ["nowcast_conflict", "taf_conflict", "wu_metar_divergence"],
                        "stale_flags": [
                            "closeout_mode",
                            "consensus_sparse_support",
                            "forecast_above_daymax_after_peak",
                            "metar_duplicate",
                            "nearby_all_stale",
                            "stale_metar",
                        ],
                        "wu_present": True,
                        "wu_age_min": 4,
                        "metar_age_min": 90,
                    },
                    "last_day_state_info": {"state": "PEAK_LOCKED", "temperature_phase": "past_peak"},
                }
            }
        ),
        encoding="utf-8",
    )
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text(
        '{"generated_at":"2026-06-06T12:01:00+00:00","cycle":{"cycle_status":"running","updated_cities":["ZUUU"]}}',
        encoding="utf-8",
    )
    thermal.write_text(
        "icao,city,source_grade,source_flags,scanned_strikes,actual_bucket,actual_bucket_scanned,movement_status,temperature_phase,day_state\n"
        "ZUUU,Chengdu,C,closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict|wu_metar_divergence,29|30|31|32|33|34|35|36|37|38|39|40|41,36,true,post_peak_or_stalling,past_peak,PEAK_LOCKED\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "ZUUU,2026-06-06,child_market_open,11,Chengdu\n",
        encoding="utf-8",
    )
    preview.write_text(
        "icao,preview_verdict,blocking_reason\n"
        "ZUUU,block_preview,preview gate blocked: nightly policy rows are missing for this city\n",
        encoding="utf-8",
    )
    maturity.write_text("icao,city\n", encoding="utf-8")
    registry.write_text(
        json.dumps(
            {
                "defaults": {
                    "source_role": "weather_fact_primary",
                    "primary_observed_source": "metar",
                    "settlement_reference_source": "metar",
                    "settlement_detached": True,
                },
                "icaos": {
                    "ZUUU": {
                        "primary_observed_source": "wu",
                        "settlement_reference_source": "wu",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        now=datetime(2026, 6, 6, 12, 2, tzinfo=timezone.utc),
        source_registry_json=registry,
    )

    row = payload["rows"][0]
    assert row["primary_observed_source"] == "wu"
    assert row["source_conflict_class"] == "late_context_conflict_watch"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_reason"] == "late_context_conflict_watch"
    assert "late_context_conflict_advisory" in row["issues"]
    assert "source_conflict" not in row["issues"]
    assert "medium_source_grade_C_advisory" in row["issues"]


def test_classify_row_downgrades_fresh_intraday_missing_bucket_to_warning() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support",
        "scanned_strikes": "65|66|67|68",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": None,
        "day_state": "",
        "temperature_phase": "",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert actual_bucket_pending_intraday(row) is True
    assert status == "warning"
    assert "actual_bucket_pending_intraday" in issues
    assert "actual_bucket_missing" not in issues


def test_classify_row_treats_intraday_pending_grade_d_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 74.0,
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_missing",
        "scanned_strikes": "75|78|79|80|81|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98|99|100|101|102",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": 17.0,
        "day_max_time_local": "00:13",
        "day_state": "PRE_SUNRISE",
        "temperature_phase": "morning_build",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    conflict_class = normalized_conflict_class(issues)
    gate_grade = effective_brain_grade(raw_source_grade=row["source_grade"], issues=issues)
    gate, cap, reason = brain_gate_recommendation(
        effective_grade=gate_grade,
        conflict_class=conflict_class,
        issues=issues,
    )

    assert actual_bucket_pending_intraday(row) is True
    assert status == "warning"
    assert "weak_source_grade_D_intraday_pending" in issues
    assert "weak_source_grade_D" not in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "actual_bucket_pending_intraday" in issues
    assert conflict_class == "grade_only_watch"
    assert gate_grade == "C"
    assert gate == "advisory_watch"
    assert cap == 62
    assert reason == "grade_only_watch"


def test_classify_row_keeps_stale_missing_bucket_critical() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 45.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support",
        "scanned_strikes": "65|66|67|68",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "day_max_c": None,
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
    }

    status, issues = classify_row(row)

    assert actual_bucket_pending_intraday(row) is False
    assert status == "critical"
    assert "actual_bucket_missing" in issues


def test_classify_row_downgrades_post_peak_conflict_to_late_context_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 4.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "closeout_mode|nowcast_conflict|wu_metar_divergence|forecast_above_daymax_after_peak",
        "scanned_strikes": "17|18|19|20",
        "actual_bucket": "18",
        "actual_bucket_scanned": True,
        "day_max_c": 18.2,
        "day_state": "STALLING",
        "temperature_phase": "past_peak",
        "thermal_movement": "post_peak_or_stalling",
        "thermal_opportunity": "settled_actual_bucket",
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_covered_grade_d_as_live_block_warning() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 20.0,
            "source_grade": "D",
            "source_flags": "nowcast_conflict",
            "scanned_strikes": "28|29|30",
            "actual_bucket": "29",
            "actual_bucket_scanned": True,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 3,
            "preview_verdict": "block_preview",
        }
    )

    assert status == "warning"
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues
    assert "source_conflict_or_closeout_flag" not in issues
    assert "weak_source_grade_D" not in issues


def test_classify_row_treats_grade_d_with_fresh_wu_actual_as_source_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|stale_metar",
        "scanned_strikes": "49|50|51|52|53|54|55|56|57|58|59|60|61|62|63",
        "actual_bucket": "61",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert grade_d_obs_support_advisory(row, set(row["source_flags"].split("|"))) is True
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "weak_source_grade_D" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_late_context_supported_pws_metar_split_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_mixed|consensus_mixed_support|nearby_all_stale|pws_duplicate|pws_metar_divergence",
        "scanned_strikes": "11|12|13|14|15",
        "actual_bucket": "13",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "thermal_movement": "post_peak_or_stalling",
        "temperature_phase": "morning_build",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": 0.0,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_pws_metar_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_supported_pws_nowcast_split_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "fastest_obs_source": "wu",
        "source_grade": "C",
        "source_flags": "consensus_mixed|consensus_mixed_support|consensus_wide_consensus_spread|nearby_all_stale|nowcast_conflict|pws_duplicate|pws_metar_divergence",
        "scanned_strikes": "11|12|13|14|15",
        "actual_bucket": "14",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "thermal_movement": "normal",
        "temperature_phase": "morning_build",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 3.0,
        "wu_metar_delta_c": 0.0,
        "observation_trust_score": 0.64,
        "source_consistency_score": 0.52,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert classify_grade_pressure(row, flags) == "advisory"
    assert classify_source_conflict(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_unsupported_pws_metar_split_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 0.0,
        "fastest_obs_source": "pws",
        "source_grade": "D",
        "source_flags": "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|pws_metar_divergence",
        "scanned_strikes": "24|25|26|27|28",
        "actual_bucket": "27",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "thermal_movement": "post_peak_or_stalling",
        "pws_support_rate": 0.0,
        "pws_metar_divergence_rate": 1.0,
        "pws_metar_delta_c": -5.0,
        "wu_metar_delta_c": None,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_pws_metar_support_advisory(row, flags) is False
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_clean_observed_wu_metar_divergence_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 8.0,
        "fastest_obs_age_min": 3.0,
        "fastest_obs_source": "metar",
        "source_grade": "A",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
        "scanned_strikes": "31|32|33|34|35|36",
        "actual_bucket": "34",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "metar_age_min": 3.0,
        "wu_age_min": 7.0,
        "wu_metar_delta_c": 0.0,
        "source_consistency_score": 1.0,
        "observation_trust_score": 0.95,
        "nearby_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "source_conflict" not in issues
    assert "nowcast_conflict_advisory" in issues


def test_classify_row_keeps_taf_nowcast_wu_metar_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 8.0,
        "fastest_obs_age_min": 10.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "12|13|14|15|16",
        "actual_bucket": "14",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "wu_metar_delta_c": 2.0,
        "source_consistency_score": 0.52,
        "observation_trust_score": 0.34,
        "nearby_support_rate": 1.0,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is False
    assert classify_source_conflict(row, flags) == "hard"
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_support_only_nowcast_grade_d_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|nowcast_conflict|stale_metar",
        "scanned_strikes": "79|80|81|82|83",
        "actual_bucket": "82",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert support_only_nowcast_conflict(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_fresh_last_good_metar_overrides_stale_qc_age() -> None:
    effective_age, qc_age, source = effective_metar_age_from_state(
        {"metar_age_min": 1438.0},
        {"last_good_metar": {"obs_age_min": 14.0, "raw": "LLBG 261220Z 32013KT 9999 FEW030 25/15 Q1014 NOSIG"}},
        now=datetime(2026, 5, 26, 12, 34, tzinfo=timezone.utc),
    )

    assert effective_age == 14.0
    assert qc_age == 1438.0
    assert source == "last_good_metar"


def test_classify_row_marks_qc_metar_age_mismatch_as_warning_not_critical() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 26.0,
            "fastest_obs_age_min": 14.0,
            "source_grade": "D",
            "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar",
            "metar_age_source": "last_good_metar",
            "scanned_strikes": "19|20|21|22|23|24|25|26|27|28|29|30",
            "actual_bucket": "26",
            "actual_bucket_scanned": True,
            "topology_status": "child_market_open",
            "open_child_market_count": 5,
            "preview_verdict": "block_preview",
        }
    )

    assert status == "warning"
    assert "qc_metar_age_stale_vs_last_good_metar" in issues
    assert "weak_source_grade_D_live_block" in issues
    assert "obs_signal_stale_over_45m" not in issues
    assert "weak_source_grade_D" not in issues


def test_classify_row_downgrades_city_qc_stale_when_obs_and_market_are_fresh() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 55.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "",
        "scanned_strikes": "78|79|80",
        "actual_bucket": "79",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert observation_and_market_fresh(row) is True
    assert "city_qc_stale_advisory_obs_fresh" in issues
    assert "city_qc_stale_over_45m" not in issues


def test_classify_row_keeps_city_qc_stale_warning_when_obs_are_stale() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 55.0,
        "fastest_obs_age_min": 30.0,
        "source_grade": "B",
        "source_flags": "",
        "scanned_strikes": "78|79|80",
        "actual_bucket": "79",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)

    assert observation_and_market_fresh(row) is False
    assert "city_qc_stale_over_45m" in issues
    assert "city_qc_stale_advisory_obs_fresh" not in issues


def test_classify_row_keeps_uncovered_grade_d_critical() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 20.0,
            "source_grade": "D",
            "scanned_strikes": "28|30",
            "actual_bucket": "29",
            "actual_bucket_scanned": False,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 2,
        }
    )

    assert status == "critical"
    assert "weak_source_grade_D" in issues
    assert "actual_bucket_not_scanned" in issues


def test_classify_row_separates_closeout_mode_from_source_conflict() -> None:
    status, issues = classify_row(
        {
            "canonical_present": True,
            "runtime_age_min": 1.0,
            "city_qc_age_min": 5.0,
            "fastest_obs_age_min": 12.0,
            "source_grade": "B",
            "source_flags": "closeout_mode|consensus_sparse_support",
            "scanned_strikes": "7|8|9",
            "actual_bucket": "8",
            "actual_bucket_scanned": True,
            "topology_status": "quote_rows_present",
            "open_child_market_count": 3,
        }
    )

    assert status == "warning"
    assert "closeout_mode_active" in issues
    assert "source_conflict" not in issues
    assert "source_conflict_or_closeout_flag" not in issues


def test_classify_row_marks_fresh_nowcast_only_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|forecast_stale|model_cycle_stale|nowcast_conflict",
        "scanned_strikes": "52|53|54",
        "actual_bucket": "53",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_local_hotspot_divergence_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 12.0,
        "fastest_obs_age_min": 2.0,
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|nowcast_conflict|pws_metar_divergence",
        "scanned_strikes": "30|31|32|33|34",
        "actual_bucket": "32",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_local_hotspot_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_closeout_support_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "29|30|31|32|33|34|35|36|37",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_wu_primary_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_closeout_support_conflict_as_advisory_for_grade_c() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "C",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "29|30|31|32|33|34|35|36|37",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_wu_primary_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "medium_source_grade_C_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_metar_wu_support_divergence_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "metar_age_min": 25.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nearby_partly_stale|stale_metar|wu_metar_divergence",
        "scanned_strikes": "55|60|61|62|63|64|65|66|67|68|69|70|71|72|73|74|79|80|81|82|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98",
        "actual_bucket": "75",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert metar_wu_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_wu_divergence_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 4.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "metar",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nearby_all_stale|wu_metar_divergence",
        "scanned_strikes": "13|14|15|16|17|18|19|20|21|22|23|24",
        "actual_bucket": "24",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert metar_wu_support_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_support_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26",
        "actual_bucket": "18",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "UNSTABLE",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_late_taf_only_conflict_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 58.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|stale_metar|taf_conflict",
        "scanned_strikes": "21|22|23|24|25|26|27|28|29|30|31|32|33",
        "actual_bucket": "30",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 13,
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_missing_support_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "metar_age_min": 56.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing",
        "scanned_strikes": "75|76|77|78|79|80|81|82|83|84|85|86|87|88|89|90|91|92|93|94",
        "actual_bucket": "82",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 20,
        "temperature_phase": "morning_build",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_missing_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_wu_primary_taf_missing_soft_wu_metar_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 163.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|taf_missing|wu_metar_soft_divergence",
        "scanned_strikes": "75|76|77|78|79|80|81|83|84|85|86|87|88|89|90|91|92|93|94|95|96|97|98|99|100|101|102",
        "actual_bucket": "63",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_missing_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_supported_pws_nowcast_with_small_wu_delta_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "metar_age_min": 4.0,
        "wu_age_min": 9.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "metar",
        "source_flags": "consensus_mixed|consensus_mixed_support|metar_duplicate|nowcast_conflict|pws_metar_divergence",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": -1.0,
        "observation_trust_score": 0.68,
        "source_consistency_score": 0.52,
        "scanned_strikes": "11|12|13|14|15|16|17|18|19|20|21|23",
        "actual_bucket": "15",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 12,
        "temperature_phase": "morning_build",
        "day_state": "BUILDING",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_eglc_like_low_trust_clean_wu_pws_nowcast_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 6.52,
        "fastest_obs_age_min": 8.0,
        "metar_age_min": 8.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_mixed|consensus_mixed_support|metar_duplicate|nowcast_conflict|pws_metar_divergence",
        "pws_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "pws_metar_delta_c": 2.0,
        "wu_metar_delta_c": 0.0,
        "observation_trust_score": 0.44,
        "source_consistency_score": 0.52,
        "scanned_strikes": "11|12|13|14|15|16|17|18|19|20|21|23",
        "actual_bucket": "15",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "STALLING",
        "thermal_movement": "normal",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert supported_pws_nowcast_conflict_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "nowcast_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_zbaa_like_clean_late_taf_nowcast_context_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 9.0,
        "metar_age_min": 26.0,
        "source_grade": "C",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nearby_all_stale|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "wu_metar_delta_c": 0.0,
        "source_consistency_score": 0.56,
        "observation_trust_score": 0.59,
        "scanned_strikes": "22|23|24|25|26|27|28|29|30|31|32|33",
        "actual_bucket": "28",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 12,
        "temperature_phase": "past_peak",
        "day_state": "UNSTABLE",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_clean_metar_wu_taf_nowcast_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert classify_grade_pressure(row, flags) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "medium_source_grade_C" not in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_wu_primary_taf_missing_with_pws_divergence_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 5.0,
        "source_grade": "C",
        "primary_observed_source": "wu",
        "fastest_obs_source": "pws",
        "source_flags": "consensus_local_bias_detected|consensus_local_hotspot|consensus_sparse_support|nowcast_conflict|pws_metar_divergence|taf_missing",
        "scanned_strikes": "22|23|24|25|26|27|28",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 7,
        "temperature_phase": "morning_build",
        "day_state": "BUILDING",
        "thermal_movement": "slow_warm",
        "preview_verdict": "block_preview",
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert wu_primary_taf_missing_support_advisory(row, flags) is False
    assert classify_source_conflict(row, flags) == "hard"
    assert "source_conflict" in issues
    assert "medium_source_grade_C" in issues
    assert "medium_source_grade_C_advisory" not in issues


def test_classify_row_treats_wu_primary_closeout_taf_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "source_grade": "D",
        "primary_observed_source": "wu",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "27|28|29|30|31|32|33|34|35|36|37|38|39|40",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert wu_primary_taf_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_primary_wu_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 1.0,
        "metar_age_min": 47.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict|stale_metar|wu_metar_divergence",
        "scanned_strikes": "12|13|14|15|16|17|18|19|20|21|22",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_metar_wu_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_late_metar_primary_taf_support_conflict_as_late_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "metar_age_min": 41.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "fastest_obs_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "25|26|27|28|29|30|31|32|33|34|35|36|37|40",
        "actual_bucket": "34",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert late_context_metar_wu_support_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_taf_plus_nowcast_with_clean_fact_as_advisory() -> None:
    base = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "nowcast_conflict|taf_conflict",
        "scanned_strikes": "31|32|33",
        "actual_bucket": "32",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(dict(base))
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues

    grade_c = dict(base, source_grade="C", source_flags="nowcast_conflict|forecast_above_daymax_after_peak")
    _status, issues = classify_row(grade_c)
    assert "source_conflict" in issues
    assert "medium_source_grade_C" in issues


def test_classify_row_treats_pure_taf_mapping_with_clean_fact_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|taf_conflict",
        "scanned_strikes": "16|17|18",
        "actual_bucket": "17",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "taf_advisory"
    assert "taf_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_treats_grade_c_taf_mapping_with_clean_fact_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "source_grade": "C",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict",
        "scanned_strikes": "27|28|29|30",
        "actual_bucket": "29",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 4,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_source_conflict(row, set(row["source_flags"].split("|"))) == "taf_advisory"
    assert "taf_conflict_advisory" in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues
    assert "source_conflict" not in issues


def test_classify_row_marks_grade_c_model_stale_pressure_as_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_stale|model_cycle_stale|nowcast_conflict",
        "scanned_strikes": "15|16|17",
        "actual_bucket": "16",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert classify_grade_pressure(row, set(row["source_flags"].split("|"))) == "advisory"
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_keeps_grade_c_source_divergence_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|pws_metar_divergence|forecast_stale",
        "scanned_strikes": "24|25|26",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)

    assert classify_grade_pressure(row, set(row["source_flags"].split("|"))) == "hard"
    assert "medium_source_grade_C" in issues
    assert "medium_source_grade_C_advisory" not in issues


def test_classify_row_marks_forecast_above_daymax_after_peak_as_edge_candidate() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|forecast_above_daymax_after_peak|forecast_stale|model_cycle_stale",
        "scanned_strikes": "18|19|20",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues


def test_classify_row_keeps_closed_market_scan_out_of_source_hard_block() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 4.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak",
        "scanned_strikes": "28|29|30",
        "actual_bucket": "30",
        "actual_bucket_scanned": True,
        "topology_status": "tokenized_but_closed_or_paused",
        "open_child_market_count": 0,
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_forecast_above_daymax_with_taf_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "source_grade": "C",
        "source_flags": "closeout_mode|forecast_above_daymax_after_peak|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "30|31|32",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 3,
    }

    _status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert classify_forecast_above_daymax(row, flags) == "hard"
    assert "source_conflict" in issues
    assert "forecast_above_daymax_post_peak_edge" not in issues


def test_classify_row_downgrades_post_peak_taf_forecast_conflict_with_clean_fact() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 5.0,
        "fastest_obs_source": "metar",
        "source_grade": "C",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|taf_conflict",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26|27|28",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "NEUTRAL",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_downgrades_closeout_taf_conflict_after_rollover_with_clean_fact() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "metar",
        "source_grade": "B",
        "primary_observed_source": "wu",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict",
        "scanned_strikes": "27|28|29|30|31|32|33|34|35|36|37|38|39|40",
        "actual_bucket": "31",
        "actual_bucket_scanned": True,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 14,
        "preview_verdict": "block_preview",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "taf_advisory"
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "taf_conflict_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_actual_bucket_pending_intraday_allows_rollover_daymax() -> None:
    row = {
        "actual_bucket": "",
        "scanned_strikes": "27|28|29|30",
        "open_child_market_count": 4,
        "fastest_obs_age_min": 6.0,
        "day_max_c": 28.0,
        "day_max_time_local": "00:09",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "insufficient_trace",
    }

    assert actual_bucket_pending_intraday(row) is True


def test_classify_row_downgrades_rollover_nowcast_pending_bucket_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "wu",
        "source_grade": "B",
        "source_flags": "consensus_sparse_support|metar_duplicate|nowcast_conflict",
        "scanned_strikes": "25|26|27|28|29|30|31|32|33|34|35",
        "actual_bucket": "",
        "actual_bucket_scanned": False,
        "topology_status": "quote_rows_present",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "day_max_c": 30.0,
        "day_max_time_local": "00:09",
        "temperature_phase": "morning_build",
        "day_state": "PRE_SUNRISE",
        "thermal_movement": "insufficient_trace",
        "thermal_opportunity": "no_actual_bucket",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert actual_bucket_pending_intraday(row) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "actual_bucket_pending_intraday" in issues
    assert "actual_bucket_missing" not in issues
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_wu_primary_late_mixed_support_conflict() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "metar",
        "source_grade": "C",
        "primary_observed_source": "wu",
        "source_flags": "consensus_sparse_support|nowcast_conflict|taf_conflict|wu_metar_divergence",
        "scanned_strikes": "16|17|18|19|20|21|22|23|24|25|26",
        "actual_bucket": "20",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "preview_verdict": "block_preview",
        "temperature_phase": "morning_build",
        "day_state": "UNSTABLE",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "late_context_conflict_advisory" in issues
    assert "source_conflict" not in issues
    assert "medium_source_grade_C_advisory" in issues
    assert "medium_source_grade_C" not in issues


def test_classify_row_downgrades_obs_supported_grade_d_post_peak_edge() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 2.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|nearby_all_stale|stale_metar",
        "scanned_strikes": "28|29|30",
        "actual_bucket": "29",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "PEAK_LOCKED",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_forecast_above_daymax(row, flags) == "post_peak_edge"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "forecast_above_daymax_post_peak_edge" in issues
    assert "source_conflict" not in issues


def test_classify_row_keeps_obs_supported_grade_d_with_live_nowcast_conflict_hard() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 3.0,
        "fastest_obs_source": "wu",
        "source_grade": "D",
        "source_flags": "closeout_mode|consensus_sparse_support|nowcast_conflict|metar_duplicate|nearby_partly_stale|pws_metar_divergence|stale_metar",
        "scanned_strikes": "18|19|20",
        "actual_bucket": "19",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 3,
        "preview_verdict": "block_preview",
        "temperature_phase": "past_peak",
        "day_state": "STALLING",
        "thermal_movement": "post_peak_or_stalling",
    }

    status, issues = classify_row(row)

    assert status == "warning"
    assert support_only_nowcast_conflict(row, set(row["source_flags"].split("|"))) is False
    assert "weak_source_grade_D_live_block" in issues
    assert "source_conflict" in issues


def test_classify_row_downgrades_soft_wu_metar_divergence_with_stale_metar_support() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 58.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence|wu_metar_soft_divergence",
        "scanned_strikes": "89|90|91|92|93",
        "actual_bucket": "91",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 5,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert soft_wu_metar_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_stale_metar_wu_support_divergence_to_advisory() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 6.0,
        "fastest_obs_source": "wu",
        "metar_age_min": 32.0,
        "wu_age_min": 6.0,
        "source_grade": "D",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|wu_metar_divergence",
        "wu_metar_delta_c": 2.0,
        "source_consistency_score": 0.7,
        "nearby_support_rate": 0.8,
        "scanned_strikes": "28|29|30|31|32|33|34|35|36|37|38",
        "actual_bucket": "25",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "temperature_phase": "morning_build",
        "day_state": "ACCELERATING",
        "thermal_movement": "post_peak_or_stalling",
        "preview_verdict": "block_preview",
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert stale_metar_wu_support_divergence_advisory(row, flags) is True
    assert grade_d_obs_support_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "late_advisory"
    assert "weak_source_grade_D_obs_support_advisory" in issues
    assert "late_context_conflict_advisory" in issues
    assert "weak_source_grade_D_live_block" not in issues
    assert "source_conflict" not in issues


def test_classify_row_downgrades_clean_metar_primary_wu_support_divergence() -> None:
    row = {
        "canonical_present": True,
        "runtime_age_min": 1.0,
        "city_qc_age_min": 5.0,
        "fastest_obs_age_min": 7.0,
        "fastest_obs_source": "metar",
        "metar_age_min": 7.0,
        "wu_age_min": 10.0,
        "source_grade": "B",
        "primary_observed_source": "metar",
        "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
        "scanned_strikes": "31|32|33|34|35|36|37|38|39|40|41|42|45",
        "actual_bucket": "36",
        "actual_bucket_scanned": True,
        "topology_status": "child_market_open",
        "open_child_market_count": 11,
        "source_consistency_score": 1.0,
        "observation_trust_score": 0.83,
        "nearby_support_rate": 1.0,
        "pws_metar_divergence_rate": 0.0,
        "wu_metar_delta_c": -1.0,
    }

    status, issues = classify_row(row)
    flags = set(row["source_flags"].split("|"))

    assert status == "warning"
    assert clean_observed_support_divergence_advisory(row, flags) is True
    assert classify_source_conflict(row, flags) == "advisory"
    assert "nowcast_conflict_advisory" in issues
    assert "source_conflict" not in issues
