from scripts.quant_memory_similarity_helpers import (
    _cloud_cover_from_text,
    _parse_local_datetime,
    _regime_matches,
    _row_cloud_cover_pct,
    _row_wind_speed_kmh,
)


def test_cloud_cover_parser_uses_highest_layer_and_numeric_fallback():
    assert _cloud_cover_from_text("SCT020 BKN050") == 75.0
    assert _cloud_cover_from_text("8") == 100.0


def test_row_extractors_normalize_fraction_and_knots():
    row = {"cloud_fraction": "0.45", "wind_speed_kt": "5"}
    assert _row_cloud_cover_pct(row) == 45.0
    assert _row_wind_speed_kmh(row) == 9.26


def test_regime_matches_reports_specific_mismatch_reason():
    matched, reason = _regime_matches(
        row_wind_kmh=30.0,
        current_wind_kmh=10.0,
        wind_tolerance_kmh=5.0,
        row_cloud_pct=0.0,
        current_cloud_pct=0.0,
        cloud_tolerance_pct=25.0,
        row_shortwave_wm2=700.0,
        current_shortwave_wm2=700.0,
        shortwave_tolerance_wm2=100.0,
    )
    assert matched is False
    assert reason == "wind_mismatch"


def test_parse_local_datetime_handles_named_timezone_suffix():
    parsed = _parse_local_datetime("2023-01-01 02:00 CET")
    assert parsed is not None
    assert parsed.isoformat() == "2023-01-01T02:00:00"
