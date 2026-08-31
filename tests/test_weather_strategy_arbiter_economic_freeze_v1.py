from __future__ import annotations

from copy import deepcopy

import pytest

from work import build_weather_strategy_arbiter as installed
from work import build_weather_strategy_arbiter_candidate as candidate


MODULES = (installed, candidate)
DATE = "2026-08-21"
CAPTURED_AT = "2026-08-21T12:00:49+00:00"


def book_row() -> dict:
    return {
        "captured_at_utc": CAPTURED_AT,
        "local_date": DATE,
        "icao": "LTFM",
        "city": "Istanbul",
        "side": "YES",
        "bucket_label": "27°C",
        "bucket_c_normalized": 27.0,
        "token_id": "yes-27",
        "fetch_status": "ok",
        "best_bid": 0.20,
        "best_ask": 0.21,
        "asks_top": [{"price": 0.21, "size": 100.0}],
        "bids_top": [{"price": 0.20, "size": 100.0}],
        "event_url": "https://example.invalid/istanbul-2026-08-21",
    }


def paper_candidate() -> dict:
    row = book_row()
    return {
        "mode": "NEXT_DEGREE_RECOVERY",
        "priority": 200,
        "candidate": row,
        "target_bucket_c": 27.0,
        "entry_fill_10usd": {
            "fully_filled": True,
            "stake_usd": 10.0,
            "cost_usd": 10.0,
            "shares": 47.61904762,
            "avg_price": 0.21,
        },
        "shadow_permission": "SHADOW_PAPER_ONLY",
        "reason": "test candidate",
    }


@pytest.mark.parametrize("module", MODULES)
def test_new_arbiter_candidate_is_observation_only(monkeypatch, module) -> None:
    monkeypatch.setattr(
        module,
        "detect_candidates",
        lambda station, ladder, history, passports: [paper_candidate()],
    )

    rows, summary = module.build([book_row()], DATE)

    assert len(rows) == 1
    signal = rows[0]
    assert signal["status"] == "observation_only"
    assert signal["shadow_permission"] == module.OBSERVATION_ONLY_PERMISSION
    assert signal["requested_shadow_permission"] == "SHADOW_PAPER_ONLY"
    assert signal["economic_entry_disabled_reason"] == (
        module.ECONOMIC_ENTRY_DISABLED_REASON
    )
    assert signal["active"] is False
    assert signal["paper_position_created"] is False
    assert signal["canonical_owner"] is False
    assert signal["decision_influence"] is False
    assert signal["entry_fill_10usd"]["fully_filled"] is True
    assert summary["active_signals"] == 0
    assert summary["causal_signals"] == 0
    assert summary["observation_only_signals"] == 1
    assert summary["new_economic_entries_enabled"] is False


@pytest.mark.parametrize("module", MODULES)
def test_existing_paper_position_remains_closeout_only(monkeypatch, module) -> None:
    monkeypatch.setattr(
        module,
        "detect_candidates",
        lambda station, ladder, history, passports: [],
    )
    seed = {
        "schema_version": "weather_strategy_arbiter_signal_v1",
        "signal_key": f"LTFM|{DATE}|ADJACENT_EXCLUSION_PAIR|27",
        "opened_at_utc": "2026-08-21T11:00:00+00:00",
        "station": "LTFM",
        "city": "Istanbul",
        "date": DATE,
        "mode": "NEXT_DEGREE_RECOVERY",
        "side": "YES",
        "target_bucket_c": 27.0,
        "token_id": "yes-27",
        "active": True,
        "status": "active",
        "shadow_permission": "SHADOW_PAPER_ONLY",
        "entry_cost_usd": 100.0,
        "entry_shares": 1.0,
    }

    rows, summary = module.build(
        [book_row()], DATE, seed_signals=[deepcopy(seed)],
    )

    assert len(rows) == 1
    assert rows[0]["active"] is True
    assert rows[0]["status"] == "active"
    assert rows[0]["shadow_permission"] == "SHADOW_PAPER_ONLY"
    assert summary["active_signals"] == 1
    assert summary["causal_signals"] == 1
    assert summary["observation_only_signals"] == 0
