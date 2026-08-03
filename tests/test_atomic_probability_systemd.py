from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_atomic_probability_service_is_shadow_only_and_hardened() -> None:
    text = (ROOT / "deploy/systemd/weather-atomic-probability-passport.service").read_text()
    assert "scripts/build_atomic_probability_passport.py" in text
    assert "outputs/temperature_ladder_books/latest.json" in text
    assert "outputs/atomic_probability_passport" in text
    assert "ProtectSystem=strict" in text
    assert "NoNewPrivileges=true" in text
    assert "telegram" not in text.lower()
    assert "order" not in text.lower()


def test_atomic_probability_timer_is_bounded() -> None:
    text = (ROOT / "deploy/systemd/weather-atomic-probability-passport.timer").read_text()
    assert "OnUnitActiveSec=2min" in text
    assert "Unit=weather-atomic-probability-passport.service" in text
