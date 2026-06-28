from __future__ import annotations

from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "weather_market_inertia_early_capture_loop.sh"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_early_capture_loop_is_read_only_by_design() -> None:
    text = script_text()

    assert "weather_market_inertia_daytime_trigger.sh" in text
    assert "never enables live/TG/risk" in text
    assert "never places orders" in text
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_INTERVAL_SEC" in text
    assert "POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS" in text


def test_early_capture_loop_has_load_guard_and_finite_default() -> None:
    text = script_text()

    assert 'MAX_RUNS="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_RUNS:-36}"' in text
    assert 'MAX_LOAD_1M="${POLYMETEO_MARKET_INERTIA_EARLY_CAPTURE_MAX_LOAD_1M:-2.00}"' in text
    assert "os.getloadavg()" in text
    assert "skipped_high_load" in text


def test_early_capture_loop_keeps_operator_control() -> None:
    text = script_text()

    assert "systemctl" not in text
    assert "crontab" not in text
    assert "telegram" not in text.lower()
    assert "POLYMETEO_LIVE_TRADING_ENABLED" not in text
