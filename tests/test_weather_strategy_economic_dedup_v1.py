from datetime import datetime, timezone
from pathlib import Path

from work import build_weather_strategy_economic_dedup_v1 as mod


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 8, 15, 12, tzinfo=timezone.utc)


def safety():
    return dict(mod.SAFETY)


def opportunity(station, date, token, entered, pnl=None):
    hold = {"status": "PENDING_OFFICIAL_SETTLEMENT"}
    if pnl is not None:
        hold = {"status": "CLOSED_OFFICIAL", "realized_pnl_usd": pnl}
    return {
        "station": station, "local_date": date, "target_token_id": token,
        "execution_policies": {"MARKET_TAKER": {
            "status": "FILLED", "entered_at_utc": entered, "entry_total_cost_usd": 1.05,
            "exit_lanes": {"HOLD_OFFICIAL": hold},
        }},
    }


def test_cross_strategy_overlap_is_deduplicated_by_earliest_entry():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    contract["sources"] = [
        {"strategy_id": "a", "kind": "opportunities", "path": "unused"},
        {"strategy_id": "b", "kind": "opportunities", "path": "unused"},
    ]
    states = {
        "a": {"safety": safety(), "opportunities": {"a": opportunity("TEST", "2026-08-15", "token", "2026-08-15T10:00:00+00:00", 2.0)}},
        "b": {"safety": safety(), "opportunities": {"b": opportunity("TEST", "2026-08-15", "token", "2026-08-15T10:01:00+00:00", -1.0)}},
    }
    report = mod.build(contract, states, reference=NOW)
    assert report["strategy_lines"]["a"]["official_pnl_usd"] == 2.0
    assert report["strategy_lines"]["b"]["official_pnl_usd"] == -1.0
    assert report["deduplicated_official_hold"]["selected_economic_risks"] == 1
    assert report["deduplicated_official_hold"]["official_pnl_usd"] == 2.0
    assert report["overlap"]["groups_with_cross_strategy_overlap"] == 1
    assert report["overlap"]["excluded_alternative_rows"] == 1


def test_market_and_limit_are_not_double_counted():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    contract["sources"] = [{"strategy_id": "a", "kind": "opportunities", "path": "unused"}]
    row = opportunity("TEST", "2026-08-15", "token", "2026-08-15T10:00:00+00:00")
    row["execution_policies"]["LIMIT_IMPROVE_ONE_TICK"] = {
        "status": "FILLED", "entered_at_utc": "2026-08-15T10:02:00+00:00", "entry_total_cost_usd": 1.04,
        "exit_lanes": {"HOLD_OFFICIAL": {"status": "PENDING_OFFICIAL_SETTLEMENT"}},
    }
    report = mod.build(contract, {"a": {"safety": safety(), "opportunities": {"a": row}}}, reference=NOW)
    assert report["strategy_lines"]["a"]["selected_economic_risks"] == 1
    assert report["strategy_lines"]["a"]["invested_capital_usd"] == 1.05


def test_same_strategy_alternative_rows_are_deduplicated():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    contract["sources"] = [{"strategy_id": "a", "kind": "positions", "path": "unused"}]
    common = {
        "station": "TEST", "local_date": "2026-08-15", "token_id": "token",
        "entry_at_utc": "2026-08-15T10:00:00+00:00", "entry_total_cost_usd": 1.05,
        "official_settlement": None,
    }
    report = mod.build(contract, {"a": {"safety": safety(), "positions": {"one": common, "two": {**common, "entry_at_utc": "2026-08-15T10:01:00+00:00"}}}}, reference=NOW)
    assert report["strategy_lines"]["a"]["selected_economic_risks"] == 1
    assert report["strategy_lines"]["a"]["internally_excluded_alternative_rows"] == 1
    assert report["overlap"]["groups_with_cross_strategy_overlap"] == 0


def test_optional_future_cycle_is_explicitly_not_activated():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    contract["sources"] = [{"strategy_id": "future", "kind": "opportunities", "path": "unused", "optional": True}]
    report = mod.build(contract, {}, reference=NOW)
    assert report["source_status"] == [{"strategy_id": "future", "status": "OPTIONAL_NOT_ACTIVATED"}]
    assert report["deduplicated_official_hold"]["official_pnl_usd"] == 0


def test_installed_contract_declares_cycle6_as_optional_deduplicated_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(
        row for row in contract["sources"]
        if row["strategy_id"] == "cycle6_confirmed_transition_v1"
    )
    assert source == {
        "strategy_id": "cycle6_confirmed_transition_v1",
        "kind": "opportunities",
        "path": "outputs/weather_confirmed_transition_cycle6_v1/state.json",
        "optional": True,
    }


def test_installed_contract_declares_cycle6_rotation_as_separate_optional_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(
        row for row in contract["sources"]
        if row["strategy_id"] == "cycle6_confirmed_rotation_v1"
    )
    assert source == {
        "strategy_id": "cycle6_confirmed_rotation_v1",
        "kind": "opportunities",
        "path": "outputs/weather_confirmed_rotation_cycle6_v1/state.json",
        "optional": True,
    }


def test_installed_contract_declares_pre_rotation_lag_as_optional_deduplicated_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(row for row in contract["sources"] if row["strategy_id"] == "pre_rotation_market_lag_receiver_v1")
    assert source == {
        "strategy_id": "pre_rotation_market_lag_receiver_v1",
        "kind": "lag_receiver",
        "path": "outputs/pre_rotation_market_lag_receiver_v1/state.json",
        "optional": True,
    }


def test_installed_contract_declares_pre_rotation_lag_v2_as_separate_optional_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(row for row in contract["sources"] if row["strategy_id"] == "pre_rotation_market_lag_receiver_v2")
    assert source == {
        "strategy_id": "pre_rotation_market_lag_receiver_v2",
        "kind": "lag_receiver",
        "path": "outputs/pre_rotation_market_lag_receiver_v2/state.json",
        "optional": True,
    }


def test_installed_contract_declares_adaptive_minimum_as_optional_deduplicated_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(row for row in contract["sources"] if row["strategy_id"] == "adaptive_minimum_receiver_paper_v1")
    assert source == {
        "strategy_id": "adaptive_minimum_receiver_paper_v1",
        "kind": "opportunities",
        "path": "outputs/adaptive_minimum_receiver_paper_v1/state.json",
        "optional": True,
    }
    assert "ADAPTIVE_MINIMUM_MARKET" in contract["execution_policy_precedence"]


def test_installed_contract_declares_weather_first_bridge_as_optional_deduplicated_source():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    source = next(row for row in contract["sources"] if row["strategy_id"] == "weather_first_adaptive_bridge_v1")
    assert source == {
        "strategy_id": "weather_first_adaptive_bridge_v1",
        "kind": "opportunities",
        "path": "outputs/weather_first_adaptive_bridge_v1/state.json",
        "optional": True,
    }
    assert "WEATHER_FIRST_ADAPTIVE" in contract["execution_policy_precedence"]


def test_cycle4_hold_pnl_field_is_recognized():
    contract = mod.read_json(ROOT / "config/weather_strategy_economic_dedup_v1.json")
    contract["sources"] = [{"strategy_id": "cycle4", "kind": "cycle4", "path": "unused"}]
    position = {
        "station": "TEST", "local_date": "2026-08-15", "token_id": "token",
        "entry_at_utc": "2026-08-15T10:00:00+00:00", "entry_total_cost_usd": 1.05,
        "official_settlement": {"status": "PROVEN", "hold_pnl_after_entry_costs_usd": 3.0},
    }
    report = mod.build(contract, {"cycle4": {"safety": safety(), "active_positions": {}, "closed_positions": {"one": position}}}, reference=NOW)
    assert report["strategy_lines"]["cycle4"]["official_closed"] == 1
    assert report["strategy_lines"]["cycle4"]["official_pnl_usd"] == 3.0
