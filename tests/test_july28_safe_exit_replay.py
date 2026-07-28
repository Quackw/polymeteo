from scripts.replay_july28_safe_exit_cases import replay


def test_all_nine_control_cases_preserve_visibility_without_duplicate_exposure():
    payload = replay()

    assert payload["total"] == 9
    assert payload["passed"] == 9
    assert payload["observations_preserved"] == 9
    assert payload["active_exposures"] == 9
    assert payload["duplicate_exposures"] == 0
    assert payload["safety"]["orders_sent"] is False
    assert payload["safety"]["telegram_sent"] is False
