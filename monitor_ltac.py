#!/usr/bin/env python3
"""Compatibility wrapper for the legacy LTAC monitor."""

from legacy.monitor_ltac import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.monitor_ltac import main

    main()
