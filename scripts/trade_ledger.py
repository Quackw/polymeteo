#!/usr/bin/env python3
"""Virtual dry-run trade ledger for Polymeteo signals.

This module is intentionally execution-agnostic: it records only virtual paper
trades that already passed upstream gates. The live bot can import
``log_signal_if_actionable`` later, while operators can also append a single
trade from the CLI during dry runs.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

try:
    from project_paths import data_file
except ModuleNotFoundError:  # pragma: no cover - direct script execution.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import data_file


LEDGER_PATH = data_file("dry_run_ledger.jsonl")
DEFAULT_VIRTUAL_RISK_USD = 100.0
MIN_EXECUTABLE_PRICE = 0.01
MAX_EXECUTABLE_PRICE = 0.99


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result:
        return None
    return result


def _normalize_position(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text not in {"YES", "NO"}:
        raise ValueError("position must be YES or NO")
    return text


def _normalize_city(value: Any) -> str:
    city = str(value or "").strip().upper()
    if not city:
        raise ValueError("city/ICAO is required")
    return city


def _trade_id(record: Mapping[str, Any]) -> str:
    raw = "|".join(
        str(record.get(key, ""))
        for key in ("timestamp", "city", "strike", "position", "implied_prob", "bot_prob")
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def build_virtual_trade_record(
    *,
    city: str,
    strike: float,
    position: str,
    implied_prob: float,
    bot_prob: float,
    virtual_risk: float = DEFAULT_VIRTUAL_RISK_USD,
    timestamp: Optional[str] = None,
    contract_label: Optional[str] = None,
    target_local_date: Optional[str] = None,
    source: Optional[str] = None,
    metadata: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Build the canonical dry-run ledger row."""
    city_code = _normalize_city(city)
    side = _normalize_position(position)
    strike_value = _safe_float(strike)
    implied = _safe_float(implied_prob)
    bot = _safe_float(bot_prob)
    risk = _safe_float(virtual_risk)

    if strike_value is None:
        raise ValueError("strike must be numeric")
    if implied is None or not (MIN_EXECUTABLE_PRICE <= implied <= MAX_EXECUTABLE_PRICE):
        raise ValueError("implied_prob must be executable, between 0.01 and 0.99")
    if bot is None or not (0.0 <= bot <= 1.0):
        raise ValueError("bot_prob must be between 0.0 and 1.0")
    if risk is None or risk <= 0:
        raise ValueError("virtual_risk must be positive")

    record = {
        "timestamp": timestamp or _utc_now_iso(),
        "city": city_code,
        "strike": float(strike_value),
        "position": side,
        "implied_prob": round(float(implied), 4),
        "bot_prob": round(float(bot), 4),
        "virtual_risk": round(float(risk), 2),
    }
    if contract_label:
        record["contract_label"] = str(contract_label)
    if target_local_date:
        record["target_local_date"] = str(target_local_date)
    if source:
        record["source"] = str(source)
    if metadata:
        record["metadata"] = dict(metadata)
    return record


def append_virtual_trade(record: Mapping[str, Any], ledger_path: Path = LEDGER_PATH) -> dict[str, Any]:
    """Append one validated virtual trade to ``dry_run_ledger.jsonl``."""
    row = build_virtual_trade_record(
        city=str(record.get("city") or ""),
        strike=float(record.get("strike")),
        position=str(record.get("position") or ""),
        implied_prob=float(record.get("implied_prob")),
        bot_prob=float(record.get("bot_prob")),
        virtual_risk=float(record.get("virtual_risk", DEFAULT_VIRTUAL_RISK_USD)),
        timestamp=str(record.get("timestamp") or "") or None,
        contract_label=record.get("contract_label"),
        target_local_date=record.get("target_local_date"),
        source=record.get("source"),
        metadata=record.get("metadata") if isinstance(record.get("metadata"), Mapping) else None,
    )
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return row


def infer_position_from_yes_prob(
    *,
    city: str,
    strike: float,
    market_yes_prob: float,
    bot_yes_prob: float,
    virtual_risk: float = DEFAULT_VIRTUAL_RISK_USD,
    timestamp: Optional[str] = None,
) -> dict[str, Any]:
    """Convert YES-prob edge into a ledger-ready YES/NO position."""
    market_yes = _safe_float(market_yes_prob)
    bot_yes = _safe_float(bot_yes_prob)
    if market_yes is None or bot_yes is None:
        raise ValueError("market_yes_prob and bot_yes_prob are required")
    if abs(bot_yes - market_yes) <= 0:
        position = "YES"
        implied = market_yes
        bot = bot_yes
    elif bot_yes > market_yes:
        position = "YES"
        implied = market_yes
        bot = bot_yes
    else:
        position = "NO"
        implied = 1.0 - market_yes
        bot = 1.0 - bot_yes
    return build_virtual_trade_record(
        city=city,
        strike=strike,
        position=position,
        implied_prob=implied,
        bot_prob=bot,
        virtual_risk=virtual_risk,
        timestamp=timestamp,
    )


def log_signal_if_actionable(
    signal: Mapping[str, Any],
    *,
    ledger_path: Path = LEDGER_PATH,
    min_edge: float = 0.15,
    default_virtual_risk: float = DEFAULT_VIRTUAL_RISK_USD,
) -> Optional[dict[str, Any]]:
    """Log a signal only after Sanity, Temporal, and Edge gates pass.

    Expected signal keys:
    ``city``, ``strike``, ``market_yes_prob``, ``bot_yes_prob``,
    ``sanity_gate_passed``, ``temporal_gate_passed``.
    """
    sanity_ok = bool(signal.get("sanity_gate_passed"))
    temporal_ok = bool(signal.get("temporal_gate_passed", True))
    market_yes = _safe_float(signal.get("market_yes_prob"))
    bot_yes = _safe_float(signal.get("bot_yes_prob"))
    if not sanity_ok or not temporal_ok or market_yes is None or bot_yes is None:
        return None
    if abs(float(bot_yes) - float(market_yes)) <= float(min_edge):
        return None

    record = infer_position_from_yes_prob(
        city=str(signal.get("city") or ""),
        strike=float(signal.get("strike")),
        market_yes_prob=float(market_yes),
        bot_yes_prob=float(bot_yes),
        virtual_risk=float(signal.get("virtual_risk", default_virtual_risk)),
        timestamp=signal.get("timestamp"),
    )
    return append_virtual_trade(record, ledger_path=ledger_path)


def main() -> int:
    parser = argparse.ArgumentParser(description="Append one virtual Polymeteo dry-run trade.")
    parser.add_argument("--city", required=True, help="ICAO code, e.g. LFPG")
    parser.add_argument("--strike", required=True, type=float)
    parser.add_argument("--position", required=True, choices=["YES", "NO"])
    parser.add_argument("--implied-prob", required=True, type=float)
    parser.add_argument("--bot-prob", required=True, type=float)
    parser.add_argument("--virtual-risk", type=float, default=DEFAULT_VIRTUAL_RISK_USD)
    args = parser.parse_args()

    record = append_virtual_trade(
        {
            "city": args.city,
            "strike": args.strike,
            "position": args.position,
            "implied_prob": args.implied_prob,
            "bot_prob": args.bot_prob,
            "virtual_risk": args.virtual_risk,
        }
    )
    print(json.dumps({"logged": True, "trade_id": _trade_id(record), "record": record}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
