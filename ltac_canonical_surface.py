"""Compatibility module alias for LTAC canonical surface helpers."""

import sys

from core import ltac_canonical_surface as _impl

sys.modules[__name__] = _impl
