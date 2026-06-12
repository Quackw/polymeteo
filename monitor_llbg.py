#!/usr/bin/env python3
"""Compatibility wrapper for the legacy LLBG monitor."""

from legacy.monitor_llbg import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.monitor_llbg import main

    main()
