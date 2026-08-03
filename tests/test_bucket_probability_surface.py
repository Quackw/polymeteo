from forecast.bucket_probability_surface import (
    build_normal_ensemble_surface,
    compact_probability_string,
    surface_to_rows,
)


def test_normal_ensemble_surface_sums_close_to_one():
    surface = build_normal_ensemble_surface(
        station="TEST",
        forecast_tmax_c=18.4,
        calibration_mean_error_c=0.1,
        calibration_std_error_c=0.8,
        calibration_sample_size=50,
        calibration_method="month",
        ensemble_values=[18.0, 18.5, 19.0],
    )
    assert surface.best_bucket in {18, 19}
    full_mass = (
        sum(surface.probabilities.values())
        + surface.lower_tail_probability
        + surface.upper_tail_probability
    )
    assert 0.999999 <= full_mass <= 1.000001
    assert surface.ensemble_count == 3
    assert surface.ensemble_spread_c == 1.0


def test_surface_rows_and_compact_string():
    surface = build_normal_ensemble_surface(
        station="TEST",
        forecast_tmax_c=20.0,
        calibration_mean_error_c=0.0,
        calibration_std_error_c=0.5,
        calibration_sample_size=10,
        calibration_method="all_time",
        ensemble_values=[20.0, 20.1],
        bucket_radius=2,
    )
    rows = surface_to_rows(surface)
    assert rows
    assert all(row["station"] == "TEST" for row in rows)
    text = compact_probability_string(surface.probabilities, min_probability=0.05)
    assert "20C" in text


def test_hko_floor_rule_keeps_28_9_in_28_bucket() -> None:
    surface = build_normal_ensemble_surface(
        station="HKO",
        forecast_tmax_c=28.9,
        calibration_mean_error_c=0.0,
        calibration_std_error_c=0.1,
        calibration_sample_size=20,
        calibration_method="station",
        ensemble_values=[28.85, 28.9, 28.95],
        bucket_rule="one_decimal_floor",
    )
    assert surface.best_bucket == 28
    assert surface.bucket_rule == "one_decimal_floor"
    assert surface.decision_influence is False
