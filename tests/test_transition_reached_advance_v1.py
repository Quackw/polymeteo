from core.transition_reached_advance_v1 import (
    MULTI_DEGREE_REASON, SINGLE_DEGREE_REASON, build_reached_advance,
)


def advance(previous: float, new: float, unit: str = "C") -> dict | None:
    return build_reached_advance(
        station="TEST",
        local_date="2026-08-25",
        previous_reached=previous,
        new_reached=new,
        native_unit=unit,
        observation_time_utc="2026-08-25T10:00:00Z",
        source="unit_test",
        generation="generation-1",
    )


def test_plus_one_is_single_advance_with_new_exact_next() -> None:
    row = advance(17, 18)
    assert row is not None
    assert row["reason_code"] == SINGLE_DEGREE_REASON
    assert row["intermediate_levels"] == []
    assert row["exact_next_target"] == 19


def test_plus_two_and_plus_three_never_create_intermediate_events() -> None:
    plus_two = advance(17, 19)
    plus_three = advance(17, 20)
    assert plus_two is not None and plus_three is not None
    assert plus_two["reason_code"] == MULTI_DEGREE_REASON
    assert plus_two["intermediate_levels"] == [18.0]
    assert plus_two["exact_next_target"] == 20
    assert plus_three["intermediate_levels"] == [18.0, 19.0]
    assert plus_three["exact_next_target"] == 21
    assert plus_two["intermediate_events_created"] is False
    assert plus_three["intermediate_events_created"] is False


def test_fahrenheit_is_native_and_stale_or_duplicate_is_rejected() -> None:
    row = advance(88, 90, "F")
    assert row is not None
    assert row["native_unit"] == "F"
    assert row["delta"] == 2
    assert row["exact_next_target"] == 91
    assert advance(20, 20) is None
    assert advance(20, 19) is None
