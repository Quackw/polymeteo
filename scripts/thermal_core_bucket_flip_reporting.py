"""Reporting helpers for thermal-core bucket-flip paper strategy.

This module is deliberately read-only: it only annotates and aggregates rows
that are already produced by watch/simulator/exit monitor layers.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence


ASIA_PREFIXES = (
    "RJ",  # Japan
    "RK",  # Korea
    "RO",  # Okinawa
    "RC",  # Taiwan
    "Z",  # China / Hong Kong / Macau
    "V",  # South and Southeast Asia
    "W",  # Maritime Southeast Asia
    "O",  # Middle East
    "LL",  # Israel
    "LT",  # Turkey
)


def region_for_icao(value: Any) -> str:
    icao = str(value or "").upper().strip()
    if not icao:
        return "unknown"
    if icao.startswith(ASIA_PREFIXES):
        return "Asia"
    if icao.startswith(("E", "L", "U")):
        return "Europe"
    if icao.startswith(("K", "C", "M", "T")):
        return "North America"
    if icao.startswith(("S",)):
        return "South America"
    if icao.startswith(("F", "D", "G", "H")):
        return "Africa"
    if icao.startswith(("Y", "N")):
        return "Oceania"
    return "other"


def counter_dict(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, int]:
    return dict(Counter(str(row.get(key) or "unknown") for row in rows))


def city_key(row: Mapping[str, Any]) -> str:
    icao = str(row.get("icao") or "").upper()
    city = str(row.get("city") or icao or "unknown")
    return f"{city}/{icao}" if icao and icao not in city else city


def safe_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def performance_row(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    pnl = sum(safe_float(row.get("paper_pnl_usd")) for row in closed)
    wins = sum(1 for row in closed if safe_float(row.get("paper_pnl_usd")) > 0)
    losses = len(closed) - wins
    return {
        "plans": len(rows),
        "closed": len(closed),
        "pending": len(rows) - len(closed),
        "wins": wins,
        "losses_or_flat": losses,
        "win_rate_closed": round(wins / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(pnl, 4),
    }


def grouped_performance(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get(key) or "unknown"), []).append(row)
    return {name: performance_row(values) for name, values in sorted(grouped.items())}


def city_performance(rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(city_key(row), []).append(row)
    return {name: performance_row(values) for name, values in sorted(grouped.items())}
