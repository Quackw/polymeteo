from __future__ import annotations

"""Compatibility wrapper for the relocated Paris Tmin forecast calibration module."""

from legacy import project_paris_tmin_forecast_calibration as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("_")})
__all__ = [name for name in dir(_impl) if not name.startswith("_")]
