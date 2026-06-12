#!/usr/bin/env python3
"""Compatibility wrapper for the legacy night runner entrypoint."""

import sys

from legacy import night_runner as _impl


if __name__ != "__main__":
    sys.modules[__name__] = _impl
else:
    _impl.main()
