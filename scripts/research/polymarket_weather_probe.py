#!/usr/bin/env python3
"""
ARCH_TAG: manual_tool
ARCH_ROLE: standalone Polymarket weather probe for manual odds inspection.

Not connected to Telegram, runner, live gates, risk limits, or order placement.
It is run manually and prints odds by slug or by city/date.
"""

from __future__ import annotations

import argparse
from datetime import date

from market.project_polymarket_client import fetch_weather_event, fetch_weather_event_by_slug


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch Polymarket weather event odds without touching the Telegram bot.")
    parser.add_argument("--slug", help="Full Polymarket event slug")
    parser.add_argument("--city", help="City slug, e.g. moscow, tokyo, tel-aviv")
    parser.add_argument("--date", type=_parse_date, help="Market local date, YYYY-MM-DD")
    args = parser.parse_args()

    if args.slug:
        snapshot = fetch_weather_event_by_slug(args.slug)
    elif args.city and args.date:
        snapshot = fetch_weather_event(args.city, args.date)
    else:
        parser.error("Use either --slug or --city plus --date")

    print(f"slug: {snapshot.slug}")
    print(f"url: {snapshot.event_url}")
    if snapshot.error:
        print(f"error: {snapshot.error}")
        return 1

    if snapshot.title:
        print(f"title: {snapshot.title}")
    if snapshot.volume is not None:
        print(f"volume: {snapshot.volume}")
    if snapshot.liquidity is not None:
        print(f"liquidity: {snapshot.liquidity}")

    print("outcomes:")
    for label, price in sorted(snapshot.outcomes.items(), key=lambda item: -item[1]):
        print(f"  {label}: {price:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
