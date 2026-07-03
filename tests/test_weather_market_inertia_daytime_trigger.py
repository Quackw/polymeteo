from __future__ import annotations

from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "weather_market_inertia_daytime_trigger.sh"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_daytime_trigger_refreshes_truth_before_runner() -> None:
    text = script_text()

    assert 'TRUTH_AUDIT="${ROOT_DIR}/scripts/weather_brain_truth_audit.py"' in text
    assert "python3 '${TRUTH_AUDIT}' && python3 '${RUNNER}' --mode '${RUNNER_MODE}'" in text
    assert "flock -n" in text
    assert 'RUNNER_MODE="${POLYMETEO_MARKET_INERTIA_DAYTIME_RUNNER_MODE:-full}"' in text


def test_daytime_trigger_does_not_touch_live_or_orders() -> None:
    text = script_text().lower()

    assert "telegram" not in text
    assert "place_order" not in text
    assert "submit_order" not in text
    assert "clob" not in text
    assert "live_trading" not in text
    assert "risk_limit_usd" not in text
    assert "max_position" not in text
    assert "systemctl" not in text
