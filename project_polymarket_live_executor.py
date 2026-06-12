#!/usr/bin/env python3
"""Compatibility wrapper for the guarded Polymarket live execution adapter."""

import sys

from trading import project_polymarket_live_executor as _impl


sys.modules[__name__] = _impl
