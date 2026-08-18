from core.fast_causal_heating_v1 import (
    attach_calibrated_remaining_gain,
    bucket_reachability,
    causal_clock_proof,
    exact_boundary_crossing_assessment,
    freshness_class,
    observed_heating_assessment,
)


def test_freshness_classes_use_measurement_age_not_wrapper_age() -> None:
    assert freshness_class(4.9) == "LIVE"
    assert freshness_class(8) == "RECENT"
    assert freshness_class(19.9) == "DELAYED"
    assert freshness_class(20.1) == "STALE"


def test_fresh_wrapper_cannot_hide_old_station_observation() -> None:
    proof = causal_clock_proof(
        station_observed_at_utc="2026-08-18T06:50:00+00:00",
        station_received_at_utc="2026-08-18T07:10:45+00:00",
        heating_source_observed_at_utc="2026-08-18T06:50:00+00:00",
        heating_computed_at_utc="2026-08-18T07:15:39+00:00",
        decision_at_utc="2026-08-18T07:28:17+00:00",
    )
    assert proof["status"] == "NO_EVIDENCE"
    assert proof["freshness_class"] == "STALE"
    assert "station_observation_too_old" in proof["reasons"]


def test_station_jump_and_heating_must_share_one_epoch() -> None:
    proof = causal_clock_proof(
        station_observed_at_utc="2026-08-18T07:20:00+00:00",
        station_received_at_utc="2026-08-18T07:20:05+00:00",
        heating_source_observed_at_utc="2026-08-18T06:50:00+00:00",
        heating_computed_at_utc="2026-08-18T07:20:06+00:00",
    )
    assert proof["status"] == "NO_EVIDENCE"
    assert "heating_station_epoch_mismatch" in proof["reasons"]


def test_fast_heating_uses_two_fresh_station_observations() -> None:
    previous = {
        "station": "LIMC", "local_date": "2026-08-18",
        "observed_at_utc": "2026-08-18T07:10:00+00:00",
        "captured_at_utc": "2026-08-18T07:10:04+00:00",
        "current_temp_c": 23, "observed_max_c": 23,
    }
    current = {
        "station": "LIMC", "local_date": "2026-08-18",
        "observed_at_utc": "2026-08-18T07:20:00+00:00",
        "captured_at_utc": "2026-08-18T07:20:05+00:00",
        "current_temp_c": 24, "observed_max_c": 24,
    }
    result = observed_heating_assessment(
        current, previous, computed_at_utc="2026-08-18T07:20:06+00:00"
    )
    assert result["verdict"] == "HEATING_CONTINUES"
    assert result["heating_rate_c_per_hour"] == 6
    assert result["causal_clock"]["status"] == "PROVEN"
    assert result["remaining_gain"]["status"] == "NO_EVIDENCE"


def test_next_bucket_requires_timestamped_remaining_gain() -> None:
    result = bucket_reachability(
        observed_max_c=24,
        bucket_interval_c={"low": 29.5, "high": 30.5},
        remaining_gain=None,
        adjacent_to_reached=True,
    )
    assert result["status"] == "NO_EVIDENCE"
    assert result["distance_to_bucket_c"] == 5.5
    assert result["price_used_for_selection"] is False


def test_conservative_gain_separates_reachable_from_speculative() -> None:
    gain = {
        "status": "PROVEN", "source_observed_at_utc": "2026-08-18T07:20:00Z",
        "low_c": 0.8, "median_c": 1.2, "high_c": 2.0,
    }
    next_bucket = bucket_reachability(
        observed_max_c=24.4,
        bucket_interval_c={"low": 25.5, "high": 26.5},
        remaining_gain=gain,
        adjacent_to_reached=True,
    )
    upper_bucket = bucket_reachability(
        observed_max_c=24.4,
        bucket_interval_c={"low": 26.0, "high": 27.0},
        remaining_gain=gain,
        adjacent_to_reached=False,
    )
    assert next_bucket["status"] == "NEXT_REACHABLE_MEDIAN_ONLY"
    assert upper_bucket["status"] == "UPPER_SPECULATIVE"


def test_calibration_only_attaches_to_fresh_heating_epoch() -> None:
    assessment = {
        "verdict": "HEATING_CONTINUES",
        "station_observed_at_utc": "2026-08-18T07:20:00Z",
        "computed_at_utc": "2026-08-18T07:20:01Z",
    }
    calibrated = attach_calibrated_remaining_gain(
        assessment, phase="BEFORE_P10", calibration={
            "training_cutoff_utc": "2026-08-18T07:00:00Z",
            "calibration_sha256": "abc",
            "phase_calibration": {"BEFORE_P10": {
                "status": "PROVEN", "sample_count": 30,
                "independent_station_days": 12,
                "low_c": .8, "median_c": 1.5, "high_c": 3,
            }},
        },
    )
    assert calibrated["remaining_gain"]["status"] == "PROVEN"
    assert calibrated["remaining_gain"]["source_observed_at_utc"] == assessment["station_observed_at_utc"]

    blocked = attach_calibrated_remaining_gain(
        {**assessment, "verdict": "HEATING_LIMITED"},
        phase="BEFORE_P10", calibration={"phase_calibration": {}},
    )
    assert blocked["remaining_gain"]["status"] == "NO_EVIDENCE"


def test_exact_boundary_uses_fractional_distance_not_next_integer() -> None:
    result = exact_boundary_crossing_assessment(
        observed_max_c=31.4,
        current_bucket_interval_c={"low": 30.5, "high": 31.5},
        next_bucket_interval_c={"low": 31.5, "high": 32.5},
        remaining_gain={"status": "PROVEN", "low_c": .15, "median_c": .4, "high_c": .8},
        heating_verdict="HEATING_CONTINUES", causal_clock={"status": "PROVEN"},
        same_observation_epoch=True,
    )
    assert result["exact_boundary_distance_c"] == .1
    assert result["status"] == "NEXT_BOUNDARY_CROSS_PROVEN"
    assert result["price_used_for_selection"] is False


def test_exact_boundary_fails_closed_on_epoch_mismatch_or_plus_two() -> None:
    kwargs = {
        "observed_max_c": 31.0,
        "current_bucket_interval_c": {"low": 30.5, "high": 31.5},
        "remaining_gain": {"status": "PROVEN", "low_c": .6, "median_c": .8, "high_c": 1.1},
        "heating_verdict": "HEATING_CONTINUES", "causal_clock": {"status": "PROVEN"},
    }
    epoch = exact_boundary_crossing_assessment(
        **kwargs, next_bucket_interval_c={"low": 31.5, "high": 32.5},
        same_observation_epoch=False,
    )
    assert epoch["status"] == "UNCERTAIN_NO_TRADE"
    assert "remaining_gain_epoch_mismatch" in epoch["reasons"]
    plus_two = exact_boundary_crossing_assessment(
        **kwargs, next_bucket_interval_c={"low": 32.5, "high": 33.5},
        same_observation_epoch=True,
    )
    assert plus_two["status"] == "UNCERTAIN_NO_TRADE"
    assert "next_bucket_not_exactly_adjacent" in plus_two["reasons"]


def test_exact_boundary_separates_watch_and_current_hold() -> None:
    common = {
        "observed_max_c": 31.0,
        "current_bucket_interval_c": {"low": 30.5, "high": 31.5},
        "next_bucket_interval_c": {"low": 31.5, "high": 32.5},
        "causal_clock": {"status": "PROVEN"}, "same_observation_epoch": True,
    }
    watch = exact_boundary_crossing_assessment(
        **common, remaining_gain={"status": "PROVEN", "low_c": .2, "median_c": .6, "high_c": 1.0},
        heating_verdict="HEATING_CONTINUES",
    )
    assert watch["status"] == "REHEAT_WATCH"
    hold = exact_boundary_crossing_assessment(
        **common, remaining_gain={"status": "PROVEN", "low_c": .1, "median_c": .2, "high_c": .3},
        heating_verdict="HEATING_CONTINUES",
    )
    assert hold["status"] == "CURRENT_BUCKET_HOLD_PROVEN"
