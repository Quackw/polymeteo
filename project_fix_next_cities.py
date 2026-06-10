from __future__ import annotations

"""Compatibility wrapper for the relocated fix-next city diagnostics module."""

from legacy import project_fix_next_cities as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("_")})
__all__ = [name for name in dir(_impl) if not name.startswith("_")]
