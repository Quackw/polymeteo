from __future__ import annotations

"""Compatibility wrapper for the relocated performance helper module."""

import sys


try:
    from analysis import project_performance as _impl
except ModuleNotFoundError:
    SERVER_SAFE_COLLECTOR_ONLY = True

    def summarize_network_performance(*_args, **_kwargs):
        return {}

    def summarize_station_performance(*_args, **_kwargs):
        return {}

    __all__ = [
        "SERVER_SAFE_COLLECTOR_ONLY",
        "summarize_network_performance",
        "summarize_station_performance",
    ]
else:
    sys.modules[__name__] = _impl
