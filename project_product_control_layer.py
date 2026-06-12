from __future__ import annotations

"""Compatibility wrapper for the relocated product control layer helper module."""

from analysis import project_product_control_layer as _impl

globals().update({name: getattr(_impl, name) for name in dir(_impl) if not name.startswith("_")})
__all__ = list(getattr(_impl, "__all__", [name for name in dir(_impl) if not name.startswith("_")]))
