from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def test_outcome_unit_is_read_only_economics_and_bounded():
    text=(ROOT/"deploy/systemd/weather-transition-v2-shadow-outcomes-v1.service").read_text()
    assert "build_transition_shadow_outcomes_v1.py" in text
    assert "official_weather_closeouts/latest.json" in text
    assert "CPUQuota=20%" in text and "MemoryMax=192M" in text
    for forbidden in ("operator_paper_portfolio","owner_replacement","--live","telegram","place-order"):
        assert forbidden not in text.lower()

def test_outcome_timer_is_not_hot_loop():
    text=(ROOT/"deploy/systemd/weather-transition-v2-shadow-outcomes-v1.timer").read_text()
    assert "OnUnitInactiveSec=15min" in text
