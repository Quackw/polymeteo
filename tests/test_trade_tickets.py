from __future__ import annotations

from trading.project_trade_tickets import (
    build_micro_bucket_candidates,
    build_execute_callback_data,
    build_menu_callback_data,
    build_paper_ticket_text,
    build_ticket_callback_data,
    parse_trade_ticket_callback,
)


def test_micro_bucket_candidates_use_current_and_two_upper_buckets() -> None:
    assert build_micro_bucket_candidates(22.0) == [22.0, 23.0, 24.0]
    assert build_micro_bucket_candidates(22.4) == [22.0, 23.0, 24.0]
    assert build_micro_bucket_candidates(22.6) == [23.0, 24.0, 25.0]


def test_micro_bucket_candidates_reject_missing_values() -> None:
    assert build_micro_bucket_candidates(None) == []
    assert build_micro_bucket_candidates("—") == []


def test_trade_ticket_callback_round_trip() -> None:
    callback = build_ticket_callback_data("zspd", "NO", 27.0, "2026-05-11")

    assert callback == "ptkt_ZSPD_no_27_20260511"
    parsed = parse_trade_ticket_callback(callback)

    assert parsed == {
        "kind": "ticket",
        "icao": "ZSPD",
        "side": "NO",
        "bucket_c": 27.0,
        "local_date": "2026-05-11",
        "stake_usd": 1.0,
    }


def test_trade_menu_callback_round_trip() -> None:
    callback = build_menu_callback_data("zspd", 27.0, "2026-05-11")

    assert callback == "ptmenu_ZSPD_27_20260511"
    parsed = parse_trade_ticket_callback(callback)

    assert parsed == {
        "kind": "menu",
        "icao": "ZSPD",
        "bucket_c": 27.0,
        "local_date": "2026-05-11",
        "stake_usd": 1.0,
    }


def test_trade_execute_callback_clamps_stake_and_parses() -> None:
    callback = build_execute_callback_data("RJTT", "YES", 24.5, "2026-05-11", stake_usd=50)

    assert callback == "pexec_RJTT_yes_24.5_20260511_5"
    parsed = parse_trade_ticket_callback(callback)

    assert parsed["kind"] == "execute"
    assert parsed["icao"] == "RJTT"
    assert parsed["side"] == "YES"
    assert parsed["bucket_c"] == 24.5
    assert parsed["stake_usd"] == 5.0


def test_paper_ticket_text_is_explicitly_not_live_execution() -> None:
    text = build_paper_ticket_text(
        city="Shanghai",
        icao="ZSPD",
        side="NO",
        bucket_c=27,
        local_date="2026-05-11",
        price=0.665,
        stake_usd=1,
    )

    assert "Paper trade ticket" in text
    assert "ZSPD" in text
    assert "27°C" in text
    assert "66.5¢" in text
    assert "реальный ордер" in text
