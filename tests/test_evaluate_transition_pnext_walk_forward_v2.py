from work.evaluate_transition_pnext_walk_forward_v2 import (
    calibration_error, station_day_macro, time_to_peak_band,
)


def test_station_day_macro_weights_days_equally() -> None:
    records = [
        {"station": "A", "market_date": "2026-08-10", "label": True, "p": 0.9},
        {"station": "A", "market_date": "2026-08-10", "label": True, "p": 0.9},
        {"station": "B", "market_date": "2026-08-10", "label": False, "p": 0.1},
    ]
    result = station_day_macro(records, "p")
    assert result["station_day_count"] == 2
    assert result["macro_brier"] < 0.02


def test_calibration_error_is_zero_for_matching_bins() -> None:
    result = {
        "count": 2,
        "calibration_bins": [
            {"count": 2, "mean_probability": 0.5, "observed_rate": 0.5},
        ],
    }
    assert calibration_error(result) == 0.0


def test_time_to_peak_bands_are_descriptive_and_exhaustive() -> None:
    assert time_to_peak_band(-1) == "AT_OR_AFTER_P50_PEAK"
    assert time_to_peak_band(30) == "P50_PEAK_IN_0_TO_60M"
    assert time_to_peak_band(90) == "P50_PEAK_IN_60_TO_120M"
    assert time_to_peak_band(180) == "P50_PEAK_MORE_THAN_120M"
