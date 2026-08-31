#!/usr/bin/env python3
"""Check live Polymarket orders and notify when an order becomes filled."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_trading_bot import load_auto_bot_config, run_live_order_fill_alert_watcher  # noqa: E402
from trading.project_auto_trading_bot import AUTO_BOT_FILL_ALERT_REPORT_JSON  # noqa: E402


def main() -> int:
    cfg = load_auto_bot_config()
    payload = run_live_order_fill_alert_watcher(config=cfg)
    summary = payload.get("summary") or {}
    print(
        "live_fill_alert_watcher "
        f"seen={summary.get('live_orders_seen', 0)} "
        f"checked={summary.get('checked', 0)} "
        f"fills_notified={summary.get('fills_notified', 0)} "
        f"errors={summary.get('errors', 0)} "
        f"report={AUTO_BOT_FILL_ALERT_REPORT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
