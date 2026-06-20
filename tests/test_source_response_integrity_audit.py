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


def test_build_payload_normalizes_us_market_bucket_to_celsius(monkeypatch, tmp_path) -> None:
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
        lambda: {"STATIONS": {"KBKF": {"polymarket_city": "denver"}}},
    )
    canonical.write_text('{"KBKF":{"date":"2026-06-20","day_max":19}}', encoding="utf-8")
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text(
        '{"generated_at":"2026-06-20T14:00:00+00:00","cycle":{"cycle_status":"running","updated_cities":["KBKF"]}}',
        encoding="utf-8",
    )
    thermal.write_text(
        "icao,city,source_grade,scanned_strikes,actual_bucket,actual_bucket_scanned\n"
        "KBKF,Denver,D,64|65|66,64,true\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "KBKF,2026-06-20,child_market_open,3,Denver\n",
        encoding="utf-8",
    )
    preview.write_text("icao,preview_verdict,blocking_gates,blocking_reason\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")

    payload = build_payload(now=datetime(2026, 6, 20, 14, 1, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["actual_bucket"] == "64"
    assert row["actual_bucket_unit"] == "F"
    assert row["actual_bucket_c"] == 17.78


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


def test_build_payload_prefers_non_hard_source_conflict_resolution_override(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    maturity = tmp_path / "maturity.csv"
    source_resolution = tmp_path / "source_conflict_resolution.json"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
    monkeypatch.setattr(audit, "MATURITY_CSV", maturity)
    monkeypatch.setattr(audit, "read_station_assignments", lambda: {"STATIONS": {"EGLC": {"polymarket_city": "london"}}})
    canonical.write_text(
        json.dumps(
            {
                "EGLC": {
                    "date": "2026-06-16",
                    "day_max": 21.0,
                    "last_source_qc_info": {
                        "cycle_utc": "2026-06-16T10:18:39+00:00",
                        "source_quality_grade": "D",
                        "source_conflict_flags": ["consensus_mixed_support", "pws_metar_divergence", "wu_metar_divergence"],
                        "stale_flags": ["metar_duplicate"],
                        "metar_age_min": 28,
                        "wu_present": True,
                        "wu_age_min": 6,
                        "pws_present": True,
                        "pws_age_min": 8,
                    },
                    "last_day_state_info": {"state": "STALLING", "temperature_phase": "late_morning_build"},
                }
            }
        ),
        encoding="utf-8",
    )
    legacy.write_text("{}", encoding="utf-8")
    runtime.write_text(
        '{"generated_at":"2026-06-16T10:24:03+00:00","cycle":{"cycle_status":"running","updated_cities":["EGLC"]}}',
        encoding="utf-8",
    )
    thermal.write_text(
        "icao,city,source_grade,source_flags,scanned_strikes,actual_bucket,actual_bucket_scanned,movement_status\n"
        "EGLC,London,D,consensus_mixed|consensus_mixed_support|metar_duplicate|pws_metar_divergence|wu_metar_divergence,22|23|24|25|26|27|28|29|30|31|32,21,true,normal\n",
        encoding="utf-8",
    )
    topology.write_text(
        "icao,local_date,topology_status,open_child_market_count,city\n"
        "EGLC,2026-06-16,child_market_open,11,London\n",
        encoding="utf-8",
    )
    preview.write_text("icao,preview_verdict\nEGLC,block_preview\n", encoding="utf-8")
    maturity.write_text("icao,city\n", encoding="utf-8")
    source_resolution.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "EGLC",
                        "conflict_class": "candidate_for_advisory_downgrade",
                        "effective_brain_grade": "C",
                        "brain_gate_recommendation": "advisory_watch",
                        "brain_gate_confidence_cap": 58,
                        "brain_gate_reason": "source_preference_review_ready",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        now=datetime(2026, 6, 16, 10, 25, tzinfo=timezone.utc),
        source_conflict_resolution_json=source_resolution,
    )

    row = payload["rows"][0]
    assert row["source_conflict_class"] == "candidate_for_advisory_downgrade"
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_reason"] == "source_preference_review_ready"
    assert row["brain_gate_confidence_cap"] == 58
    assert payload["summary"]["brain_gate_counts"]["advisory_watch"] == 1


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
