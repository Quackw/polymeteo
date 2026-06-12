"""Compatibility module alias for trading logic helpers."""

import sys

from trading import project_trading as _impl

sys.modules[__name__] = _impl
