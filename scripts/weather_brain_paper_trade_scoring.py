"""Outcome and PnL helpers for weather-brain paper simulation.

This module only scores an already-selected paper row against truth. It does
not assign permissions, alter gates, or participate in TG/live decisions.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_paper_trade_io import bucket_int


def paper_outcome(row: Mapping[str, Any], truth: Mapping[str, Any]) -> tuple[str, bool | None]:
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    side = str(row.get("side") or "").upper()
    if strategy_bucket is None:
        return "paper_not_simulated_no_bucket", None
    if not truth or truth_bucket is None or str(truth.get("audit_verdict") or "") == "pending_truth":
        return "paper_pending_truth", None
    if side == "YES":
        win = truth_bucket == strategy_bucket
    elif side == "NO":
        win = truth_bucket != strategy_bucket
    else:
        return "paper_not_simulated_no_side", None
    return ("paper_win" if win else "paper_loss", win)


def pnl_for(*, win: bool | None, price: float, side: str, stake_usd: float = 1.0) -> float | None:
    if win is None:
        return None
    if side not in {"YES", "NO"}:
        return None
    shares = stake_usd / price
    exit_price = 1.0 if win else 0.0
    return round(shares * (exit_price - price), 4)
