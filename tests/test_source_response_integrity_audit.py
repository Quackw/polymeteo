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
    effective_metar_age_from_state,
    grade_d_obs_support_advisory,
    observation_and_market_fresh,
    support_only_nowcast_conflict,
)


def test_build_payload_filters_inactive_polymarket_cities(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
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
    preview.write_text("icao,preview_verdict\nKBKF,\nKDEN,block_preview\n", encoding="utf-8")

    payload = build_payload(now=datetime(2026, 5, 30, 12, 1, tzinfo=timezone.utc))

    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
    assert payload["summary"]["active_polymarket_cities"] == 1


def test_build_payload_populates_source_brain_gate_fields(monkeypatch, tmp_path) -> None:
    import scripts.source_response_integrity_audit as audit

    canonical = tmp_path / "day_state.json"
    legacy = tmp_path / "legacy.json"
    runtime = tmp_path / "runtime.json"
    thermal = tmp_path / "thermal.csv"
    topology = tmp_path / "topology.csv"
    preview = tmp_path / "preview.csv"
    monkeypatch.setattr(audit, "CANONICAL_DAY_STATE", canonical)
    monkeypatch.setattr(audit, "LEGACY_DAY_STATE", legacy)
    monkeypatch.setattr(audit, "RUNTIME_STATE", runtime)
    monkeypatch.setattr(audit, "SOURCE_THERMAL_CSV", thermal)
    monkeypatch.setattr(audit, "TOPOLOGY_CSV", topology)
    monkeypatch.setattr(audit, "PREVIEW_CSV", preview)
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

    payload = build_payload(now=datetime(2026, 6, 5, 12, 2, tzinfo=timezone.utc))

    row = payload["rows"][0]
    assert row["source_role"] == "weather_fact_primary"
    assert row["primary_observed_source"] == "metar"
    assert row["source_conflict_class"] == "candidate_for_advisory_downgrade"
    assert row["effective_brain_grade"] == "C"
    assert row["brain_gate_recommendation"] == "advisory_watch"
    assert row["brain_gate_confidence_cap"] == 58
    assert row["settlement_detached"] is True
    assert payload["summary"]["brain_gate_counts"]["advisory_watch"] == 1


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
