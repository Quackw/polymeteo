from work.build_transition_city_readiness_v2 import GROUPS


def test_readiness_groups_keep_history_separate_from_forecast() -> None:
    assert "forecast_tmax" in GROUPS["forecast"]
    assert "historical_reheat_context" in GROUPS["history"]
    assert GROUPS["forecast"].isdisjoint(GROUPS["history"])
