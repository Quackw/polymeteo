"""Compatibility module alias for city reply presenter helpers."""

import sys

from core import city_reply_presenter as _impl

sys.modules[__name__] = _impl
