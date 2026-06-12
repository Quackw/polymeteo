from __future__ import annotations

"""Compatibility wrapper for the relocated cloud-timing helper module."""

from analysis import project_cloud_timing as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("__")})
__all__ = list(getattr(_impl, "__all__", [name for name in dir(_impl) if not name.startswith("_")]))
