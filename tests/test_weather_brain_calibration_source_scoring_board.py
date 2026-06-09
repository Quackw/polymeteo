from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_calibration_source_scoring_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "local_date": "2026-06-01",
        "audit_verdict": "wrong_bucket",
        "primary_bucket": 31,
        "truth_bucket": 29,
        "confidence": 82,
        "heating_path": "accelerating",
        "brain_verdict": "brain_uncertain",
        "snapshot_hour_utc": "2026-06-01T10:00:00+00:00",
    }
    row.update(overrides)
    return row


def source_response_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "source_grade": "D",
        "effective_brain_grade": "D",
        "source_conflict_class": "hard_source_conflict",
        "brain_gate_confidence_cap": 35,
        "fastest_obs_age_min": 7,
        "metar_age_min": 7,
        "fastest_obs_source": "metar",
        "runtime_cycle_status": "running",
        "canonical_present": True,
        "issues": "source_conflict|preview_blocked",
        "source_flags": "nowcast_conflict|stale_metar",
        "primary_observed_source": "metar",
    }
    row.update(overrides)
    return row


def source_conflict_row(**overrides: object) -> dict:
    row = {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "primary_observed_source": "metar",
        "backup_observed_sources": ["wu", "pws"],
        "source_role": "weather_fact_primary",
        "effective_brain_grade": "D",
        "conflict_class": "hard_source_conflict",
        "brain_gate_recommendation": "source_repair_required",
        "brain_gate_confidence_cap": 35,
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, truth_rows: list[dict], source_rows: list[dict]) -> dict:
    truth = tmp_path / "truth.json"
    decision = tmp_path / "decision.json"
    response = tmp_path / "response.json"
    conflict = tmp_path / "conflict.json"
    source_truth = tmp_path / "source_truth.json"
    settlement = tmp_path / "settlement.json"
    preflip = tmp_path / "preflip.json"
    tg = tmp_path / "tg.json"
    weather = tmp_path / "weather.json"
    heating = tmp_path / "heating.json"
    probability = tmp_path / "probability.json"
    write_json(truth, {"rows": truth_rows})
    write_json(decision, {"rows": []})
    write_json(response, {"rows": source_rows})
    write_json(
        conflict,
        {
            "rows": [
                source_conflict_row(
                    icao=row["icao"],
                    effective_brain_grade=row.get("effective_brain_grade", row.get("source_grade", "C")),
                    conflict_class=row.get("source_conflict_class", "no_source_conflict"),
                    brain_gate_recommendation=(
                        "source_repair_required"
                        if row.get("source_conflict_class") == "hard_source_conflict"
                        else "advisory_watch"
                    ),
                )
                for row in source_rows
            ]
        },
    )
    write_json(
        source_truth,
        {
            "summary": {"scored_rows": 0},
            "rows": [{"source_name": "metar", "scored_rows": 0, "usable_hit_rate": None, "mean_abs_bucket_error": None}],
        },
    )
    write_json(settlement, {"rows": [{"icao": "LLBG", "source_match_status": "match", "polymarket_resolution_family": "WU"}]})
    write_json(preflip, {"rows": [{"icao": "LLBG", "entry_timing_state": "entry_window"}]})
    write_json(tg, {"rows": [{"icao": "LLBG", "row_state": "review_only"}]})
    write_json(weather, {"rows": []})
    write_json(heating, {"rows": []})
    write_json(probability, {"summary": {"scored_observations": 0}, "rows": []})
    return board.build_payload(
        truth_json=truth,
        decision_json=decision,
        source_response_json=response,
        source_conflict_json=conflict,
        source_truth_json=source_truth,
        settlement_json=settlement,
        preflip_json=preflip,
        tg_blocker_json=tg,
        weather_variable_json=weather,
        heating_json=heating,
        probability_calibration_json=probability,
        generated_at_utc="2026-06-08T08:00:00+00:00",
    )


def test_calibration_metrics_capture_bias_and_error(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[
            truth_row(primary_bucket=31, truth_bucket=29, audit_verdict="wrong_bucket"),
            truth_row(primary_bucket=30, truth_bucket=29, audit_verdict="runner_up_hit", local_date="2026-06-02"),
            truth_row(primary_bucket=29, truth_bucket=29, audit_verdict="exact_hit", local_date="2026-06-03"),
        ],
        source_rows=[source_response_row()],
    )

    overall = payload["forecast_calibration_report"]["overall"]
    assert overall["rows"] == 3
    assert overall["mae"] == 1.0
    assert overall["bias"] == 1.0
    assert overall["overforecast_share"] == 0.6667
    assert overall["usable_hit_rate"] == 0.6667
    assert overall["quality"] == "bootstrap_only"


def test_fresh_source_can_still_be_blocked_by_reliability_conflict(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[truth_row()],
        source_rows=[source_response_row(fastest_obs_age_min=5, metar_age_min=5, source_grade="D")],
    )

    source = payload["source_scoring_table"][0]
    city = payload["city_trust_matrix"][0]
    assert source["freshest_age_min"] == 5
    assert source["operational_status"] == "blocked"
    assert city["telegram_candidate_risk"] == "high"
    assert city["candidate_safety_rule"] == "block candidate"


def test_conditional_source_with_bootstrap_calibration_stays_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        truth_rows=[truth_row(audit_verdict="exact_hit", primary_bucket=29, truth_bucket=29)],
        source_rows=[
            source_response_row(
                icao="CYYZ",
                source_grade="B",
                effective_brain_grade="B",
                source_conflict_class="no_source_conflict",
                issues="preview_blocked",
                source_flags="",
                fastest_obs_age_min=12,
            )
        ],
    )

    source = payload["source_scoring_table"][0]
    city = payload["city_trust_matrix"][0]
    assert source["operational_status"] in {"conditional", "experimental"}
    assert city["calibration_quality"] in {"bootstrap_only", "no_verified_rows"}
    assert "verified city/regime sample grows" in city["confidence_policy"]
    assert payload["core_forecast_logic_changed"] is False
    assert payload["trading_logic_changed"] is False


def test_rules_include_shadow_only_and_candidate_safety() -> None:
    payload = board.build_payload(generated_at_utc="2026-06-08T08:00:00+00:00")

    assert any("Do not change core forecast logic" in item for item in payload["rules"]["confidence_correction_rules"])
    assert any("Suppress Telegram" in item for item in payload["rules"]["candidate_safety_rules"])
    assert payload["safe_rollout_plan"][0]["phase"] == "shadow_only"
