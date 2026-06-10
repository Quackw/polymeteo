"""Market context helpers for signal_alerter.

Pure helpers only: no runtime reads, no Telegram sends, no alert decisions.
"""

from __future__ import annotations

import math
import re
from typing import Any, Iterable, Mapping, Optional

from scripts.signal_alerter_formatting import _safe_float


def _numeric_outcome(value: Any) -> Optional[float]:
    match = re.search(r"-?\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return None
    return _safe_float(match.group(0))


def _ensure_market_label_unit(label: Any) -> str:
    text = str(label or "").strip()
    if not text:
        return "—"
    if "°C" in text or "°F" in text:
        return text
    if re.search(r"(?i)(^|[^A-ZА-Я])\d+(?:\.\d+)?\s*[CF](?:\b|$)", text):
        return text
    return f"{text}°C"


def _market_target(station_payload: Mapping[str, Any]) -> tuple[Optional[float], str]:
    """Pick the highest-probability numeric market bucket from persisted odds."""
    candidates = []
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if target is None or price_value is None:
                continue
            candidates.append((price_value, target, str(outcome)))

    if not candidates:
        return None, "—"

    _price, target, label = max(candidates, key=lambda row: row[0])
    return target, _ensure_market_label_unit(label)


def _market_target_with_price(station_payload: Mapping[str, Any]) -> tuple[Optional[float], str, Optional[float]]:
    """Pick the highest-probability numeric market bucket and preserve its price."""
    candidates = []
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if target is None or price_value is None:
                continue
            candidates.append((price_value, target, str(outcome)))

    if not candidates:
        return None, "—", None

    price, target, label = max(candidates, key=lambda row: row[0])
    return target, _ensure_market_label_unit(label), price


def _percent_value(value: Any) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    if abs(number) <= 1.0:
        return number * 100.0
    return number


def _nested_values(station_payload: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
    yield station_payload
    for key in (
        "last_signal_snapshot",
        "best_signal_snapshot",
        "last_edge_info",
        "live_snapshot",
        "last_card_snapshot",
        "last_quant_context",
        "quant_memory_info",
        "market_context",
        "signal_context",
    ):
        value = station_payload.get(key)
        if isinstance(value, Mapping):
            yield value


def _first_percent(station_payload: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for source in _nested_values(station_payload):
        for key in keys:
            value = _percent_value(source.get(key))
            if value is not None:
                return value
    return None


def _first_float_from_payload(station_payload: Mapping[str, Any], keys: Iterable[str]) -> Optional[float]:
    for source in _nested_values(station_payload):
        for key in keys:
            value = _safe_float(source.get(key))
            if value is not None:
                return value
    return None


def _market_price_for_target(station_payload: Mapping[str, Any], target: Optional[float]) -> tuple[Optional[float], str]:
    if target is None:
        return None, "—"
    for source_key in ("live_odds", "odds", "raw_tmr_odds"):
        odds = station_payload.get(source_key)
        if not isinstance(odds, Mapping):
            continue
        for outcome, price in odds.items():
            outcome_target = _numeric_outcome(outcome)
            price_value = _safe_float(price)
            if outcome_target is None or price_value is None:
                continue
            if abs(float(outcome_target) - float(target)) <= 0.05:
                return price_value, _ensure_market_label_unit(outcome)
    return None, "—"


def _round_half_up_bucket(value: Any) -> Optional[float]:
    number = _safe_float(value)
    if number is None:
        return None
    if number >= 0:
        return float(math.floor(number + 0.5))
    return float(math.ceil(number - 0.5))


def _is_exact_bucket_label(label: Any) -> bool:
    text = str(label or "").strip().lower()
    if not text or text == "—":
        return False
    tail_markers = (">", "<", "≥", "≤", "above", "below", "higher", "lower", "or more", "or less", "+")
    return not any(marker in text for marker in tail_markers)


def _thermal_watch_market_context(station_payload: Mapping[str, Any]) -> dict[str, Any]:
    target = _first_float_from_payload(
        station_payload,
        ("target_strike", "market_strike", "target_strike_c", "market_target_c"),
    )
    target_label = "—"
    market_price = None
    if target is not None:
        market_price, target_label = _market_price_for_target(station_payload, target)
    if target is None or market_price is None:
        fallback_target, fallback_label, fallback_price = _market_target_with_price(station_payload)
        if target is None:
            target = fallback_target
            target_label = fallback_label
        if market_price is None:
            market_price = fallback_price
            if target_label == "—":
                target_label = fallback_label

    market_implied = _first_percent(
        station_payload,
        ("market_implied_prob", "implied_prob", "polymarket_implied_prob", "market_prob"),
    )
    if market_implied is None and market_price is not None:
        market_implied = _percent_value(market_price)

    bot_true_prob = _first_percent(
        station_payload,
        (
            "bot_true_prob",
            "true_prob",
            "quant_memory_probability_pct",
            "quant_prob",
            "probability_pct",
        ),
    )
    edge_pct = _first_percent(station_payload, ("edge_pct", "quant_market_edge_pct", "edge"))
    if edge_pct is None and bot_true_prob is not None and market_implied is not None:
        edge_pct = bot_true_prob - market_implied

    return {
        "target_strike": target,
        "target_label": target_label,
        "market_price": market_price,
        "market_implied_prob": market_implied,
        "bot_true_prob": bot_true_prob,
        "edge_pct": edge_pct,
        "active_market": market_price is not None or market_implied is not None,
    }
