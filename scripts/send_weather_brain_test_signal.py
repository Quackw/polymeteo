#!/usr/bin/env python3
"""Manual weather-brain Telegram delivery test.

Dry-run by default. Pass ``--send`` to actually call the watcher route.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import weather_brain_pre_flip_telegram_watcher as watcher


def build_message() -> str:
    return (
        "TEST: Strategic weather signal\n\n"
        "This is a delivery test for the new-head Telegram route.\n"
        "It should reach every chat that has already sent /start to the bot.\n\n"
        "No orders. No live. Telegram delivery check only."
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--send",
        action="store_true",
        help="Actually send the test message through the configured watcher route.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    message = build_message()
    if not args.send:
        print(
            json.dumps(
                {
                    "dry_run": True,
                    "would_send": True,
                    "message": message,
                    "orders_sent": 0,
                    "live_flags_changed": False,
                    "risk_limits_changed": False,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
        return 0
    result = dict(watcher.send_notification(message))
    result.setdefault("dry_run", False)
    result.setdefault("orders_sent", 0)
    result.setdefault("live_flags_changed", False)
    result.setdefault("risk_limits_changed", False)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
