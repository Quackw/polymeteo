#!/usr/bin/env python3
"""Run the official Polymeteo automatic bot.

Default mode is paper. Live mode is guarded by env flags and requires a live
executor adapter; without them it records a blocked ledger row instead of
sending an order.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_auto_trading_bot import AutoBotConfig, load_auto_bot_config, run_auto_trading_bot  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["paper", "live"], default=None)
    parser.add_argument("--max-orders", type=int, default=None)
    parser.add_argument("--max-stake", type=float, default=None)
    args = parser.parse_args()

    cfg = load_auto_bot_config()
    if args.mode or args.max_orders or args.max_stake:
        cfg = AutoBotConfig(
            enabled=cfg.enabled,
            mode=args.mode or cfg.mode,
            max_stake_usd=args.max_stake if args.max_stake is not None else cfg.max_stake_usd,
            max_orders_per_run=args.max_orders if args.max_orders is not None else cfg.max_orders_per_run,
            allowed_sides=cfg.allowed_sides,
            live_trading_enabled=cfg.live_trading_enabled,
            live_confirm=cfg.live_confirm,
            live_max_stake_usd=cfg.live_max_stake_usd,
            live_base_stake_usd=cfg.live_base_stake_usd,
            live_strong_stake_usd=cfg.live_strong_stake_usd,
            live_min_order_size_shares=cfg.live_min_order_size_shares,
            live_strong_edge_pct=cfg.live_strong_edge_pct,
            live_strong_priority_score=cfg.live_strong_priority_score,
            live_daily_budget_usd=cfg.live_daily_budget_usd,
            live_total_budget_usd=cfg.live_total_budget_usd,
            live_max_orders_per_day=cfg.live_max_orders_per_day,
            live_max_signal_age_minutes=cfg.live_max_signal_age_minutes,
            live_min_abs_edge_pct=cfg.live_min_abs_edge_pct,
            live_require_high_priority=cfg.live_require_high_priority,
            live_allow_low_trust=cfg.live_allow_low_trust,
            live_allow_memory_trust_override=cfg.live_allow_memory_trust_override,
            live_require_runtime_healthy=cfg.live_require_runtime_healthy,
            live_max_runtime_cycle_age_seconds=cfg.live_max_runtime_cycle_age_seconds,
            live_kill_switch_path=cfg.live_kill_switch_path,
            live_loss_streak_stop_enabled=cfg.live_loss_streak_stop_enabled,
            live_max_consecutive_real_losses=cfg.live_max_consecutive_real_losses,
            live_loss_streak_report_path=cfg.live_loss_streak_report_path,
            notify_telegram_enabled=cfg.notify_telegram_enabled,
        )

    payload = run_auto_trading_bot(config=cfg)
    summary = payload.get("summary") or {}
    print(
        "auto_trading_bot "
        f"mode={payload.get('config', {}).get('mode')} "
        f"selected={summary.get('selected', 0)} "
        f"executed={summary.get('executed', 0)} "
        f"blocked={summary.get('blocked', 0)} "
        f"live_orders={summary.get('live_orders', 0)} "
        "report=reports/analysis/polymeteo_2_0_auto_bot.json"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
