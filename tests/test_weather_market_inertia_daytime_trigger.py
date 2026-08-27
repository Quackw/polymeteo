from __future__ import annotations

from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "weather_market_inertia_daytime_trigger.sh"


def script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_daytime_trigger_refreshes_truth_unless_fast_quote_skip_is_allowed() -> None:
    text = script_text()

    assert 'CODE_ROOT="${POLYMETEO_CODE_ROOT:-/opt/polymeteo_releases/current}"' in text
    assert 'PERSISTENT_ROOT="${POLYMETEO_PERSISTENT_ROOT:-/opt/polymeteo_executor}"' in text
    assert 'TRUTH_AUDIT="${CODE_ROOT}/scripts/weather_brain_truth_audit.py"' in text
    assert 'TRUTH_AUDIT_GATE="${CODE_ROOT}/scripts/run_weather_brain_truth_audit_if_inputs_changed.py"' in text
    assert 'RUN_TRUTH_AUDIT="${POLYMETEO_MARKET_INERTIA_RUN_TRUTH_AUDIT:-auto}"' in text
    assert '[[ "${audit_mode}" == "1" || ( "${audit_mode}" == "auto" && "${mode}" != "fast_quote" ) ]]' in text
    assert 'weather_market_inertia_daytime_trigger truth_audit_skip mode=${mode}' in text
    assert 'python3 "${truth_gate}" --audit "${truth_audit}"' in text
    assert 'python3 "${runner}" --mode "${mode}"' in text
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
