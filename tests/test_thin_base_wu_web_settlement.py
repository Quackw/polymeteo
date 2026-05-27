from __future__ import annotations

from scripts.probe_thin_base_wu_web_settlement import bucket_matches_label, label_mode


def test_wu_probe_bucket_matching() -> None:
    assert bucket_matches_label("between 84-85°F", 85) is True
    assert bucket_matches_label("between 84-85°F", 86) is False
    assert bucket_matches_label("41°C or higher", 42) is True
    assert bucket_matches_label("31°C or below", 32) is False


def test_wu_probe_label_mode() -> None:
    assert label_mode("between 84-85°F") == "range"
    assert label_mode("41°C or higher") == "or_higher"
    assert label_mode("31°C or below") == "or_below"
    assert label_mode("38°C") == "exact"
