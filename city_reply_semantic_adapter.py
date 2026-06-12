"""Compatibility module alias for city reply semantic helpers."""

import sys

from core import city_reply_semantic_adapter as _impl

sys.modules[__name__] = _impl
