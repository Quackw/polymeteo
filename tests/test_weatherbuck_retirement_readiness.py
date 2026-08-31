from scripts.check_weatherbuck_retirement_readiness import assess


def test_waits_while_any_position_is_open() -> None:
    result = assess(
        {
            "positions": [
                {"status": "closed_official"},
                {"status": "closed_replaced"},
                {"status": "open"},
            ]
        }
    )

    assert result["decision"] == "WAIT_FOR_CLOSEOUT"
    assert result["ready"] is False
    assert result["blockers"] == ["open_positions=1"]
    assert result["authorized_action_when_ready"] == "none"


def test_all_terminal_positions_are_ready() -> None:
    result = assess(
        {
            "positions": [
                {"status": "closed_official"},
                {"status": "closed_replaced"},
            ]
        }
    )

    assert result["decision"] == "READY_TO_RETIRE"
    assert result["ready"] is True
    assert result["blockers"] == []
    assert result["authorized_action_when_ready"] == (
        "disable_weather_weatherbuck_early_paper_timer"
    )


def test_unknown_or_malformed_positions_fail_closed() -> None:
    result = assess(
        {
            "positions": [
                {"status": "mystery"},
                {},
            ]
        }
    )

    assert result["decision"] == "WAIT_FOR_CLOSEOUT"
    assert result["ready"] is False
    assert "malformed_positions=1" in result["blockers"]
    assert "unknown_statuses=mystery" in result["blockers"]


def test_empty_ledger_does_not_authorize_retirement() -> None:
    result = assess({"positions": []})

    assert result["ready"] is False
    assert result["blockers"] == ["empty_position_ledger"]
