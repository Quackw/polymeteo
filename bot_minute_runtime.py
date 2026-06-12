"""Compatibility module alias for minute-runtime health helpers."""

import sys

from core import bot_minute_runtime as _impl

sys.modules[__name__] = _impl
