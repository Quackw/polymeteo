import json
from pathlib import Path

from scripts import weather_brain_signal_timing_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, preflip=None, gate=None, backtest=None, probability=None, heating=None, temperature=None) -> dict:
    preflip_p = tmp_path / "preflip.json"
    gate_p = tmp_path / "gate.json"
    backtest_p = tmp_path / "backtest.json"
    probability_p = tmp_path / "probability.json"
    heating_p = tmp_path / "heating.json"
    temperature_p = tmp_path / "temperature.json"
    write_json(preflip_p, {"rows": preflip or []})
    write_json(gate_p, {"rows": gate or []})
    write_json(backtest_p, {"summary": backtest or {}})
    write_json(probability_p, {"rows": probability or []})
    write_json(heating_p, {"rows": heating or []})
    write_json(temperature_p, {"rows": temperature or []})
    return audit.build_payload(
        preflip_json=preflip_p,
        gate_audit_json=gate_p,
        backtest_json=backtest_p,
        probability_json=probability_p,
        heating_json=heating_p,
        temperature_json=temperature_p,
        generated_at_utc="2026-06-05T10:00:00+00:00",
    )


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "LTFM",
        "city": "Istanbul",
        "local_date": "2026-06-05",
        "telegram_alert_candidate": True,
        "alert_status": "bucket_hold_strong",
        "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
        "brain_verdict": "brain_bucket_hold_market_catchup",
        "heating_path": "peak_locked",
        "temperature_phase": "afternoon_build",
        "market_comparison": {"candidate_market_yes_price": 0.285, "candidate_recent_lift_move": 0.15},
        "primary_bucket": 24,
        "candidate_next_bucket": 24,
    }
    row.update(overrides)
    return row


def test_timing_audit_marks_clean_live_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[preflip_row()],
        gate=[{"icao": "LTFM", "core_confidence": "core_bucket_hold_watch", "bucket_posture": "bucket_hold_watch"}],
        backtest={"quality_status": "waiting_for_settled_truth", "scored_rows": 0, "pending_truth_rows": 9},
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "live_window"
    assert payload["summary"]["live_window_icaos"] == ["LTFM"]
    assert payload["summary"]["backtest_pending_truth_rows"] == 9


def test_timing_audit_flags_after_fact_candidate_as_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="WSSS",
                market_comparison={"candidate_market_yes_price": 0.98, "candidate_recent_lift_move": 0.1},
            )
        ],
        gate=[{"icao": "WSSS", "core_confidence": "core_bucket_hold_watch", "bucket_posture": "bucket_hold_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert row["timing_class"] == "after_fact"
    assert row["timing_reasons"] == ["market_yes_after_fact:0.980"]
    assert row["timing_learning_candidate"] is True
    assert row["late_detection_reason"] == "market_already_repriced"
    assert row["expected_early_signal"] == "pre_move_bucket_watch_from_heating_path_and_neighbor_surface"
    assert row["timing_repair_action"] == "add_pre_move_timing_watch_before_after_fact"


def test_timing_audit_flags_too_early_bucket_hold(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="LTAC",
                telegram_alert_candidate=False,
                signal_state={"status": "cancelled", "reasons": ["bucket_hold_too_early_before_peak:1.87h"]},
                blockers=["bucket_hold_too_early_before_peak:1.87h"],
                temperature_phase="morning_build",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P1"
    assert row["timing_class"] == "too_early"
    assert "bucket_hold_too_early_before_peak:1.87h" in row["timing_reasons"]
    assert row["late_detection_reason"] == "bucket_hold_before_peak_confirmation"
    assert row["expected_early_signal"] == "wait_for_peak_near_or_peak_locked_confirmation"


def test_timing_audit_flags_waiting_near_peak_bucket_hold(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="KMIA",
                telegram_alert_candidate=False,
                alert_status="bucket_hold_waiting_near_peak",
                signal_state={
                    "status": "cancelled",
                    "reasons": ["bucket_hold_waiting_near_peak:temp_near_max,warming_slows,no_clear_weather_upside"],
                },
                blockers=["bucket_hold_waiting_near_peak:temp_near_max,warming_slows,no_clear_weather_upside"],
                temperature_phase="pre_peak",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "bucket_hold_waiting_near_peak"
    assert "bucket_hold_waiting_near_peak:temp_near_max,warming_slows,no_clear_weather_upside" in row["timing_reasons"]
    assert row["late_detection_reason"] == "no_timing_repair_needed"
    assert row["timing_learning_candidate"] is False


def test_timing_audit_treats_observe_only_waiting_reason_as_clean_waiting(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="EGLC",
                telegram_alert_candidate=False,
                alert_status="observe_only",
                signal_state={
                    "status": "cancelled",
                    "reasons": [
                        "bucket_hold_too_early_before_peak:9.32h",
                        "bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside",
                    ],
                },
                blockers=[
                    "bucket_hold_too_early_before_peak:9.32h",
                    "bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside",
                ],
                temperature_phase="morning_build",
            )
        ],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "bucket_hold_waiting_near_peak"
    assert row["timing_learning_candidate"] is False


def test_timing_audit_flags_late_context_candidate_as_p0(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="UUWW",
                brain_verdict="brain_late_context",
                market_comparison={"candidate_market_yes_price": 0.445, "candidate_recent_lift_move": 0.02},
            )
        ],
        gate=[{"icao": "UUWW", "core_confidence": "core_blocked_late", "brain_verdict": "brain_late_context"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert row["timing_class"] == "late_context"
    assert row["timing_reasons"] == ["core_or_brain_late:core_blocked_late"]
    assert row["late_detection_reason"] == "head_only_had_context_after_peak_or_core_late"
    assert row["expected_early_signal"] == "pre_peak_runner_or_neighbor_watch_before_peak_lock"
    assert row["timing_repair_action"] == "add_pre_peak_timing_watch_for_late_context"


def test_timing_audit_keeps_pre_peak_runner_watch_clean_and_watch_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="EFHK",
                telegram_alert_candidate=False,
                alert_status="weather_watch",
                brain_verdict="brain_pre_peak_runner_watch",
                market_comparison={"candidate_market_yes_price": 0.32, "candidate_recent_lift_move": 0.02},
            )
        ],
        gate=[{"icao": "EFHK", "core_confidence": "core_blocked_late", "brain_verdict": "brain_pre_peak_runner_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "pre_peak_runner_watch"
    assert row["timing_reasons"] == ["brain_pre_peak_runner_watch"]
    assert row["timing_learning_candidate"] is False


def test_timing_audit_promotes_low_core_pre_peak_runner_to_watch_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="OPKC",
                telegram_alert_candidate=False,
                alert_status="pre_flip_strong",
                brain_verdict="brain_uncertain",
                heating_path="accelerating",
                temperature_phase="morning_build",
                hours_to_peak=4.9,
                primary_bucket=37,
                candidate_next_bucket=38,
                candidate_runner_probability=0.244,
                market_comparison={"candidate_market_yes_price": 0.345, "candidate_recent_lift_move": 0.15},
            )
        ],
        gate=[{"icao": "OPKC", "core_confidence": "core_confidence_low", "brain_verdict": "brain_uncertain"}],
        probability=[{"icao": "OPKC", "weather_trust_verdict": "weather_context_watch"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "pre_peak_runner_watch"
    assert "pre_peak_runner_visible:38" in row["timing_reasons"]
    assert row["timing_learning_candidate"] is False


def test_timing_audit_keeps_hard_weather_brake_low_core_as_context_not_late_p1(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                icao="EFHK",
                telegram_alert_candidate=False,
                alert_status="pre_flip_strong",
                brain_verdict="brain_uncertain",
                heating_path="building",
                temperature_phase="morning_build",
                hours_to_peak=7.8,
                primary_bucket=19,
                candidate_next_bucket=20,
                candidate_runner_probability=0.242,
                market_comparison={"candidate_market_yes_price": 0.07, "candidate_recent_lift_move": 0.005},
            )
        ],
        gate=[{"icao": "EFHK", "core_confidence": "core_confidence_low", "brain_verdict": "brain_uncertain"}],
        probability=[{"icao": "EFHK", "weather_trust_verdict": "fragile_heating_path_weather_risk"}],
    )

    row = payload["rows"][0]
    assert row["severity"] == "clean"
    assert row["timing_class"] == "weather_context_only"
    assert row["timing_reasons"] == ["weather_brake_context:fragile_heating_path_weather_risk", "core_confidence_low"]
    assert row["timing_learning_candidate"] is False


def test_timing_audit_flags_gate_contradiction(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[preflip_row(telegram_alert_candidate=True)],
        gate=[
            {
                "icao": "LTFM",
                "core_confidence": "core_bucket_hold_watch",
                "bucket_posture": "bucket_hold_watch",
                "issues": [{"issue_code": "telegram_allowed_inactive_signal_state"}],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["severity"] == "P0"
    assert row["timing_class"] == "gate_contradiction"
    assert row["timing_reasons"] == ["telegram_allowed_inactive_signal_state"]
