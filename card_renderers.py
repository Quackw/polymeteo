"""Compatibility module alias for card rendering helpers."""

import sys

from core import card_renderers as _impl

sys.modules[__name__] = _impl
