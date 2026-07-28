from work.weather_fact_lifecycle import initialize_entry_fact, update_current_fact


def test_later_history_confirmation_never_rewrites_entry_status() -> None:
    case = {}
    initialize_entry_fact(
        case,
        {
            "fact_status": "prospective_provisional_until_history_confirmation",
            "history_confirmed": False,
            "history_confirmation_status": "provisional_fast_ahead_of_history",
        },
        physically_determined_lane=True,
    )
    update_current_fact(
        case,
        {
            "fact_status": "confirmed_by_wu_history",
            "history_confirmed": True,
            "history_confirmation_status": "confirmed_by_history",
            "settlement_confirmed_local_day_max_native": 33,
        },
    )
    assert case["entry_fact_status"] == "prospective_provisional_until_history_confirmation"
    assert case["history_confirmed_at_entry"] is False
    assert case["settlement_guaranteed_at_entry"] is False
    assert case["history_confirmed_current"] is True
    assert case["fact_became_confirmed_after_entry"] is True


def test_confirmed_fact_at_entry_remains_distinct_from_current_state() -> None:
    case = {}
    initialize_entry_fact(
        case,
        {
            "fact_status": "confirmed_by_wu_history",
            "history_confirmed": True,
            "history_confirmation_status": "confirmed_by_history",
        },
        physically_determined_lane=True,
    )
    assert case["history_confirmed_at_entry"] is True
    assert case["settlement_guaranteed_at_entry"] is True
    assert case["current_fact_status"] == "confirmed_by_wu_history"
