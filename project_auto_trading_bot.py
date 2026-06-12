#!/usr/bin/env python3
"""Compatibility wrapper for the official Polymeteo automatic trading bot core."""

import sys

from trading import project_auto_trading_bot as _impl


sys.modules[__name__] = _impl
