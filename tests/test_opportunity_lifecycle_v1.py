from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from work import build_opportunity_lifecycle_v1 as mod

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 8, 17, 12, tzinfo=timezone.utc)


def base(strategy, opportunities, diagnostics=None):
    return ({
        "safety": dict(mod.SAFETY), "activation_boundary_utc": "2026-08-17T10:00:00+00:00",
        "opportunities": opportunities, "last_generation_diagnostics": diagnostics or {},
    }, f"sha-{strategy}")


def station_lifecycle(active=None, closed=None):
    return ({
        **dict(mod.SAFETY),
        "activation_boundary_utc": "2026-08-17T10:00:00+00:00",
        "active_positions": active or {},
        "closed_positions": closed or {},
    }, "sha-station-lifecycle")


def station_position(*, closed=False):
    row = {
        "position_id": "jump-position-1", "source_observation_id": "jump-source-1",
        "station": "TEST", "local_date": "2026-08-17", "event_slug": "event",
        "token_id": "t30", "bucket_label": "30", "entry_at_utc": "2026-08-17T10:02:00+00:00",
        "entry_average_ask": .08, "shares": 12.5, "entry_total_cost_usd": 1.04,
        "status": "ACTIVE", "last_proven_observation": {
            "status": "PROVEN", "captured_at_utc": "2026-08-17T10:07:00+00:00",
            "best_bid": .12, "exit_pnl_after_all_costs_usd": .4,
        }, "paper_exit": None, "official_settlement": None,
    }
    if closed:
        row.update({
            "status": "CLOSED_TP25_AFTER_CAUSAL_HIT",
            "paper_exit": {"status": "PROVEN", "closed_at_utc": "2026-08-17T10:08:00+00:00", "pnl_after_all_costs_usd": .31},
        })
    return row


def policy_row(token="t30"):
    return {
        "station": "TEST", "local_date": "2026-08-17", "event_slug": "event",
        "target_token_id": token, "target_bucket_label": "30", "target_bucket_interval_c": {"low": 29.5, "high": 30.5},
        "signal_at_utc": "2026-08-17T10:01:00+00:00", "capture_generation_id": "g1",
        "settlement_authorized_max_c": 29, "target_degree_offset": 1,
        "selection_contract": "confirmed_exact_next_transition_v1", "status": "ENTRY_POLICIES_OPEN",
        "execution_policies": {
            "MARKET_TAKER": {
                "status": "FILLED", "entered_at_utc": "2026-08-17T10:01:00+00:00",
                "average_price": .14, "shares": 7.14, "entry_cash_usd": 1,
                "entry_fee_usd": .01, "entry_total_cost_usd": 1.01, "book_hash": "book1",
                "exit_lanes": {"TP25": {"status": "OPEN"}, "HOLD_OFFICIAL": {"status": "PENDING_OFFICIAL"}},
            },
            "LIMIT_IMPROVE_ONE_TICK": {"status": "NO_ENTRY", "reasons": ["not_traded_through"], "exit_lanes": {}},
        },
        "source_authority_receipt": {"status": "GREEN"}, "safety": dict(mod.SAFETY),
    }


def lag_row(token="t30"):
    return {
        "station": "TEST", "local_date": "2026-08-17", "event_slug": "event", "target_token_id": token,
        "target_bucket_label": "30", "target_bucket_interval_c": {"low": 29.5, "high": 30.5},
        "signal_at_utc": "2026-08-17T09:59:00+00:00", "capture_generation_id": "g0",
        "settlement_authorized_max_c": 30, "selection_semantics": "settlement_authorized_reached_bucket_before_market_rotation_not_final_tmax_argmax",
        "lag_proof": {"old_leader_token_id": "t29"}, "status": "OPEN",
        "execution": {"average_price": .04, "shares": 250, "entry_cash_usd": 10, "entry_fee_usd": .5, "entry_total_cost_usd": 10.5, "tp25": None, "tp50": None, "tp90": None, "open_mark": {"executable_pnl_usd": 2}, "official_settlement": None},
        "source_authority_receipt": {"status": "GREEN"}, "safety": dict(mod.SAFETY),
    }


def test_builds_one_card_per_strategy_and_deduplicates_economic_risk():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    states = {
        "weather_confirmed_transition_cycle6_v1": base("transition", {"x": policy_row()}),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {"x": lag_row()}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    report = mod.build(contract, states, reference=NOW)
    assert report["summary"]["lifecycle_cards"] == 2
    assert report["summary"]["unique_economic_risks"] == 1
    assert report["summary"]["cross_strategy_overlap_groups"] == 1
    assert report["pnl"]["combined_cross_strategy_pnl"] is None


def test_keeps_market_limit_tp_mark_and_official_separate():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    row = policy_row()
    row["execution_policies"]["MARKET_TAKER"]["open_mark"] = {"pnl_usd": 2}
    states = {
        "weather_confirmed_transition_cycle6_v1": base("transition", {"x": row}),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    card = mod.build(contract, states, reference=NOW)["cards"][0]
    assert set(card["execution_policies"]) == {"MARKET_TAKER", "LIMIT_IMPROVE_ONE_TICK"}
    assert card["execution_policies"]["MARKET_TAKER"]["open_mark"] == {"pnl_usd": 2}
    assert card["execution_policies"]["MARKET_TAKER"]["official_settlement"]["status"] == "PENDING_OFFICIAL"
    assert card["outcome_lines_are_non_additive"] is True
    assert card["lifecycle_stage"] == "OPEN_MARK_AVAILABLE"


def test_source_safety_mismatch_fails_closed():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    bad, sha = base("transition", {})
    bad["safety"]["orders_sent"] = True
    states = {
        "weather_confirmed_transition_cycle6_v1": (bad, sha),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    try:
        mod.build(contract, states, reference=NOW)
    except ValueError as exc:
        assert "safety mismatch" in str(exc)
    else:
        raise AssertionError("unsafe source must fail closed")


def test_missing_false_monetary_permission_is_normalized_but_true_is_rejected():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    legacy, sha = base("transition", {})
    legacy["safety"].pop("monetary_permission")
    states = {
        "weather_confirmed_transition_cycle6_v1": (legacy, sha),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    assert mod.build(contract, states, reference=NOW)["safety"]["monetary_permission"] is False
    legacy["safety"]["monetary_permission"] = True
    try:
        mod.build(contract, states, reference=NOW)
    except ValueError as exc:
        assert "safety mismatch" in str(exc)
    else:
        raise AssertionError("explicit monetary permission must fail closed")


def test_latest_rejections_remain_visible_when_there_are_no_cards():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    states = {
        "weather_confirmed_transition_cycle6_v1": base("transition", {}, {"cycle6_confirmation_rejection_counts": {"weak_heat": 2}}),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}, {"rejection_counts": {"no_rotation": 3}}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}, {"rejection_counts": {"already_moved": 4}}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    report = mod.build(contract, states, reference=NOW)
    assert report["summary"]["lifecycle_cards"] == 0
    assert report["summary"]["latest_rejection_counts"] == {"already_moved": 4, "no_rotation": 3, "weak_heat": 2}


def test_optional_lifecycle_source_can_be_absent_before_activation():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    states = {
        "weather_confirmed_transition_cycle6_v1": base("transition", {}),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(),
    }
    report = mod.build(contract, states, reference=NOW)
    source = next(
        row for row in report["source_status"]
        if row["strategy_id"] == "pre_rotation_market_lag_receiver_v2"
    )
    assert source["status"] == "OPTIONAL_NOT_ACTIVATED"


def test_station_jump_lifecycle_is_visible_without_recomputing_tp():
    contract, _ = mod.load_contract(ROOT / "config/opportunity_lifecycle_v1.json")
    states = {
        "weather_confirmed_transition_cycle6_v1": base("transition", {}),
        "weather_confirmed_rotation_cycle6_v1": base("rotation", {}),
        "pre_rotation_market_lag_receiver_v1": base("lag", {}),
        "station_jump_transition_lifecycle_v1": station_lifecycle(
            closed={"p": station_position(closed=True)},
        ),
    }
    report = mod.build(contract, states, reference=NOW)
    card = report["cards"][0]
    policy = card["execution_policies"]["FIRST_CAUSAL_HIT_TP25_ELSE_OFFICIAL_V1"]
    assert card["economic_risk_identity"] == "TEST|2026-08-17|t30"
    assert card["lifecycle_stage"] == "PAPER_TP_OBSERVED"
    assert policy["realized_paper_tp"]["tp25"]["realized_pnl_usd"] == .31
    assert report["pnl"]["combined_cross_strategy_pnl"] is None
