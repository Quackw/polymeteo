"""Compatibility module alias for bot route map helpers."""

import sys

from core import bot_route_maps as _impl

sys.modules[__name__] = _impl
