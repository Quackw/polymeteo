from __future__ import annotations

"""Compatibility wrapper for the relocated Paris Tmin settlement verification module."""

from legacy import project_paris_tmin_settlement_verification as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("_")})
__all__ = [name for name in dir(_impl) if not name.startswith("_")]
