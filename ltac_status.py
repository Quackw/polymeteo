"""Compatibility module alias for LTAC status helpers."""

import sys

from core import ltac_status as _impl

sys.modules[__name__] = _impl
