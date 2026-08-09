from copy import deepcopy

from core.city_weather_adaptation_shadow_v1 import (
    build_city_weather_adaptation_shadow,
)


def event(station: str, running: float, forecast: float, captured: str) -> dict:
    return {
        "icao": station,
        "local_date": "2026-08-09",
        "capture_generation_id": f"g-{captured}",
        "captured_at_utc": captured,
        "source_status": "complete",
        "weather": {
            "date_aligned": True,
            "running_daily_max_c": running,
            "source_observed_at_utc": captured,
        },
        "model": {"forecast_mean_c": forecast},
        "single_monetary_shadow_selection": None,
    }


def timing(phase: str) -> dict:
    return {"status": "causal_available", "phase": phase}


def test_seoul_late_heating_after_p90_is_separate_causal_signal() -> None:
    previous = event("RKSI", 32.0, 31.5, "2026-08-09T05:30:00+00:00")
    current = event("RKSI", 33.0, 31.5, "2026-08-09T06:30:00+00:00")

    result = build_city_weather_adaptation_shadow(
        current, timing("AFTER_EXPECTED_WINDOW"), previous,
    )

    assert result["status"] == "OBSERVED"
    assert result["late_heating_after_expected_peak_window"] is True
    assert "late_heating_after_expected_peak_window" in result["signals"]
    assert result["city_focus"] == "seoul_late_heating_control"
    assert result["safety"]["decision_influence"] is False


def test_busan_timing_can_be_normal_while_forecast_amplitude_is_low() -> None:
    previous = event("RKPK", 31.0, 29.02, "2026-08-09T03:30:00+00:00")
    current = event("RKPK", 32.0, 29.02, "2026-08-09T04:00:00+00:00")

    result = build_city_weather_adaptation_shadow(
        current, timing("EXPECTED_PEAK_WINDOW"), previous,
    )

    assert result["late_heating_after_expected_peak_window"] is False
    assert result["material_amplitude_underforecast"] is True
    assert result["forecast_amplitude_residual_c"] == 2.98
    assert result["city_focus"] == "busan_forecast_amplitude_control"


def test_wrong_day_or_future_source_cannot_create_adaptation_signal() -> None:
    previous = event("RKSI", 32.0, 31.0, "2026-08-09T05:30:00+00:00")
    current = event("RKSI", 33.0, 31.0, "2026-08-09T06:30:00+00:00")
    current["weather"]["date_aligned"] = False
    current["weather"]["source_observed_at_utc"] = "2026-08-09T07:00:00+00:00"

    result = build_city_weather_adaptation_shadow(
        current, timing("AFTER_EXPECTED_WINDOW"), previous,
    )

    assert result["status"] == "NO_EVIDENCE"
    assert result["signals"] == []
    assert "weather_date_not_aligned" in result["reasons"]
    assert "source_observation_after_capture" in result["reasons"]


def test_diagnostic_never_mutates_event_or_monetary_selection() -> None:
    previous = event("RKPK", 31.0, 29.0, "2026-08-09T03:30:00+00:00")
    current = event("RKPK", 32.0, 29.0, "2026-08-09T04:00:00+00:00")
    current["single_monetary_shadow_selection"] = {"token_id": "unchanged"}
    before = deepcopy(current)

    build_city_weather_adaptation_shadow(
        current, timing("EXPECTED_PEAK_WINDOW"), previous,
    )

    assert current == before
