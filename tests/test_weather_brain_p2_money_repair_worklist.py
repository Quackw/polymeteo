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
    weather_rows: list[dict] | None = None,
) -> dict:
    gap = tmp_path / "gap.json"
    preflip = tmp_path / "preflip.json"
    city_timing = tmp_path / "city_timing.json"
    core = tmp_path / "core.json"
    heating = tmp_path / "heating.json"
    weather = tmp_path / "weather.json"
    write_json(gap, {"rows": gap_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    write_json(city_timing, {"rows": city_timing_rows or []})
    write_json(core, {"rows": []})
    write_json(heating, {"rows": []})
    write_json(weather, {"rows": weather_rows or []})
    return board.build_payload(
        gap_json=gap,
        preflip_json=preflip,
        city_timing_json=city_timing,
        core_market_json=core,
        heating_json=heating,
        weather_json=weather,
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
    )

    row = payload["rows"][0]
    assert row["lead_gap"] == "runner_up_too_close"
    assert row["current_repair"] == "validate_source_advisory_against_next_truth"
    assert row["next_action"] == "tighten_primary_vs_runner_weather_separation"
    assert row["brain_verdict"] == "brain_uncertain"
    assert row["bucket_risk"] == "broad_bucket_risk"
    assert row["surface_concentration"] == "surface_neighbor_blur"
    assert row["surface_width"] == 5
    assert row["surface_runner_gap"] == 0.040845
    assert "tighten_primary_vs_runner_weather_separation" in row["repair_actions"]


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
