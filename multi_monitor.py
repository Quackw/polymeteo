#!/usr/bin/env python3
"""Compatibility wrapper for the legacy multi-city monitor."""

from legacy.multi_monitor import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.multi_monitor import main

    main()
