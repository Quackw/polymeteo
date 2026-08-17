from datetime import datetime, timezone
from pathlib import Path

from work import audit_paper_execution_compatibility_v1 as mod

ROOT = Path(__file__).resolve().parents[1]


def test_audit_proves_arithmetic_and_preserves_policy_differences():
    atomic = {"capture_generation_id": "g1", "events": [{"market_ladder": [{
        "asks_top": [{"price": .04, "size": 500}],
        "bids_top": [{"price": .03, "size": 500}],
        "book_hash": "book", "captured_at_utc": "2026-08-17T10:00:00Z",
    }]}]}
    result = mod.build(
        atomic,
        mod.read_json(ROOT / "config/weather_confirmed_transition_cycle6_v1.json"),
        mod.read_json(ROOT / "config/weather_confirmed_rotation_cycle6_v1.json"),
        mod.read_json(ROOT / "config/pre_rotation_market_lag_receiver_v1.json"),
        reference=datetime(2026, 8, 17, 11, tzinfo=timezone.utc),
    )
    assert result["arithmetic"]["status"] == "PROVEN"
    assert result["arithmetic"]["mismatches"] == []
    assert result["policy_matrix"]["weather_confirmed_transition_cycle6_v1"]["stake_usd"] == 1
    assert result["policy_matrix"]["weather_confirmed_rotation_cycle6_v1"]["stake_usd"] == 10
    assert result["policy_matrix"]["pre_rotation_market_lag_receiver_v1"]["tp_requires_target_reached"] is False
    assert "strategy_selection" in result["not_unified"]
    assert result["safety"]["orders_sent"] is False
