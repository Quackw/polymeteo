#!/usr/bin/env python3
"""Compatibility wrapper for the relocated manual Polymarket weather probe."""

# ARCH_TAG: parked
# ARCH_ROLE: old import/CLI path for scripts/research/polymarket_weather_probe.py.

from __future__ import annotations

from scripts.research.polymarket_weather_probe import main


if __name__ == "__main__":
    raise SystemExit(main())
