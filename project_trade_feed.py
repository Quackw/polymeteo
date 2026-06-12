"""Compatibility wrapper for trade-feed export helpers."""

import sys

try:
    from trading import project_trade_feed as _impl
except ModuleNotFoundError:
    def export_trade_feed(*_args, **_kwargs):
        return {
            "status": "disabled",
            "reason": "server_safe_collector_only",
        }
else:
    sys.modules[__name__] = _impl
