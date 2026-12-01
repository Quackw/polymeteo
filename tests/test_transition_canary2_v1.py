from __future__ import annotations

from copy import deepcopy

import pytest

from experiments.transition_canary2_v1 import (
    build_isolated_canary2_path,
    build_isolated_canary2_suite,
)


def contract() -> dict:
    return {
        "schema_version": "transition_v2_canary2_contract_v1",
        "contract_id": "TEST_CANARY2",
        "status": "ISOLATED_TEST_ONLY",
        "fee_rate": 0.05,
        "maximum_total_cost_usd": 5.0,
        "tp25_return_fraction": 0.25,
    }


def book(token: str, at: str, generation: str, *, ask: float = 0.20, bid: float = 0.19) -> dict:
    return {
        "token_id": token, "captured_at_utc": at,
        "capture_generation_id": generation, "book_hash": f"book-{token}-{at}",
        "order_min_size": 5.0,
        "asks_top": [{"price": ask, "size": 100.0}],
        "bids_top": [{"price": bid, "size": 100.0}],
    }


def tp_scenario() -> dict:
    return {
        "schema_version": "transition_v2_canary2_scenario_v1",
        "scenario_id": "tp-path", "fixture_only": True, "path": "TP25",
        "station": "TEST", "market_date": "2026-08-23",
        "proposal": {
            "status": "ISOLATED_VALUE_AUTHORIZED_FIXTURE_ONLY",
            "at_utc": "2026-08-23T10:00:00Z", "token_id": "old-tp",
            "capture_generation_id": "g-entry-tp",
        },
        "entry_book": book("old-tp", "2026-08-23T10:01:00Z", "g-entry-tp"),
        "mark_book": book("old-tp", "2026-08-23T10:05:00Z", "g-mark-tp", bid=0.21),
        "tp_book": book("old-tp", "2026-08-23T10:10:00Z", "g-tp", bid=0.28),
    }


def replacement_scenario() -> dict:
    return {
        "schema_version": "transition_v2_canary2_scenario_v1",
        "scenario_id": "replacement-path", "fixture_only": True,
        "path": "REPLACEMENT_OFFICIAL", "station": "TST2",
        "market_date": "2026-08-24",
        "proposal": {
            "status": "ISOLATED_VALUE_AUTHORIZED_FIXTURE_ONLY",
            "at_utc": "2026-08-24T10:00:00Z", "token_id": "old-replace",
            "capture_generation_id": "g-entry-replace",
        },
        "entry_book": book("old-replace", "2026-08-24T10:01:00Z", "g-entry-replace"),
        "mark_book": book("old-replace", "2026-08-24T10:05:00Z", "g-mark-replace", bid=0.18),
        "replacement": {
            "at_utc": "2026-08-24T10:10:00Z", "capture_generation_id": "g-replace",
            "new_token_id": "new-replace",
            "old_exit_book": book("old-replace", "2026-08-24T10:10:00Z", "g-replace", bid=0.18),
            "new_entry_book": book("new-replace", "2026-08-24T10:10:00Z", "g-replace", ask=0.10, bid=0.09),
        },
        "official_closeout": {
            "status": "PROVEN", "source_finalized": True,
            "collected_at_utc": "2026-08-25T01:00:00Z",
            "winner_token_id": "new-replace", "official_daily_max": 31.0,
        },
    }


def test_tp_path_separates_open_mark_and_realized_paper_tp() -> None:
    result = build_isolated_canary2_path(tp_scenario(), contract())
    assert result["status"] == "PROVEN"
    assert result["stages"]["tp_path"] == "PROVEN"
    assert result["open_mark"]["status"] == "OPEN_MARK_EXECUTABLE_NOT_REALIZED"
    assert result["realized_paper_tp"]["status"] == "CLOSED_TP25"
    assert result["official_settlement"] is None
    assert result["economic_action"] == "ISOLATED_PAPER_ONLY"
    assert result["safety"]["paper_entry_allowed"] is False


def test_replacement_keeps_one_owner_and_separates_official_hold() -> None:
    result = build_isolated_canary2_path(replacement_scenario(), contract())
    replacement = result["replacement_economics"]
    assert result["stages"]["replacement_path"] == "PROVEN"
    assert result["stages"]["closeout_compatibility"] == "PROVEN"
    assert replacement["owner_id_before"] == replacement["owner_id_after"] == result["owner_id"]
    assert result["realized_paper_tp"] is None
    assert result["official_settlement"]["status"] == "CLOSED_OFFICIAL"
    assert result["official_settlement"]["official_hold_pnl_usd"] > 0


def test_two_paths_prove_full_isolated_canary2_suite() -> None:
    tp = build_isolated_canary2_path(tp_scenario(), contract())
    replacement = build_isolated_canary2_path(replacement_scenario(), contract())
    suite = build_isolated_canary2_suite([tp, replacement])
    assert suite["status"] == "PROVEN"
    assert suite["single_owner_invariant"] == "PROVEN"
    assert suite["tp_path"] == "PROVEN"
    assert suite["replacement_path"] == "PROVEN"
    assert suite["closeout_compatibility"] == "PROVEN"
    assert suite["safety"]["activation_allowed"] is False


def test_duplicate_station_day_is_not_accepted_as_two_independent_paths() -> None:
    tp = build_isolated_canary2_path(tp_scenario(), contract())
    changed = replacement_scenario()
    changed["station"] = "TEST"
    changed["market_date"] = "2026-08-23"
    replacement = build_isolated_canary2_path(changed, contract())
    suite = build_isolated_canary2_suite([tp, replacement])
    assert suite["status"] == "PARTIAL"
    assert suite["single_owner_invariant"] == "CONTRADICTED"


def test_replacement_generation_mismatch_is_rejected() -> None:
    changed = replacement_scenario()
    changed["replacement"]["new_entry_book"]["capture_generation_id"] = "other"
    with pytest.raises(ValueError, match="REPLACEMENT_GENERATION_MISMATCH"):
        build_isolated_canary2_path(changed, contract())


def test_fixture_cannot_become_runtime_position() -> None:
    changed = deepcopy(tp_scenario())
    changed["fixture_only"] = False
    with pytest.raises(ValueError, match="FIXTURE_ONLY_REQUIRED"):
        build_isolated_canary2_path(changed, contract())
