from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_reached_vs_next_calibration_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("reached_next_calibration", SCRIPT)
assert SPEC and SPEC.loader
calibration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(calibration)


T0 = datetime(2026, 8, 13, 10, 0, tzinfo=timezone.utc)


def architecture(
    *,
    generation: str,
    generated: datetime,
    station: str = "ZBAA",
    local_date: str = "2026-08-13",
    reached_probability: float = 0.20,
    hotter_probability: float = 0.80,
    status: str = "PROVEN",
    phase: str = "EXPECTED_PEAK_WINDOW",
    authority_verdict: str = "GREEN",
) -> dict:
    reasons = [] if status == "PROVEN" else ["settlement_receipt_stale_conflict"]
    return {
        "schema_version": calibration.ARCHITECTURE_SCHEMA,
        "generated_at_utc": generated.isoformat(),
        "capture_generation_id": generation,
        "observations": [{
            "family": "REACHED_BUCKET_RECEIVER",
            "observation_id": f"obs-{generation}-{station}",
            "station": station,
            "local_date": local_date,
            "observed_at_utc": generated.isoformat(),
            "capture_generation_id": generation,
            "status": status,
            "reasons": reasons,
            "phase": phase,
            "fifth_layer_verdict": "HEATING_LIMITED",
            "candidate": {
                "bucket_label": "33",
                "bucket_market_unit": 33,
                "bucket_interval_c": {"low": 32.5, "high": 33.5},
            },
            "next_native_bucket": {
                "bucket_label": "34",
                "bucket_market_unit": 34,
                "bucket_interval_c": {"low": 33.5, "high": 34.5},
            },
            "reached_bucket_probability_given_snapshot": reached_probability,
            "one_more_or_hotter_probability_given_snapshot": hotter_probability,
            "source_authority_receipt": {
                "audit_verdict": authority_verdict,
                "authorized_max_c": 33.0,
                "source_conflict": False,
                "potential_stale_source_conflict": False,
            },
        }],
        "safety": dict(calibration.SAFETY),
    }


def official(
    *,
    station: str = "ZBAA",
    local_date: str = "2026-08-13",
    final_c: float = 33.0,
    collected: datetime,
) -> dict:
    return {"passports": {f"{station}|{local_date}": {
        "status": "PROVEN",
        "source_finalized": True,
        "station_aligned": True,
        "date_aligned": True,
        "station": station,
        "market_date": local_date,
        "official_daily_max_c": final_c,
        "collected_at_utc": collected.isoformat(),
        "passport_sha256": f"passport-{station}-{local_date}",
    }}}


def initialized_state() -> dict:
    return calibration.initialize_state(
        architecture(generation="base", generated=T0), reference=T0 + timedelta(seconds=5),
    )


def test_initialize_sets_boundary_and_excludes_current_generation() -> None:
    state = initialized_state()

    assert state["baseline_capture_generation_id"] == "base"
    assert state["last_processed_capture_generation_id"] == "base"
    assert state["samples"] == {}
    assert state["safety"] == calibration.SAFETY
    calibration.validate_state(state)


def test_new_generation_freezes_one_independent_station_day() -> None:
    state = initialized_state()
    current = architecture(generation="g1", generated=T0 + timedelta(minutes=1))

    next_state, report, events = calibration.process_cycle(
        current, {}, state, reference=T0 + timedelta(minutes=1, seconds=5),
    )

    sample = next_state["samples"]["ZBAA|2026-08-13"]
    assert sample["status"] == "PENDING_OFFICIAL_CLOSEOUT"
    assert sample["base_probability_reached_final"] == pytest.approx(0.20)
    assert sample["base_probability_next_or_hotter"] == pytest.approx(0.80)
    assert sample["calibrated_probability_reached_final"] == pytest.approx(0.20)
    assert sample["calibration_receipt"]["calibration_status"] == "COLLECTING"
    assert report["summary"]["pending_official_closeout"] == 1
    assert [row["event"] for row in events] == ["prediction_frozen"]


def test_same_station_day_is_not_refrozen_on_later_generation() -> None:
    state = initialized_state()
    state, _, _ = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        {}, state, reference=T0 + timedelta(minutes=1, seconds=5),
    )
    first = state["samples"]["ZBAA|2026-08-13"]

    state, report, events = calibration.process_cycle(
        architecture(
            generation="g2",
            generated=T0 + timedelta(minutes=2),
            reached_probability=0.70,
            hotter_probability=0.30,
        ),
        {}, state, reference=T0 + timedelta(minutes=2, seconds=5),
    )

    assert state["samples"]["ZBAA|2026-08-13"] == first
    assert report["summary"]["total_frozen_station_days"] == 1
    assert events == []


def test_official_closeout_scores_reached_and_next_outcomes() -> None:
    state = initialized_state()
    state, _, _ = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        {}, state, reference=T0 + timedelta(minutes=1, seconds=5),
    )
    state, report, events = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        official(final_c=34.0, collected=T0 + timedelta(days=1)),
        state,
        reference=T0 + timedelta(days=1, seconds=5),
    )

    sample = state["samples"]["ZBAA|2026-08-13"]
    assert sample["status"] == "RESOLVED"
    assert sample["outcome_reached_final"] == 0
    assert sample["outcome_next_or_hotter"] == 1
    assert sample["base_brier"] == pytest.approx(0.04)
    assert report["summary"]["resolved_independent_station_days"] == 1
    assert [row["event"] for row in events] == ["prediction_resolved"]


def test_closeout_collected_before_prediction_cannot_score_it() -> None:
    state = initialized_state()
    state, _, _ = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        official(collected=T0),
        state,
        reference=T0 + timedelta(minutes=1, seconds=5),
    )

    assert state["samples"]["ZBAA|2026-08-13"]["status"] == (
        "PENDING_OFFICIAL_CLOSEOUT"
    )


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"status": "NO_EVIDENCE"}, "architecture_observation_not_proven"),
        ({"authority_verdict": "NO_EVIDENCE"}, "source_authority_not_clean"),
        ({"phase": "BEFORE_EXPECTED_WINDOW"}, "outside_peak_calibration_phase"),
        (
            {"reached_probability": 0.20, "hotter_probability": 0.70},
            "binary_probability_contract_invalid",
        ),
    ],
)
def test_unproven_inputs_never_freeze_prediction(kwargs: dict, reason: str) -> None:
    raw = architecture(generation="g1", generated=T0 + timedelta(minutes=1), **kwargs)
    candidate, actual_reason = calibration._eligible_observation(raw["observations"][0])

    assert candidate is None
    assert actual_reason == reason


def test_official_final_below_authorized_reached_bucket_is_quarantined() -> None:
    state = initialized_state()
    state, _, _ = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        {}, state, reference=T0 + timedelta(minutes=1, seconds=5),
    )
    state, _, events = calibration.process_cycle(
        architecture(generation="g1", generated=T0 + timedelta(minutes=1)),
        official(final_c=31.0, collected=T0 + timedelta(days=1)),
        state,
        reference=T0 + timedelta(days=1, seconds=5),
    )

    sample = state["samples"]["ZBAA|2026-08-13"]
    assert sample["status"] == "QUARANTINED_SOURCE_CONTRADICTION"
    assert sample["quarantine_reason"] == (
        "official_final_below_settlement_authorized_reached_bucket"
    )
    assert events[0]["event"] == "prediction_quarantined"


def test_calibration_uses_only_prior_resolved_samples_and_shrinks_residual() -> None:
    prior = []
    for index in range(20):
        prior.append({
            "status": "RESOLVED",
            "station_day_id": f"S{index}|2026-08-{index + 1:02d}",
            "resolved_at_utc": (T0 - timedelta(days=1)).isoformat(),
            "phase": "EXPECTED_PEAK_WINDOW",
            "fifth_layer_verdict": "HEATING_LIMITED",
            "base_probability_reached_final": 0.20,
            "outcome_reached_final": 1,
        })

    result = calibration.calibrate_probability(
        0.20,
        phase="EXPECTED_PEAK_WINDOW",
        verdict="HEATING_LIMITED",
        prior_samples=prior,
    )

    assert result["probability_reached_final"] > 0.20
    assert result["probability_next_or_hotter"] == pytest.approx(
        1.0 - result["probability_reached_final"]
    )
    assert result["calibration_context"] == "phase_and_verdict"
    assert result["causal_prior_station_day_count"] == 20
    assert result["calibration_status"] == "PROVEN_SAMPLE_THRESHOLD"


def test_state_integrity_bitflip_fails_closed() -> None:
    state = initialized_state()
    state["activation_boundary_utc"] = (T0 - timedelta(days=30)).isoformat()

    with pytest.raises(ValueError, match="integrity"):
        calibration.validate_state(state)


def test_pre_activation_and_stale_new_generation_fail_closed() -> None:
    state = initialized_state()
    with pytest.raises(ValueError, match="pre-activation"):
        calibration.process_cycle(
            architecture(generation="old", generated=T0),
            {}, state, reference=T0 + timedelta(minutes=1),
        )

    with pytest.raises(ValueError, match="stale"):
        calibration.process_cycle(
            architecture(generation="late", generated=T0 + timedelta(minutes=1)),
            {}, state, reference=T0 + timedelta(hours=1),
        )
