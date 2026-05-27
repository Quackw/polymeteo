from __future__ import annotations

from scripts.build_thin_base_onboarding_pack import bucket_matches_label, label_mode


def test_bucket_matching_supports_fahrenheit_ranges() -> None:
    assert bucket_matches_label("between 84-85°F", 84) is True
    assert bucket_matches_label("between 84-85°F", 85) is True
    assert bucket_matches_label("between 84-85°F", 86) is False
    assert bucket_matches_label("82°F or higher", 83) is True
    assert bucket_matches_label("71°F or below", 70) is True


def test_label_mode_classifies_boundaries_and_ranges() -> None:
    assert label_mode("between 84-85°F") == "range"
    assert label_mode("82°F or higher") == "upper_boundary"
    assert label_mode("71°F or below") == "lower_boundary"
    assert label_mode("33°C") == "exact"
