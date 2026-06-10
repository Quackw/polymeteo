from __future__ import annotations

"""Compatibility wrapper for the relocated Moscow live archive helper."""

from legacy import project_moscow_live_archive as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("_")})
__all__ = [name for name in dir(_impl) if not name.startswith("_")]
