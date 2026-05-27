#!/usr/bin/env python3
from __future__ import annotations

"""Refresh Taipei/RCSS Polymarket weather city-days from Gamma.

Evidence-only wrapper around the city-history refresh logic. It writes Taipei
research rows and raw event snapshots, but does not enable alerts or execution.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR
from scripts import refresh_shenzhen_market_history as base


SERIES_SLUG = "taipei-daily-weather"
CITY = "Taipei"
CITY_ALIASES = {"Taipei"}
DEFAULT_SINCE_DATE = date(2026, 3, 1)

RAW_EVENTS_PATH = BASE_DIR / "data" / "taipei" / "raw" / "polymarket_taipei_series_events.json"
REFRESH_CSV_PATH = BASE_DIR / "reports" / "analysis" / "taipei_market_history_refresh.csv"
REFRESH_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "taipei_market_history_refresh.md"


def _patch_base() -> None:
    base.SERIES_SLUG = SERIES_SLUG
    base.CITY = CITY
    base.CITY_ALIASES = CITY_ALIASES
    base.DEFAULT_SINCE_DATE = DEFAULT_SINCE_DATE
    base.RAW_EVENTS_PATH = RAW_EVENTS_PATH
    base.REFRESH_CSV_PATH = REFRESH_CSV_PATH
    base.REFRESH_REPORT_PATH = REFRESH_REPORT_PATH


def refresh_taipei_market_history(*, since_date: date = DEFAULT_SINCE_DATE):
    _patch_base()
    return base.refresh_shenzhen_market_history(since_date=since_date)


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh Taipei Gamma market history into local research datasets.")
    parser.add_argument("--since-date", type=date.fromisoformat, default=DEFAULT_SINCE_DATE)
    args = parser.parse_args()
    summary = refresh_taipei_market_history(since_date=args.since_date)
    print(
        "Taipei market history refresh OK: "
        f"events={summary['events_fetched']} "
        f"closed={summary['closed_city_days']} "
        f"after_since={summary['rows_after_since']} "
        f"latest={summary['latest_after_since']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
