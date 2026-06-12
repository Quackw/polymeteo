"""Compatibility module alias for city reply detailed presenter helpers."""

import sys

from core import city_reply_detailed_presenter as _impl

sys.modules[__name__] = _impl
