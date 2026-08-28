from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_official_closeout_and_causal_comparison_are_paper_shadow_units():
    closeout = (
        ROOT / "deploy/systemd/weather-official-closeout-shadow.service"
    ).read_text(encoding="utf-8")
    comparison = (
        ROOT / "deploy/systemd/weather-v11-v12-causal-comparison.service"
    ).read_text(encoding="utf-8")
    forward = (
        ROOT / "deploy/systemd/weather-post-peak-upper-no-v11-forward.service"
    ).read_text(encoding="utf-8")
    assert "build_official_weather_closeouts.py" in closeout
    assert "--state /opt/weather-hunt/new-chat/outputs/airport_degree_transition_shadow_v1/state.json" in closeout
    assert "--request-manifest /opt/weather-hunt/new-chat/config/screenshot_control_official_closeouts.json" in closeout
    assert "--request-manifest /opt/weather-hunt/new-chat/config/station_peak_profile_backfill.json" in closeout
    assert closeout.count("--request-manifest") == 2
    assert "/opt/weather-hunt/new-chat/config/station_peak_profile_backfill.json" in closeout
    assert "--observation-board /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in closeout
    assert "--event-source-contract /opt/weather-hunt/state/server68/outputs/settlement_source_identity_runtime_v1/latest.json" in closeout
    assert "/opt/weather-hunt/state/server68/outputs/settlement_source_identity_runtime_v1/latest.json" in closeout
    assert "--market-settlement-cache /opt/weather-hunt/new-chat/outputs/pair_market_settlement_cache.json" in closeout
    assert "/opt/weather-hunt/new-chat/outputs/pair_market_settlement_cache.json" in closeout
    assert closeout.count("--market-replay-report") == 5
    assert "polymarket_day_ladder_replay_2026-07-30_screenshot-18-official.json" in closeout
    assert "polymarket_day_ladder_replay_2026-07-31_screenshot-18-official.json" in closeout
    assert "-/opt/weather-hunt/new-chat/outputs/airport_degree_transition_shadow_v1/state.json" in closeout
    assert "MemoryMax=256M" in closeout
    assert "OnSuccess=weather-transition-forward-model-context-v1.service" in closeout
    assert "InaccessiblePaths=/root/.ssh /root/.config" in closeout
    assert "post_peak_upper-no-v11-forward" not in closeout
    assert "compare_v11_v12_causal.py" in comparison
    assert "PrivateNetwork=true" in comparison
    assert "--official-weather-closeouts" in forward
    assert "orders" not in closeout.lower()
    assert "telegram" not in closeout.lower()
