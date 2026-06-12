from __future__ import annotations

"""Compatibility wrapper for the relocated shadow-challenger helper module."""

from analysis import project_shadow_challenger as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("__")})
__all__ = list(getattr(_impl, "__all__", [name for name in dir(_impl) if not name.startswith("_")]))
