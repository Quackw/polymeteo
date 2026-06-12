"""Compatibility module alias for shared text formatting helpers."""

import sys

from core import text_formatters as _impl

sys.modules[__name__] = _impl
