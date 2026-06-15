import json
from pathlib import Path

from scripts import weather_brain_telegram_gate_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    preflip=None,
    watcher=None,
    brain=None,
    confidence=None,
    temp=None,
    heating=None,
    prob=None,
    probability_repair=None,
) -> dict:
    preflip_p = tmp_path / "preflip.json"
    watcher_p = tmp_path / "watcher.json"
    brain_p = tmp_path / "brain.json"
    confidence_p = tmp_path / "confidence.json"
    temp_p = tmp_path / "temp.json"
    heating_p = tmp_path / "heating.json"
    prob_p = tmp_path / "prob.json"
    probability_repair_p = tmp_path / "probability_repair.json"
    write_json(preflip_p, {"rows": preflip or []})
    write_json(watcher_p, {"rows": watcher or []})
    write_json(brain_p, {"rows": brain or []})
    write_json(confidence_p, {"rows": confidence or []})
    write_json(temp_p, {"rows": temp or []})
    write_json(heating_p, {"rows": heating or []})
    write_json(prob_p, {"rows": prob or []})
    write_json(probability_repair_p, {"rows": probability_repair or []})
    return audit.build_payload(
        preflip_json=preflip_p,
        watcher_json=watcher_p,
        brain_json=brain_p,
        core_confidence_json=confidence_p,
        temperature_json=temp_p,
        heating_json=heating_p,
        probability_json=prob_p,
        probability_repair_json=probability_repair_p,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def test_gate_audit_flags_telegram_candidate_when_core_is_late(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "UUWW",
                "city": "Moscow",
                "local_date": "2026-06-05",
                "telegram_alert_candidate": True,
                "alert_status": "bucket_hold_strong",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "brain_verdict": "brain_late_context",
                "heating_path": "peak_locked",
                "temperature_phase": "afternoon_build",
                "market_comparison": {"candidate_market_yes_price": 0.445},
            }
        ],
        brain=[{"icao": "UUWW", "brain_verdict": "brain_late_context", "core_confidence": "core_blocked_late"}],
        confidence=[{"icao": "UUWW", "core_confidence": "core_blocked_late"}],
        prob=[{"icao": "UUWW", "bucket_posture": "weather_context_only"}],
    )

    row = payload["rows"][0]
    codes = {issue["issue_code"] for issue in row["issues"]}
    assert row["severity"] == "P0"
    assert "telegram_allowed_core_not_ready" in codes
    assert "telegram_allowed_late_brain_context" in codes
    assert payload["summary"]["active_p0"] == 1
    assert payload["summary"]["p0_icaos"] == ["UUWW"]


def test_gate_audit_keeps_clean_active_bucket_hold_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-06-05",
                "telegram_alert_candidate": True,
                "alert_status": "bucket_hold_strong",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "heating_path": "peak_locked",
                "temperature_phase": "afternoon_build",
                "market_comparison": {"candidate_market_yes_price": 0.285},
            }
        ],
        brain=[
            {
                "icao": "LTFM",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "core_confidence": "core_bucket_hold_watch",
            }
        ],
        confidence=[{"icao": "LTFM", "core_confidence": "core_bucket_hold_watch"}],
        prob=[{"icao": "LTFM", "bucket_posture": "bucket_hold_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["issues"] == []
    assert payload["summary"]["active_p0"] == 0
    assert payload["summary"]["telegram_candidates"] == 1


def test_gate_audit_flags_entry_window_watch_as_review_only_not_telegram_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "KATL",
                "city": "Atlanta",
                "local_date": "2026-06-06",
                "telegram_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_entry_window_watch",
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {"candidate_market_yes_price": 0.21},
            }
        ],
        brain=[{"icao": "KATL", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_watch"}],
        confidence=[{"icao": "KATL", "core_confidence": "core_confidence_watch"}],
        prob=[{"icao": "KATL", "bucket_posture": "neighbor_watch"}],
    )

    row = payload["rows"][0]
    codes = {issue["issue_code"] for issue in row["issues"]}
    assert row["severity"] == "P0"
    assert "telegram_allowed_review_only_gate" in codes


def test_gate_audit_flags_sent_inactive_signal_state(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "WMKK",
                "telegram_alert_candidate": False,
                "alert_status": "bucket_hold_strong",
                "signal_state": {"status": "cancelled", "reasons": ["market_already_moved"]},
                "strategy_core_gate": "weather_only_watch",
                "market_comparison": {"candidate_market_yes_price": 0.98},
            }
        ],
        watcher=[{"icao": "WMKK", "telegram_notification": {"ok": True, "status": "sent"}}],
    )

    row = payload["rows"][0]
    codes = {issue["issue_code"] for issue in row["issues"]}
    assert row["severity"] == "P0"
    assert "telegram_allowed_inactive_signal_state" in codes
    assert "telegram_allowed_without_strategy_core_ready" in codes


def test_gate_audit_marks_after_fact_market_move_as_not_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-13",
                "telegram_alert_candidate": False,
                "review_alert_candidate": False,
                "alert_status": "bucket_hold_strong",
                "entry_timing_state": "late_hold",
                "signal_state": {"status": "cancelled", "reasons": ["market_already_moved"]},
                "strategy_core_gate": "weather_only_watch",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "market_comparison": {"candidate_market_yes_price": 0.9975},
            }
        ],
        brain=[
            {
                "icao": "SBGR",
                "brain_verdict": "brain_bucket_hold_market_catchup",
                "core_confidence": "core_bucket_hold_watch",
            }
        ],
        confidence=[{"icao": "SBGR", "core_confidence": "core_bucket_hold_watch"}],
        prob=[{"icao": "SBGR", "bucket_posture": "bucket_hold_watch"}],
    )

    row = payload["rows"][0]
    assert row["model_quality_only"] is False


def test_gate_audit_marks_source_repair_missing_bucket_row_as_not_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-05",
                "telegram_alert_candidate": False,
                "review_alert_candidate": False,
                "alert_status": "observe_only",
                "entry_timing_state": "watch_only",
                "signal_state": {"status": "cancelled", "reasons": ["missing_primary_bucket"]},
                "strategy_core_gate": "weather_only_watch",
                "strategy_core_blockers": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
                "brain_verdict": "brain_missing_bucket",
                "candidate_next_bucket": None,
                "market_comparison": {"candidate_market_yes_price": None},
            }
        ],
        brain=[
            {
                "icao": "SBGR",
                "brain_verdict": "brain_missing_bucket",
                "core_confidence": "core_blocked_source",
                "source_trust": "source_repair_required",
            }
        ],
        confidence=[{"icao": "SBGR", "core_confidence": "core_blocked_source"}],
        prob=[{"icao": "SBGR", "bucket_posture": "probability_missing"}],
    )

    row = payload["rows"][0]
    assert row["model_quality_only"] is False


def test_gate_audit_allows_early_upper_no_low_core_bridge_when_strategy_is_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-07",
                "telegram_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "strategy_core_reasons": [
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.004:0.244",
                ],
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {"candidate_market_yes_price": 0.004},
            }
        ],
        brain=[{"icao": "SBGR", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_low"}],
        confidence=[{"icao": "SBGR", "core_confidence": "core_confidence_low"}],
        prob=[{"icao": "SBGR", "bucket_posture": "neighbor_watch"}],
    )

    row = payload["rows"][0]
    codes = {issue["issue_code"] for issue in row["issues"]}
    assert row["severity"] == "clean"
    assert "telegram_allowed_core_not_ready" not in codes


def test_gate_audit_allows_fragile_low_core_bridge_as_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-07",
                "telegram_alert_candidate": False,
                "review_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "strategy_core_reasons": [
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.004:0.244",
                ],
                "weather_trust_verdict": "fragile_heating_path_weather_risk",
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {"candidate_market_yes_price": 0.004},
            }
        ],
        brain=[{"icao": "SBGR", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_low"}],
        confidence=[{"icao": "SBGR", "core_confidence": "core_confidence_low"}],
        prob=[{"icao": "SBGR", "bucket_posture": "neighbor_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["issues"] == []


def test_gate_audit_allows_soft_upper_no_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-07",
                "telegram_alert_candidate": False,
                "review_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "strategy_core_reasons": [
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.032:0.244",
                ],
                "weather_trust_verdict": "supports_early_heating_path",
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {"candidate_market_yes_price": 0.032},
            }
        ],
        brain=[{"icao": "SBGR", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_low"}],
        confidence=[{"icao": "SBGR", "core_confidence": "core_confidence_low"}],
        prob=[{"icao": "SBGR", "bucket_posture": "neighbor_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["issues"] == []


def test_gate_audit_allows_ultra_cheap_bridge_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "SBGR",
                "city": "Sao Paulo",
                "local_date": "2026-06-07",
                "telegram_alert_candidate": False,
                "review_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "strategy_core_reasons": [
                    "strategy_gate:weather_brain_runner_supported",
                    "aligned_upper_no_low_core_bridge:0.004:0.244",
                ],
                "weather_trust_verdict": "supports_early_heating_path",
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {"candidate_market_yes_price": 0.004},
            }
        ],
        brain=[{"icao": "SBGR", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_low"}],
        confidence=[{"icao": "SBGR", "core_confidence": "core_confidence_low"}],
        prob=[{"icao": "SBGR", "bucket_posture": "neighbor_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["issues"] == []


def test_gate_audit_allows_core_market_unconfirmed_as_review_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "EFHK",
                "city": "Helsinki",
                "local_date": "2026-06-08",
                "telegram_alert_candidate": False,
                "review_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "brain_verdict": "brain_uncertain",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {
                    "candidate_market_yes_price": 0.0015,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
            }
        ],
        brain=[{"icao": "EFHK", "brain_verdict": "brain_uncertain", "core_confidence": "core_confidence_low"}],
        confidence=[{"icao": "EFHK", "core_confidence": "core_confidence_low"}],
        prob=[{"icao": "EFHK", "bucket_posture": "best_bucket_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["issues"] == []


def test_gate_audit_flags_telegram_probability_overconfidence_segment(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-06-08",
                "telegram_alert_candidate": True,
                "alert_status": "pre_flip_strong",
                "entry_timing_state": "entry_window",
                "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
                "strategy_core_gate": "strategy_core_ready",
                "brain_verdict": "brain_primary_bucket_focus",
                "heating_path": "accelerating",
                "temperature_phase": "morning_build",
                "market_comparison": {
                    "candidate_market_yes_price": 0.22,
                    "candidate_core_probability": 0.64,
                },
            }
        ],
        brain=[{"icao": "LTFM", "brain_verdict": "brain_primary_bucket_focus", "core_confidence": "core_confidence_ready"}],
        confidence=[{"icao": "LTFM", "core_confidence": "core_confidence_ready"}],
        prob=[{"icao": "LTFM", "bucket_posture": "best_bucket_watch"}],
        probability_repair=[
            {
                "segment": "probability_bin",
                "segment_value": "60-69",
                "repair_action": "strong_overconfidence_repair",
                "shadow_probability_cap": 45,
            }
        ],
    )

    row = payload["rows"][0]
    codes = {issue["issue_code"] for issue in row["issues"]}
    assert row["severity"] == "P1"
    assert "telegram_probability_overconfidence_segment" in codes
    assert payload["summary"]["by_issue"]["telegram_probability_overconfidence_segment"] == 1
