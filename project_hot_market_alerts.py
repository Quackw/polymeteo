"""Compatibility wrapper for hot-market alert helpers."""

import sys


try:
    from trading import project_hot_market_alerts as _impl
except ModuleNotFoundError:
    SERVER_SAFE_COLLECTOR_ONLY = True

    def build_hot_market_signal(**_kwargs):
        return {
            "status": "disabled",
            "reason": "server_safe_collector_only",
            "watch_window_active": False,
            "threshold_pressure_band": "disabled",
        }

    def should_emit_preconfirmation_alert(*_args, **_kwargs):
        return False

    def build_preconfirmation_alert_payload(*_args, **_kwargs):
        return {
            "status": "disabled",
            "reason": "server_safe_collector_only",
            "text": "",
        }

    __all__ = [
        "SERVER_SAFE_COLLECTOR_ONLY",
        "build_hot_market_signal",
        "build_preconfirmation_alert_payload",
        "should_emit_preconfirmation_alert",
    ]
else:
    sys.modules[__name__] = _impl
