"""Compatibility module alias for city reply context helpers."""

import sys

from core import city_reply_context as _impl

sys.modules[__name__] = _impl
