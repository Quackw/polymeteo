"""Compatibility module alias for LTAC provider helpers."""

import sys

from core import ltac_provider as _impl

sys.modules[__name__] = _impl
