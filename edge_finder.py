#!/usr/bin/env python3
"""Compatibility wrapper for the legacy edge-finder entrypoint."""

from legacy.edge_finder import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.edge_finder import main

    main()
