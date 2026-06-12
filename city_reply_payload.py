"""Compatibility module alias for city reply payload helpers."""

import sys

from core import city_reply_payload as _impl

sys.modules[__name__] = _impl
