from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_p2_money_repair_worklist as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    gap_rows: list[dict],
    preflip_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
    core_rows: list[dict] | None = None,
    weather_rows: list[dict] | None = None,
    quality_rows: list[dict] | None = None,
    historical_rows: list[dict] | None = None,
) -> dict:
    gap = tmp_path / "gap.json"
    preflip = tmp_path / "preflip.json"
    city_timing = tmp_path / "city_timing.json"
    core = tmp_path / "core.json"
    heating = tmp_path / "heating.json"
    weather = tmp_path / "weather.json"
    quality = tmp_path / "quality.json"
    historical = tmp_path / "historical.json"
    write_json(gap, {"rows": gap_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    write_json(city_timing, {"rows": city_timing_rows or []})
    write_json(core, {"rows": core_rows or []})
    write_json(heating, {"rows": []})
    write_json(weather, {"rows": weather_rows or []})
    write_json(quality, {"rows": quality_rows or []})
    write_json(historical, {"rows": historical_rows or []})
    return board.build_payload(
        gap_json=gap,
        preflip_json=preflip,
        city_timing_json=city_timing,
        core_market_json=core,
        heating_json=heating,
        weather_json=weather,
        quality_json=quality,
        historical_prior_json=historical,
        generated_at_utc="2026-06-08T05:00:00+00:00",
    )


def gap_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "priority": "P2",
        "score": 35,
        "gaps": ["pending_truth", "runner_up_too_close", "surface_too_broad", "weather_variables_disagree_with_heating"],
        "repair": "separate_weather_variables_from_neighbor_surface",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "alert_status": "pre_flip_strong",
        "review_alert_candidate": True,
        "entry_timing_state": "entry_window",
        "strategy_core_gate": "strategy_entry_window_watch",
        "candidate_next_bucket": 23,
        "market_comparison": {"candidate_core_probability": 0.19, "candidate_market_yes_price": 0.001},
    }
    row.update(overrides)
    return row


def test_worklist_ranks_review_candidate_actionable_p2_first(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(),
            gap_row(icao="CYYZ", score=25, gaps=["pending_truth"], repair="wait_for_truth_before_scoring"),
        ],
        preflip_rows=[preflip_row()],
    )

    summary = payload["summary"]
    row = payload["rows"][0]
    assert summary["rows"] == 1
    assert summary["top_icaos"] == ["LLBG"]
    assert row["lead_gap"] == "runner_up_too_close"
    assert row["next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert "directionally right but bucket-specific weak" in row["what_it_means_for_head"]
    assert "primary vs runner separation" in row["closure_criterion"]
    assert "probability surface" in row["closure_criterion"]


def test_worklist_keeps_trace_missing_as_actionable_gap(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="KAUS",
                score=25,
                gaps=["pending_truth", "temperature_trace_missing"],
                repair="restore_temperature_trace_before_bucket_judgment",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "temperature_trace_missing"
    assert row["next_action"] == "restore_temperature_trace_before_bucket_judgment"
    assert "lacks recent temperature trace" in row["what_it_means_for_head"]
    assert "recent temperature trace exists" in row["closure_criterion"]


def test_worklist_carries_weather_variable_repair_explanation(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="LEMD",
                gaps=["pending_truth", "weather_variables_disagree_with_heating"],
                repair="repair_weather_variable_weighting_or_heating_path",
            )
        ],
        preflip_rows=[preflip_row(icao="LEMD")],
        weather_rows=[
            {
                "icao": "LEMD",
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "weather_impact": "weather_neutral_or_mixed",
                "weather_impact_score": -0.5,
                "cloud_signal": "cloud_suppression",
                "cloud_reason": "broken cloud cap",
                "moisture_signal": "neutral_moisture",
                "moisture_reason": "dewpoint spread neutral",
                "wind_signal": "calm_heating_support",
                "wind_reason": "light wind supports heating",
                "precip_signal": "no_precip_signal",
                "precip_reason": "no precip token in observed weather",
                "weather_source": "hourly_archive",
                "metar_age_min": 18,
                "source_quality_grade": "D",
                "source_quality_reason": "quality grade degraded: airport METAR is stale",
                "source_conflict_flags": ["nowcast_conflict", "taf_conflict"],
                "stale_flags": ["stale_metar"],
                "observation_trust_score": 0.42,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "weather_variables_disagree_with_heating"
    assert row["weather_impact"] == "weather_neutral_or_mixed"
    assert row["weather_impact_score"] == -0.5
    assert row["cloud_signal"] == "cloud_suppression"
    assert row["cloud_reason"] == "broken cloud cap"
    assert row["wind_signal"] == "calm_heating_support"
    assert row["weather_source"] == "hourly_archive"
    assert row["source_quality_grade"] == "D"
    assert row["source_conflict_flags"] == ["nowcast_conflict", "taf_conflict"]
    assert row["stale_flags"] == ["stale_metar"]
    assert row["observation_trust_score"] == 0.42


def test_worklist_carries_surface_repair_context_from_gap_board(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="LTFM",
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
                repair=None,
                primary_repair="validate_source_advisory_against_next_truth",
                repair_actions=[
                    "keep_neighbor_bucket_watch_and_explain_risk",
                    "tighten_primary_vs_runner_weather_separation",
                    "validate_source_advisory_against_next_truth",
                ],
                brain_verdict="brain_uncertain",
                bucket_risk="broad_bucket_risk",
                surface_concentration="surface_neighbor_blur",
                surface_width=5,
                surface_runner_gap=0.040845,
            )
        ],
        preflip_rows=[preflip_row(icao="LTFM", review_alert_candidate=False)],
        historical_rows=[
            {
                "icao": "LTFM",
                "prior_verdict": "station_directional_context",
                "source_scope": "station_season",
                "sample_n": 129,
                "primary_bucket_rate": 0.0465,
                "neighbor_bucket_rate": 0.2171,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "runner_up_too_close"
    assert row["current_repair"] == "validate_source_advisory_against_next_truth"
    assert row["next_action"] == (
        "validate_source_advisory_against_next_truth; then tighten_primary_vs_runner_weather_separation"
    )
    assert row["brain_verdict"] == "brain_uncertain"
    assert row["bucket_risk"] == "broad_bucket_risk"
    assert row["surface_concentration"] == "surface_neighbor_blur"
    assert row["surface_width"] == 5
    assert row["surface_runner_gap"] == 0.040845
    assert "tighten_primary_vs_runner_weather_separation" in row["repair_actions"]
    assert "validate_source_advisory_against_next_truth" in row["repair_actions"]
    assert "current runner_gap=0.041" in row["closure_criterion"]
    assert "surface_width=5" in row["closure_criterion"]
    assert "surface=surface_neighbor_blur" in row["closure_criterion"]
    assert "station_primary_bucket_rate=0.046" in row["closure_criterion"]
    assert "station_neighbor_bucket_rate=0.217" in row["closure_criterion"]
    assert "close runner gap when runner_gap >= 0.10" in row["closure_criterion"]
    assert "close surface gap when surface_width <= 3/concentrated" in row["closure_criterion"]


def test_worklist_carries_candidate_selection_repair_context_from_quality_board(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="RJTT",
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
                primary_repair="validate_source_advisory_against_next_truth",
                surface_concentration="surface_neighbor_blur",
                surface_width=5,
                surface_runner_gap=0.064288,
            )
        ],
        preflip_rows=[preflip_row(icao="RJTT", review_alert_candidate=False)],
        quality_rows=[
            {
                "icao": "RJTT",
                "candidate_selection_repair_class": "primary_vs_runner_candidate_mismatch",
                "candidate_selection_repair_action": "tighten_primary_vs_runner_weather_separation",
                "candidate_selection_closure_criterion": (
                    "primary vs runner separation is wide enough for bucket-specific confidence, "
                    "or the row remains review-only"
                ),
                "operator_decision_basis": (
                    "strict review waits until primary-vs-runner candidate selection is resolved"
                ),
            }
        ],
        historical_rows=[
            {
                "icao": "RJTT",
                "prior_verdict": "station_directional_context",
                "source_scope": "station_season",
                "sample_n": 69,
                "primary_bucket_rate": 0.31,
                "neighbor_bucket_rate": 0.2409,
            }
        ],
    )

    summary = payload["summary"]
    row = payload["rows"][0]
    assert summary["candidate_selection_repair_rows"] == 1
    assert summary["candidate_selection_repair_icaos"] == ["RJTT"]
    assert summary["candidate_selection_repair_classes"] == {"primary_vs_runner_candidate_mismatch": 1}
    assert summary["candidate_selection_repair_actions"] == {
        "tighten_primary_vs_runner_weather_separation": 1
    }
    assert summary["by_operator_repair_track"] == {"candidate_selection": 1}
    assert row["operator_repair_track"] == "candidate_selection"
    assert row["gap_board_next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert row["next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert row["candidate_selection_repair_class"] == "primary_vs_runner_candidate_mismatch"
    assert row["candidate_selection_repair_action"] == "tighten_primary_vs_runner_weather_separation"
    assert "bucket-specific confidence" in row["candidate_selection_closure_criterion"]
    assert "current runner_gap=0.064" in row["candidate_selection_closure_criterion"]
    assert "surface_width=5" in row["candidate_selection_closure_criterion"]
    assert "station_neighbor_bucket_rate=0.241" in row["candidate_selection_closure_criterion"]
    assert "close runner gap when runner_gap >= 0.10" in row["candidate_selection_closure_criterion"]
    assert "close surface gap when surface_width <= 3/concentrated" in row["candidate_selection_closure_criterion"]
    assert "primary-vs-runner candidate selection" in row["candidate_selection_decision_basis"]
    assert row["station_prior_verdict"] == "station_directional_context"
    assert row["station_neighbor_bucket_rate"] == 0.2409


def test_candidate_selection_repair_overrides_surface_gap_as_operator_next_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="RPLL",
                gaps=["pending_truth", "surface_too_broad"],
                primary_repair="validate_source_advisory_against_next_truth",
            )
        ],
        quality_rows=[
            {
                "icao": "RPLL",
                "candidate_selection_repair_class": "primary_vs_runner_candidate_mismatch",
                "candidate_selection_repair_action": "tighten_primary_vs_runner_weather_separation",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "surface_too_broad"
    assert row["gap_board_next_action"] == "separate_or_concentrate_probability_surface"
    assert row["operator_repair_track"] == "candidate_selection"
    assert row["next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert payload["summary"]["by_next_action"] == {"tighten_primary_vs_runner_weather_separation": 1}
    assert payload["summary"]["by_operator_repair_track"] == {"candidate_selection": 1}


def test_current_candidate_bucket_mismatch_from_quality_board_overrides_p2_gap_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="OPKC",
                gaps=[
                    "pending_truth",
                    "runner_up_too_close",
                    "surface_too_broad",
                    "weather_variables_disagree_with_heating",
                ],
                surface_concentration="surface_neighbor_blur",
                surface_width=6,
                surface_runner_gap=0.026777,
            )
        ],
        preflip_rows=[preflip_row(icao="OPKC", review_alert_candidate=True)],
        quality_rows=[
            {
                "icao": "OPKC",
                "go_no_go_blocker_class": "candidate_bucket_mismatch_current",
                "go_no_go_blocker_scope": "current",
                "timing_allowed_failure_class": "candidate_bucket_mismatch",
                "timing_allowed_core_repair_class": "repair_bucket_alignment_before_core_confirmation",
                "timing_allowed_next_repair": (
                    "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
                ),
                "operator_decision_basis": (
                    "strategy_not_selected_by_current_candidate; strict review waits until strategy bucket "
                    "and current runner candidate bucket align"
                ),
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "runner_up_too_close"
    assert row["gap_board_next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert row["operator_repair_track"] == "candidate_selection"
    assert row["candidate_selection_repair_class"] == "candidate_bucket_mismatch_current"
    assert row["candidate_selection_repair_action"] == (
        "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
    )
    assert row["next_action"] == "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review"
    assert payload["summary"]["candidate_selection_repair_classes"] == {"candidate_bucket_mismatch_current": 1}
    assert payload["summary"]["by_operator_repair_track"] == {"candidate_selection": 1}


def test_source_validation_is_not_hidden_by_surface_gap_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="LEMD",
                score=35,
                gaps=["pending_truth", "surface_too_broad"],
                repair=None,
                primary_repair="validate_source_advisory_against_next_truth",
                repair_actions=[
                    "improve_surface_concentration_or_keep_uncertain",
                    "validate_source_advisory_against_next_truth",
                    "wait_for_truth_before_scoring",
                ],
                surface_concentration="surface_broad",
                surface_width=5,
                surface_runner_gap=0.109057,
            )
        ],
        preflip_rows=[preflip_row(icao="LEMD", review_alert_candidate=True)],
        weather_rows=[
            {
                "icao": "LEMD",
                "source_quality_grade": "C",
                "source_quality_reason": "quality grade degraded: key source fields are missing or parse failed",
                "source_conflict_flags": ["consensus_sparse_support"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "surface_too_broad"
    assert row["current_repair"] == "validate_source_advisory_against_next_truth"
    assert row["gap_board_next_action"] == (
        "validate_source_advisory_against_next_truth; then separate_or_concentrate_probability_surface"
    )
    assert row["next_action"] == (
        "validate_source_advisory_against_next_truth; then separate_or_concentrate_probability_surface"
    )
    assert row["source_quality_grade"] == "C"
    assert row["source_conflict_flags"] == ["consensus_sparse_support"]
    assert "current runner_gap=0.109" in row["closure_criterion"]
    assert "close surface gap when surface_width <= 3/concentrated" in row["closure_criterion"]
    assert "runner_gap is context only" in row["closure_criterion"]
    assert payload["summary"]["top_next_action"] == (
        "validate_source_advisory_against_next_truth; then separate_or_concentrate_probability_surface"
    )


def test_worklist_matches_core_market_to_candidate_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="NZWN",
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
                surface_concentration="surface_neighbor_blur",
                surface_width=5,
                surface_runner_gap=0.065253,
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="NZWN",
                candidate_next_bucket=13,
                primary_bucket=12,
                market_comparison={
                    "candidate_core_probability": 0.233491,
                    "candidate_market_yes_price": 0.545,
                    "candidate_market_verdict": "core_probability_too_low",
                },
            )
        ],
        core_rows=[
            {
                "icao": "NZWN",
                "bucket": 12,
                "target": "best",
                "market_verdict": "core_market_edge_strong_watch",
                "core_probability": 0.340773,
                "market_yes_price": 0.155,
            },
            {
                "icao": "NZWN",
                "bucket": 13,
                "target": "probability_surface",
                "market_verdict": "core_probability_too_low",
                "core_probability": 0.233491,
                "market_yes_price": 0.545,
            },
            {
                "icao": "NZWN",
                "bucket": 11,
                "target": "next",
                "market_verdict": "core_market_edge_unconfirmed",
                "core_probability": 0.27552,
                "market_yes_price": 0.001,
            },
        ],
    )

    row = payload["rows"][0]
    assert row["candidate_bucket"] == 13
    assert row["candidate_core_probability"] == 0.233491
    assert row["candidate_market_yes_price"] == 0.545
    assert row["core_market_bucket"] == 13
    assert row["core_market_target"] == "probability_surface"
    assert row["core_market_verdict"] == "core_probability_too_low"
    assert row["core_market_core_probability"] == 0.233491
    assert row["core_market_yes_price"] == 0.545


def test_worklist_uses_city_timing_when_preflip_timing_is_stale(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="UUWW",
                score=35,
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
                primary_repair="validate_source_advisory_against_next_truth",
                surface_concentration="surface_neighbor_blur",
                surface_width=5,
                surface_runner_gap=0.065253,
            )
        ],
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                alert_status="pre_flip_strong",
                review_alert_candidate=True,
                entry_timing_state="entry_window",
            )
        ],
        city_timing_rows=[
            {
                "icao": "UUWW",
                "entry_timing_state": "too_early_preheat",
                "timing_status": "preheat_watch_only",
                "recommended_action": "paper_watch_only_preheat",
                "tg_timing_allowed": False,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["preflip_entry_timing_state"] == "entry_window"
    assert row["entry_timing_state"] == "too_early_preheat"
    assert row["city_timing_status"] == "preheat_watch_only"
    assert row["city_timing_tg_allowed"] is False
    assert row["city_timing_recommended_action"] == "paper_watch_only_preheat"
    assert row["repair_rank_score"] == 72
    assert row["operator_timing_state"] == "wait_for_timing_window"
    assert row["operator_timing_wait_reason"] == "paper_watch_only_preheat"
    assert row["next_action"].startswith("paper_watch_only_preheat; then ")


def test_worklist_ranks_entry_window_repairs_before_preheat_wait_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        gap_rows=[
            gap_row(
                icao="RCSS",
                score=55,
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
            ),
            gap_row(
                icao="RPLL",
                score=35,
                gaps=["pending_truth", "runner_up_too_close", "surface_too_broad"],
            ),
        ],
        preflip_rows=[
            preflip_row(icao="RCSS", review_alert_candidate=True, entry_timing_state="entry_window"),
            preflip_row(icao="RPLL", review_alert_candidate=False, entry_timing_state="entry_window"),
        ],
        city_timing_rows=[
            {
                "icao": "RCSS",
                "entry_timing_state": "entry_window",
                "timing_status": "preheat_wait",
                "recommended_action": "wait_preheat",
                "tg_timing_allowed": False,
            },
            {
                "icao": "RPLL",
                "entry_timing_state": "entry_window",
                "timing_status": "entry_window",
                "recommended_action": "entry_window_open_if_core_ready",
                "tg_timing_allowed": True,
            },
        ],
    )

    assert payload["summary"]["top_icaos"][:2] == ["RPLL", "RCSS"]
    assert payload["summary"]["repair_ready_rows"] == 1
    assert payload["summary"]["repair_ready_icaos"] == ["RPLL"]
    assert payload["summary"]["timing_wait_rows"] == 1
    assert payload["summary"]["timing_wait_icaos"] == ["RCSS"]
    assert payload["summary"]["by_operator_timing_state"] == {
        "repair_ready": 1,
        "wait_for_timing_window": 1,
    }
    assert payload["rows"][0]["operator_timing_state"] == "repair_ready"
    assert payload["rows"][1]["operator_timing_state"] == "wait_for_timing_window"
    assert payload["rows"][1]["next_action"].startswith("wait_preheat; then ")
