"""Compatibility module alias for bot runtime helper functions."""

import sys

from core import bot_runtime_helpers as _impl

sys.modules[__name__] = _impl
