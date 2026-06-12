#!/usr/bin/env python3
"""Compatibility wrapper for the shadow-only automatic paper executor."""

import sys

from trading import project_auto_paper_executor as _impl


sys.modules[__name__] = _impl
