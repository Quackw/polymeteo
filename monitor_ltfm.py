#!/usr/bin/env python3
"""Compatibility wrapper for the legacy LTFM monitor."""

from legacy.monitor_ltfm import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.monitor_ltfm import main

    main()
