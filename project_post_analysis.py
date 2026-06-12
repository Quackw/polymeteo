from __future__ import annotations

"""Compatibility wrapper for the relocated post-analysis helper module."""

import sys


try:
    from analysis import project_post_analysis as _impl
except ModuleNotFoundError:
    SERVER_SAFE_COLLECTOR_ONLY = True

    def explain_boundary_day(*_args, **_kwargs):
        return ""

    def explain_forecast_day(*_args, **_kwargs):
        return ""

    def summarize_recent_boundary_days(*_args, **_kwargs):
        return []

    def summarize_recent_post_analysis(*_args, **_kwargs):
        return []

    __all__ = [
        "SERVER_SAFE_COLLECTOR_ONLY",
        "explain_boundary_day",
        "explain_forecast_day",
        "summarize_recent_boundary_days",
        "summarize_recent_post_analysis",
    ]
else:
    sys.modules[__name__] = _impl
