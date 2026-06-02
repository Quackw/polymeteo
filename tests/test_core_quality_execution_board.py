from __future__ import annotations

import json
from pathlib import Path

from scripts import core_quality_execution_board as cqeb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_core_quality_board_tracks_plan_and_blocks_money_without_forward_clean(tmp_path: Path) -> None:
    pre = tmp_path / "pre.json"
    journal = tmp_path / "journal.json"
    calibration = tmp_path / "calibration.json"
    weather = tmp_path / "weather.json"
    errors = tmp_path / "errors.json"
    manual = tmp_path / "manual.json"
    action = tmp_path / "action.json"
    write_json(
        pre,
        {
            "summary": {"pre_helicopter_rehearsal_candidates": 2, "pre_helicopter_watch": 1},
            "rows": [
                {
                    "icao": "KMIA",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 90,
                    "current_price": 0.18,
                    "score": 103,
                    "priority": "urgent",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                },
                {
                    "icao": "KAUS",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 88,
                    "current_price": 0.06,
                    "score": 94,
                    "priority": "urgent",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                },
            ],
        },
    )
    write_json(journal, {"summary": {"forward_clean_evidence": 0, "pending_or_developing": 2}, "rows": []})
    write_json(calibration, {"summary": {"current_observations": 235, "scored_observations": 0, "high_probability_misses": 0}, "rows": []})
    write_json(weather, {"summary": {"insufficient_weather_icaos": ["KMIA"], "by_weather_trust_verdict": {"supports_early_heating_path": 1}}, "rows": []})
    write_json(
        errors,
        {
            "summary": {
                "by_severity": {"high": 3},
                "by_error_type": {"forward_core_false_positive": 2},
                "top_repair_tasks": [{"icao": "HKO", "error_type": "forward_core_false_positive", "severity": "high"}],
            },
            "rows": [],
        },
    )
    write_json(manual, {"summary": {"stake_ready_rows": 0, "review_only_rows": 1}, "rows": [{"icao": "NZWN"}]})
    write_json(action, {"summary": {"manual_package_review": 1}, "rows": []})

    payload = cqeb.build_payload(
        pre_helicopter_json=pre,
        pre_signal_journal_json=journal,
        probability_calibration_json=calibration,
        weather_variable_json=weather,
        core_error_json=errors,
        manual_package_json=manual,
        money_action_json=action,
        generated_at_utc="2026-06-02T18:00:00+00:00",
    )

    by_stage = {row["stage"]: row for row in payload["rows"]}
    assert by_stage["pre_signal_forward_quality"]["status"] == "current_rehearsal_watch"
    assert by_stage["pre_signal_forward_quality"]["top_items"][0]["icao"] == "KMIA"
    assert by_stage["probability_calibration"]["status"] == "accumulating_truth"
    assert by_stage["weather_variable_weighting"]["status"] == "weather_variables_incomplete"
    assert by_stage["manual_micro_package"]["status"] == "review_only_not_stake_ready"
    assert payload["summary"]["ready_for_manual_micro_review"] is False
    assert payload["summary"]["money_allowed_by_this_report"] is False


def test_core_quality_board_marks_manual_review_when_forward_clean_and_stake_ready(tmp_path: Path) -> None:
    pre = tmp_path / "pre.json"
    journal = tmp_path / "journal.json"
    calibration = tmp_path / "calibration.json"
    weather = tmp_path / "weather.json"
    errors = tmp_path / "errors.json"
    manual = tmp_path / "manual.json"
    action = tmp_path / "action.json"
    write_json(pre, {"summary": {"pre_helicopter_rehearsal_candidates": 0, "pre_helicopter_watch": 0}, "rows": []})
    write_json(journal, {"summary": {"forward_clean_evidence": 1, "pending_or_developing": 0}, "rows": []})
    write_json(calibration, {"summary": {"current_observations": 10, "scored_observations": 10, "high_probability_misses": 0}, "rows": []})
    write_json(weather, {"summary": {"insufficient_weather_icaos": [], "by_weather_trust_verdict": {}}, "rows": []})
    write_json(errors, {"summary": {"by_severity": {"high": 0}, "by_error_type": {}, "top_repair_tasks": []}, "rows": []})
    write_json(manual, {"summary": {"stake_ready_rows": 1, "review_only_rows": 0}, "rows": [{"icao": "NZWN"}]})
    write_json(action, {"summary": {"manual_package_review": 1}, "rows": []})

    payload = cqeb.build_payload(
        pre_helicopter_json=pre,
        pre_signal_journal_json=journal,
        probability_calibration_json=calibration,
        weather_variable_json=weather,
        core_error_json=errors,
        manual_package_json=manual,
        money_action_json=action,
    )

    by_stage = {row["stage"]: row for row in payload["rows"]}
    assert by_stage["pre_signal_forward_quality"]["status"] == "forward_clean_evidence_exists"
    assert by_stage["manual_micro_package"]["status"] == "manual_micro_review_ready"
    assert payload["summary"]["ready_for_manual_micro_review"] is True
    assert payload["summary"]["forward_clean_ready"] is True
