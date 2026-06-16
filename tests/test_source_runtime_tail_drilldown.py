from __future__ import annotations

import json
from pathlib import Path

from scripts.source_runtime_tail_drilldown import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def empty(path: Path) -> Path:
    write_json(path, {"rows": []})
    return path


def test_tail_drilldown_identifies_sbgr_stale_actual(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "SBGR", "source_flags": "stale_metar|taf_conflict", "issues": "shadow_source_repair_obs_signal_stale_over_45m"}]})
    write_json(worklist, {"rows": [{"icao": "SBGR", "city": "Sao Paulo", "repair_lane": "stale_actual_repair", "runtime_source_grade": "D", "fastest_obs_age_min": 1436}]})
    write_json(progress, {"rows": [{"icao": "SBGR", "repair_lane": "stale_actual_repair", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3}]})

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "actual_stream_stale"
    assert payload["summary"]["actual_stream_repair_icaos"] == ["SBGR"]


def test_tail_drilldown_prefers_specific_worklist_action_for_stale_actual_runtime_tail(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "SBGR", "source_flags": "stale_metar", "issues": "obs_signal_stale_over_25m"}]})
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "stale_actual_repair",
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 44,
                    "next_action": "stale_actual_repair: resolve nowcast vs observed heating path before Telegram readiness",
                }
            ]
        },
    )
    write_json(
        progress,
        {"rows": [{"icao": "SBGR", "repair_lane": "stale_actual_repair", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3}]},
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["next_action"] == "stale_actual_repair: resolve nowcast vs observed heating path before Telegram readiness"


def test_tail_drilldown_identifies_advisory_qc_lag_with_fresh_obs(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "RPLL", "issues": "city_qc_stale_advisory_obs_fresh|nowcast_conflict_advisory"}]})
    write_json(worklist, {"rows": [{"icao": "RPLL", "repair_lane": "advisory_conflict_validation", "runtime_source_grade": "B", "fastest_obs_age_min": 2, "city_qc_age_min": 58}]})
    write_json(progress, {"rows": [{"icao": "RPLL", "repair_lane": "advisory_conflict_validation", "repair_status": "collecting_clean_samples", "consecutive_pass": 1, "required_clean_samples": 6}]})

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_qc_lag_obs_fresh"
    assert row["remaining_clean_samples"] == 5
    assert payload["summary"]["advisory_validation_icaos"] == ["RPLL"]


def test_tail_drilldown_prefers_specific_progress_action_over_generic_advisory_text(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "KBKF", "issues": "preview_blocked"}]})
    write_json(worklist, {"rows": [{"icao": "KBKF", "repair_lane": "advisory_conflict_validation", "runtime_source_grade": "C", "fastest_obs_age_min": 5}]})
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                    "next_action": "advisory_conflict_validation: keep collecting clean samples until required threshold",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["next_action"] == "advisory_conflict_validation: keep collecting clean samples until required threshold"


def test_tail_drilldown_promotes_advisory_lane_to_actual_stream_stale_when_freshness_is_blocker(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar",
                    "issues": "preview_blocked",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 37,
                    "city_qc_age_min": 12,
                    "issues": ["obs_signal_stale_over_25m", "preview_blocked", "weak_source_grade_D_live_block"],
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["runtime_not_fresh_enough"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "actual_stream_stale"


def test_tail_drilldown_keeps_fresh_observed_source_preference_conflict_as_advisory_validation(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 7,
                    "city_qc_age_min": 6,
                    "issues": ["preview_blocked", "source_conflict", "weak_source_grade_D_live_block"],
                    "source_flags": ["consensus_sparse_support", "metar_duplicate", "stale_metar", "wu_metar_divergence"],
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "weather_brain_root_cause": "observed_source_preference_conflict",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_validation"
    assert "validate advisory" in row["explanation"]
    assert payload["summary"]["actual_stream_repair_icaos"] == []


def test_tail_drilldown_keeps_fresh_taf_conflict_as_advisory_validation(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "source_flags": "consensus_sparse_support|nearby_all_stale|nowcast_conflict|stale_metar|taf_conflict",
                    "issues": "late_context_conflict_advisory|preview_blocked|taf_conflict_advisory|weak_source_grade_D_obs_support_advisory",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 9,
                    "city_qc_age_min": 6,
                    "issues": ["late_context_conflict_advisory", "preview_blocked", "taf_conflict_advisory", "weak_source_grade_D_obs_support_advisory"],
                    "source_flags": ["consensus_sparse_support", "nearby_all_stale", "nowcast_conflict", "stale_metar", "taf_conflict"],
                    "source_conflict_class": "advisory_taf_mapping_conflict",
                    "weather_brain_root_cause": "taf_conflict",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_validation"
    assert payload["summary"]["actual_stream_repair_icaos"] == []


def test_tail_drilldown_classifies_timing_masked_source_replay_as_advisory_shadow_wait(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|taf_conflict",
                    "issues": "preview_blocked|taf_conflict_advisory",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "B",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 8,
                    "city_qc_age_min": 13,
                    "issues": ["preview_blocked", "taf_conflict_advisory"],
                    "source_flags": ["consensus_sparse_support", "metar_duplicate", "stale_metar", "taf_conflict"],
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "weather_brain_root_cause": "taf_observed_source_divergence",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "current_flow_block_type": "source_context_replay",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
        source_reliability_json=source_reliability,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_shadow_wait"
    assert payload["summary"]["advisory_shadow_icaos"] == ["KBKF"]
    assert payload["summary"]["advisory_validation_icaos"] == ["KBKF"]


def test_tail_drilldown_classifies_timing_or_truth_wait_without_active_lane_as_advisory_shadow_wait(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "source_flags": "consensus_sparse_support|metar_duplicate|nearby_all_stale|nowcast_conflict|stale_metar",
                    "issues": "late_context_conflict_advisory|medium_source_grade_C_advisory|preview_blocked",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 3,
                    "city_qc_age_min": 4,
                    "issues": [
                        "late_context_conflict_advisory",
                        "medium_source_grade_C_advisory",
                        "preview_blocked",
                    ],
                    "source_flags": [
                        "consensus_sparse_support",
                        "metar_duplicate",
                        "nearby_all_stale",
                        "nowcast_conflict",
                        "stale_metar",
                    ],
                    "source_conflict_class": "advisory_nowcast_conflict",
                    "weather_brain_root_cause": "late_context_conflict",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "SBGR",
                    "current_flow_block_type": "timing_or_truth_wait",
                    "current_lane_exposure_state": "strict_blocked_by_gate_or_policy",
                    "active_lane_exposure": False,
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
        source_reliability_json=source_reliability,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_shadow_wait"
    assert row["next_action"].startswith("keep advisory source replay in watch/shadow mode")
    assert payload["summary"]["advisory_shadow_icaos"] == ["SBGR"]
    assert payload["summary"]["active_repair_icaos"] == []
    assert payload["summary"]["priority_frontier_icaos"] == []
    assert payload["summary"]["next_action"] == (
        "no active runtime repair push; keep advisory replay/watch-only tails collecting clean samples: SBGR"
    )


def test_tail_drilldown_classifies_bootstrap_watch_source_preference_review_as_advisory_shadow_wait(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "consensus_sparse_support|metar_duplicate|stale_metar|wu_metar_divergence",
                    "issues": "preview_blocked|source_conflict|weak_source_grade_D_live_block",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 7,
                    "city_qc_age_min": 2,
                    "issues": ["preview_blocked", "source_conflict", "weak_source_grade_D_live_block"],
                    "source_flags": ["consensus_sparse_support", "metar_duplicate", "stale_metar", "wu_metar_divergence"],
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "weather_brain_root_cause": "observed_source_preference_conflict",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "current_flow_block_type": "bootstrap_or_watch",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                    "source_alert_scope": "watch_or_advisory_no_hard_source",
                    "resolution_class": "source_preference_review_ready",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
        source_reliability_json=source_reliability,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "advisory_shadow_wait"
    assert row["next_action"].startswith("keep advisory source replay in watch/shadow mode")
    assert payload["summary"]["advisory_shadow_icaos"] == ["KBKF"]
    assert payload["summary"]["active_repair_icaos"] == []
    assert payload["summary"]["priority_frontier_icaos"] == []


def test_tail_drilldown_classifies_closeout_replay_without_active_lane_as_source_c_evidence(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    source_reliability = tmp_path / "source_reliability.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "source_flags": "closeout_mode|consensus_sparse_support|forecast_above_daymax_after_peak|metar_duplicate|stale_metar",
                    "issues": "closeout_mode_active|forecast_above_daymax_post_peak_edge|preview_blocked|weak_source_grade_D_obs_support_advisory",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "C",
                    "effective_brain_grade": "C",
                    "fastest_obs_age_min": 2,
                    "city_qc_age_min": 4,
                    "issues": [
                        "closeout_mode_active",
                        "forecast_above_daymax_post_peak_edge",
                        "preview_blocked",
                    ],
                    "source_flags": [
                        "closeout_mode",
                        "consensus_sparse_support",
                        "forecast_above_daymax_after_peak",
                        "metar_duplicate",
                        "stale_metar",
                    ],
                    "source_conflict_class": "candidate_for_advisory_downgrade",
                    "weather_brain_root_cause": "post_peak_forecast_above_daymax_conflict",
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "sample_blockers": [],
                    "consecutive_pass": 3,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                    "next_action": "advisory_conflict_validation: keep collecting clean samples until required threshold",
                }
            ]
        },
    )
    write_json(
        source_reliability,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "current_flow_block_type": "closeout_replay",
                    "current_lane_exposure_state": "strict_blocked_by_timing",
                    "active_lane_exposure": False,
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
        source_reliability_json=source_reliability,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "source_c_needs_evidence"
    assert row["next_action"].startswith("collect source-C closeout/evidence")
    assert payload["summary"]["source_c_evidence_icaos"] == ["FACT"]
    assert payload["summary"]["active_repair_icaos"] == []
    assert payload["summary"]["priority_frontier_icaos"] == []


def test_tail_drilldown_carries_normalized_sample_grade_from_progress(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": []})
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "advisory_conflict_validation",
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 3,
                    "city_qc_age_min": 10,
                }
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "consecutive_pass": 1,
                    "required_clean_samples": 6,
                    "sample_runtime_grade": "C",
                    "runtime_grade_policy_note": "advisory_runtime_grade_normalized_for_sample_gate",
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["runtime_source_grade"] == "D"
    assert row["sample_runtime_grade"] == "C"
    assert row["runtime_grade_policy_note"] == "advisory_runtime_grade_normalized_for_sample_gate"


def test_tail_drilldown_identifies_weak_runtime_grade_repair(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "source_flags": "metar_duplicate|stale_metar",
                    "issues": "weak_source_grade_D_live_block|source_conflict|preview_blocked",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "repair_lane": "weak_runtime_source_repair",
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 4,
                    "city_qc_age_min": 3,
                }
            ]
        },
    )
    write_json(progress, {"rows": [{"icao": "KBKF", "repair_lane": "weak_runtime_source_repair", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3}]})

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "weak_runtime_grade"
    assert row["next_action"].startswith("repair source/runtime")
    assert payload["summary"]["weak_runtime_grade_icaos"] == ["KBKF"]


def test_tail_drilldown_keeps_clear_to_watch_city_visible(tmp_path: Path) -> None:
    clearance = tmp_path / "clearance.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(progress, {"rows": [{"icao": "KBKF", "repair_lane": "advisory_conflict_validation", "repair_status": "repair_ready_to_clear_to_watch", "consecutive_pass": 6, "required_clean_samples": 6}]})
    write_json(clearance, {"rows": [{"icao": "KBKF", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(source_response_json=e, worklist_json=e, progress_json=progress, clearance_json=clearance, city_board_json=e)

    row = payload["rows"][0]
    assert row["root_cause"] == "monitor"
    assert row["next_action"] == "remove from repair queue after one more board refresh; keep watch/shadow only"
    assert row["effective_clearance_verdict"] == "clear_to_watch"
    assert payload["summary"]["clear_to_watch_icaos"] == ["KBKF"]


def test_tail_drilldown_drops_ready_to_clear_rows_from_priority_frontier(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "repair_ready_to_clear_to_watch",
                    "consecutive_pass": 6,
                    "required_clean_samples": 6,
                },
                {
                    "icao": "EGLC",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "collecting_clean_samples",
                    "consecutive_pass": 2,
                    "required_clean_samples": 6,
                },
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {"icao": "KBKF", "repair_lane": "advisory_conflict_validation"},
                {"icao": "EGLC", "repair_lane": "advisory_conflict_validation"},
            ]
        },
    )

    payload = build_payload(source_response_json=e, worklist_json=worklist, progress_json=progress, clearance_json=e, city_board_json=e)

    assert payload["summary"]["priority_frontier_icaos"] == ["EGLC"]


def test_tail_drilldown_skips_persisted_monitor_only_clear_rows(tmp_path: Path) -> None:
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(clearance, {"rows": [{"icao": "OLD1", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=e,
        worklist_json=e,
        progress_json=e,
        clearance_json=clearance,
        city_board_json=e,
    )

    assert payload["rows"] == []
    assert payload["summary"]["clear_to_watch_icaos"] == []


def test_tail_drilldown_ignores_stale_progress_and_clearance_rows_missing_from_current_nonempty_worklist(tmp_path: Path) -> None:
    progress = tmp_path / "progress.json"
    clearance = tmp_path / "clearance.json"
    worklist = tmp_path / "worklist.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "VILK",
                    "repair_lane": "closeout_evidence_only",
                    "repair_status": "evidence_ready_for_review",
                    "consecutive_pass": 1,
                    "required_clean_samples": 1,
                    "runtime_source_grade": "B",
                    "fastest_obs_age_min": 5,
                }
            ]
        },
    )
    write_json(clearance, {"rows": [{"icao": "VILK", "clearance_verdict": "clear_to_watch_with_evidence_note"}]})
    write_json(worklist, {"rows": [{"icao": "KBKF", "repair_lane": "advisory_conflict_validation"}]})

    payload = build_payload(
        source_response_json=e,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=clearance,
        city_board_json=e,
    )

    assert all(row["icao"] != "VILK" for row in payload["rows"])
    assert payload["summary"]["clear_to_watch_icaos"] == []


def test_tail_drilldown_does_not_treat_historical_clearance_as_current_clear_when_runtime_tail_returns(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    clearance = tmp_path / "clearance.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "issues": "obs_signal_stale_over_25m|weak_source_grade_D_live_block|source_conflict",
                    "source_flags": "stale_metar|metar_duplicate",
                }
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_lane": "stale_actual_repair",
                    "runtime_source_grade": "D",
                    "fastest_obs_age_min": 31,
                }
            ]
        },
    )
    write_json(clearance, {"rows": [{"icao": "FACT", "clearance_verdict": "clear_to_watch"}]})

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=e,
        clearance_json=clearance,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "actual_stream_stale"
    assert row["effective_clearance_verdict"] is None
    assert payload["summary"]["clear_to_watch_icaos"] == []
    assert payload["summary"]["by_clearance_verdict"] == {"none": 1}


def test_tail_drilldown_surfaces_hard_advisory_conflict(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(source, {"rows": [{"icao": "RPLL", "issues": "source_conflict|preview_blocked"}]})
    write_json(worklist, {"rows": [{"icao": "RPLL", "repair_lane": "advisory_conflict_validation", "runtime_source_grade": "C"}]})
    write_json(
        progress,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "repair_lane": "advisory_conflict_validation",
                    "repair_status": "still_blocked",
                    "sample_blockers": ["hard_conflict_not_advisory"],
                    "consecutive_pass": 0,
                    "required_clean_samples": 6,
                }
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    row = payload["rows"][0]
    assert row["root_cause"] == "hard_advisory_conflict"
    assert row["next_action"].startswith("resolve hard source conflict")
    assert payload["summary"]["hard_advisory_conflict_icaos"] == ["RPLL"]


def test_tail_drilldown_builds_priority_frontier_in_cause_order(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    worklist = tmp_path / "worklist.json"
    progress = tmp_path / "progress.json"
    e = empty(tmp_path / "empty.json")
    write_json(
        source,
        {
            "rows": [
                {"icao": "WMKK", "issues": "source_conflict|preview_blocked"},
                {"icao": "KMIA", "issues": "preview_blocked"},
                {"icao": "CYYZ", "issues": "weak_source_grade_D_live_block|preview_blocked"},
            ]
        },
    )
    write_json(
        worklist,
        {
            "rows": [
                {"icao": "WMKK", "repair_lane": "weak_runtime_source_repair", "runtime_source_grade": "C"},
                {"icao": "KMIA", "repair_lane": "advisory_conflict_validation", "runtime_source_grade": "D"},
                {"icao": "CYYZ", "repair_lane": "weak_runtime_source_repair", "runtime_source_grade": "D"},
            ]
        },
    )
    write_json(
        progress,
        {
            "rows": [
                {"icao": "WMKK", "repair_lane": "weak_runtime_source_repair", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3, "sample_runtime_grade": "C"},
                {"icao": "KMIA", "repair_lane": "advisory_conflict_validation", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 6, "sample_runtime_grade": "C"},
                {"icao": "CYYZ", "repair_lane": "weak_runtime_source_repair", "repair_status": "still_blocked", "consecutive_pass": 0, "required_clean_samples": 3, "sample_runtime_grade": "D"},
            ]
        },
    )

    payload = build_payload(
        source_response_json=source,
        worklist_json=worklist,
        progress_json=progress,
        clearance_json=e,
        city_board_json=e,
    )

    summary = payload["summary"]
    assert summary["priority_root_causes"] == [
        "runtime_source_conflict",
        "advisory_validation",
        "weak_runtime_grade",
    ]
    assert summary["priority_frontier_icaos"] == ["WMKK", "KMIA", "CYYZ"]
    assert summary["next_action"] == (
        "prioritize active runtime repair frontier: WMKK, KMIA, CYYZ "
        "(runtime_source_conflict, advisory_validation, weak_runtime_grade)"
    )
