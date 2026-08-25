from core.transition_exact_next_semantics_v1 import exact_next_is_adjacent


def test_exact_degree_and_adjacent_upper_tail_are_accepted() -> None:
    assert exact_next_is_adjacent(17, {
        "bucket_label": "18°C", "bucket_bounds": {"low": 17.5, "high": 18.5},
    })
    assert exact_next_is_adjacent(29, {
        "bucket_label": "30°C or higher", "bucket_bounds": {"low": 29.5},
    })


def test_far_bucket_and_already_reached_lower_tail_are_rejected() -> None:
    assert not exact_next_is_adjacent(17, {
        "bucket_label": "21°C", "bucket_bounds": {"low": 20.5, "high": 21.5},
    })
    assert not exact_next_is_adjacent(19, {
        "bucket_label": "20°C or below", "bucket_bounds": {"high": 20.5},
    })


def test_legacy_labels_use_native_degree_without_celsius_conversion() -> None:
    assert exact_next_is_adjacent(101, {"bucket_label": "102°F"})
    assert exact_next_is_adjacent(-6, {"bucket_label": "−5°C"})
    assert not exact_next_is_adjacent(17, {"bucket_label": "21"})


def test_native_market_value_precedes_celsius_bounds_for_fahrenheit() -> None:
    assert exact_next_is_adjacent(90, {
        "bucket_label": "91°F",
        "bucket_native_value": 91,
        "bucket_bounds": {"low": 32.5, "high": 33.5},
    })
    assert not exact_next_is_adjacent(90, {
        "bucket_label": "92-93°F",
        "bucket_native_value": 92,
        "bucket_bounds": {"low": 32.5, "high": 34.5},
    })
