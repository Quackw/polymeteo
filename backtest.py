#!/usr/bin/env python3
"""Compatibility wrapper for the legacy backtest entrypoint."""

from legacy.backtest import *  # noqa: F401,F403


if __name__ == "__main__":
    from legacy.backtest import main

    main()
