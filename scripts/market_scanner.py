#!/usr/bin/env python3
from __future__ import annotations

"""
Shadow-only Polymarket anomaly scanner.

Finds YES contracts below a configurable price where the latest Polymeteo
forecast still securely supports the contract outcome. This script is read-only:
it fetches Gamma market data and reads local runtime state, but it never places
orders and never mutates live files.
"""

import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import fetch_weather_event, normalize_temperature_outcome
from project_paths import BASE_DIR, data_file


DEFAULT_ACTIVE_CITY_SLUGS = {
    "LLBG": "tel-aviv",
    "LTFM": "istanbul",
    "UUWW": "moscow",
    "LTAC": "ankara",
    "EGLC": "london",
    "KATL": "atlanta",
    "KHOU": "houston",
    "KORD": "chicago",
    "KMIA": "miami",
    "ZUUU": "chengdu",
    "ZSQD": "qingdao",
    "RCSS": "taipei",
}
DEFAULT_PRICE_CEILING = 0.80
DEFAULT_EDGE_BUFFER_C = 0.50
DEFAULT_EXACT_MARGIN_C = 0.20


@dataclass(frozen=True)
class ForecastPoint:
    icao: str
    base_tmax: float
    source: str
    date_label: str = ""


@dataclass(frozen=True)
class MarketAnomaly:
    icao: str
    city_slug: str
    contract: str
    price: float
    forecast: float
    edge_gap_c: float
    volume: Optional[float]
    liquidity: Optional[float]
    event_url: str


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?", "nan", "NaN"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _load_active_icaos() -> List[str]:
    """Prefer operator watch state, then fall back to the known active set."""
    path = BASE_DIR / "runtime" / "manual_operator_console_state.json"
    payload = _read_json(path)
    ordered: List[str] = []
    if isinstance(payload, Mapping):
        for key in ("manual_watch_icaos", "diagnostic_watch_icaos"):
            for icao in payload.get(key) or []:
                code = str(icao or "").strip().upper()
                if code in DEFAULT_ACTIVE_CITY_SLUGS and code not in ordered:
                    ordered.append(code)
    for code in DEFAULT_ACTIVE_CITY_SLUGS:
        if code not in ordered:
            ordered.append(code)
    return ordered


def _latest_forecast_from_history(icao: str) -> Optional[ForecastPoint]:
    path = BASE_DIR / "forecast_history.json"
    payload = _read_json(path)
    if not isinstance(payload, Mapping):
        return None
    rows = payload.get(icao)
    if not isinstance(rows, list):
        return None
    for row in reversed(rows):
        if not isinstance(row, Mapping):
            continue
        for key in ("predicted_max", "forecast_max", "forecast_max_c", "display_tmax", "final_max"):
            value = _safe_float(row.get(key))
            if value is not None:
                return ForecastPoint(
                    icao=icao,
                    base_tmax=float(value),
                    source=f"forecast_history.{key}",
                    date_label=str(row.get("date") or row.get("date_local") or ""),
                )
    return None


def _latest_forecast_from_day_state(icao: str) -> Optional[ForecastPoint]:
    path = data_file("day_state.json")
    payload = _read_json(path)
    if not isinstance(payload, Mapping) or not isinstance(payload.get(icao), Mapping):
        return None
    station = payload[icao]
    for container_key in ("last_temperature_contract", "last_forecast_decision", "last_day_state_info"):
        container = station.get(container_key)
        if not isinstance(container, Mapping):
            continue
        for key in ("display_tmax", "forecast_max", "final_max", "predicted_max"):
            value = _safe_float(container.get(key))
            if value is not None:
                return ForecastPoint(icao=icao, base_tmax=float(value), source=f"day_state.{container_key}.{key}")
    day_max = _safe_float(station.get("day_max"))
    if day_max is not None:
        return ForecastPoint(icao=icao, base_tmax=float(day_max), source="day_state.day_max")
    return None


def load_forecast(icao: str) -> Optional[ForecastPoint]:
    return _latest_forecast_from_history(icao) or _latest_forecast_from_day_state(icao)


def _parse_threshold(label: str) -> Tuple[str, Optional[float]]:
    normalized = normalize_temperature_outcome(label)
    text = str(normalized or label or "").strip()
    number = None
    digits = ""
    for char in text:
        if char.isdigit() or char in {"-", "."}:
            digits += char
    if digits:
        number = _safe_float(digits)
    if text.startswith("≥") or "or higher" in text.lower() or "above" in text.lower():
        return "at_or_above", number
    if text.startswith("≤") or "or lower" in text.lower() or "below" in text.lower():
        return "at_or_below", number
    return "exact", number


def _support_gap(label: str, forecast_c: float, *, buffer_c: float, exact_margin_c: float) -> Optional[float]:
    kind, threshold = _parse_threshold(label)
    if threshold is None:
        return None
    if kind == "at_or_above":
        gap = forecast_c - threshold
        return gap if gap >= buffer_c else None
    if kind == "at_or_below":
        gap = threshold - forecast_c
        return gap if gap >= buffer_c else None

    lower = threshold - 0.5
    upper = threshold + 0.5
    margin = min(forecast_c - lower, upper - forecast_c)
    return margin if margin >= exact_margin_c else None


def _passes_liquidity(snapshot: Any, min_volume: float, min_liquidity: float) -> bool:
    volume = _safe_float(getattr(snapshot, "volume", None))
    liquidity = _safe_float(getattr(snapshot, "liquidity", None))
    if volume is None and liquidity is None:
        return True
    if min_volume > 0 and volume is not None and volume < min_volume:
        return False
    if min_liquidity > 0 and liquidity is not None and liquidity < min_liquidity:
        return False
    return True


def scan_market(
    *,
    icaos: Sequence[str],
    target_date: date,
    price_ceiling: float,
    edge_buffer_c: float,
    exact_margin_c: float,
    min_volume: float,
    min_liquidity: float,
) -> Tuple[List[MarketAnomaly], List[str]]:
    anomalies: List[MarketAnomaly] = []
    notes: List[str] = []

    for icao in icaos:
        code = str(icao or "").strip().upper()
        city_slug = DEFAULT_ACTIVE_CITY_SLUGS.get(code)
        if not city_slug:
            notes.append(f"{code}: skipped, no city slug configured")
            continue
        forecast = load_forecast(code)
        if forecast is None:
            notes.append(f"{code}: skipped, no local base_tmax found")
            continue

        snapshot = fetch_weather_event(city_slug, target_date, timeout=6)
        if not snapshot.ok:
            notes.append(f"{code}: market fetch skipped ({snapshot.error or 'no_outcomes'})")
            continue
        if not _passes_liquidity(snapshot, min_volume, min_liquidity):
            notes.append(f"{code}: skipped, liquidity/volume below filter")
            continue

        for outcome in snapshot.outcome_rows:
            price = _safe_float(outcome.yes_price)
            if price is None or price >= price_ceiling:
                continue
            gap = _support_gap(outcome.label, forecast.base_tmax, buffer_c=edge_buffer_c, exact_margin_c=exact_margin_c)
            if gap is None:
                continue
            anomalies.append(
                MarketAnomaly(
                    icao=code,
                    city_slug=city_slug,
                    contract=outcome.label,
                    price=price,
                    forecast=forecast.base_tmax,
                    edge_gap_c=gap,
                    volume=_safe_float(snapshot.volume),
                    liquidity=_safe_float(snapshot.liquidity),
                    event_url=snapshot.event_url,
                )
            )

    anomalies.sort(key=lambda item: (item.price, -item.edge_gap_c, item.icao))
    return anomalies, notes


def _print_report(anomalies: Sequence[MarketAnomaly], notes: Sequence[str], target_date: date) -> None:
    print("=" * 88)
    print(f"POLYMARKET ANOMALY SCANNER | target_date={target_date.isoformat()} | SHADOW ONLY")
    print("=" * 88)
    if not anomalies:
        print("No mispriced supported YES contracts found.")
    else:
        print(f"FOUND {len(anomalies)} ANOMALY CANDIDATE(S)")
        print("-" * 88)
        for item in anomalies:
            vol = "n/a" if item.volume is None else f"{item.volume:.0f}"
            liq = "n/a" if item.liquidity is None else f"{item.liquidity:.0f}"
            print(
                f"{item.icao:<5} {item.contract:<10} price={item.price:.2f} "
                f"forecast={item.forecast:.1f}C edge={item.edge_gap_c:+.1f}C "
                f"volume={vol} liquidity={liq}"
            )
            print(f"      {item.event_url}")
    if notes:
        print("-" * 88)
        print("Notes:")
        for note in notes:
            print(f"- {note}")


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scan active Polymeteo markets for shadow-only anomaly candidates.")
    parser.add_argument("--date", default="", help="Target market date in YYYY-MM-DD; default is tomorrow UTC.")
    parser.add_argument("--icaos", default="", help="Comma-separated ICAOs; default uses operator watch + active set.")
    parser.add_argument("--price-ceiling", type=float, default=DEFAULT_PRICE_CEILING)
    parser.add_argument("--edge-buffer-c", type=float, default=DEFAULT_EDGE_BUFFER_C)
    parser.add_argument("--exact-margin-c", type=float, default=DEFAULT_EXACT_MARGIN_C)
    parser.add_argument("--min-volume", type=float, default=0.0)
    parser.add_argument("--min-liquidity", type=float, default=0.0)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    if args.date:
        target_date = date.fromisoformat(args.date)
    else:
        target_date = (datetime.now(timezone.utc).date() + timedelta(days=1))
    icaos = [item.strip().upper() for item in args.icaos.split(",") if item.strip()] or _load_active_icaos()
    anomalies, notes = scan_market(
        icaos=icaos,
        target_date=target_date,
        price_ceiling=args.price_ceiling,
        edge_buffer_c=args.edge_buffer_c,
        exact_margin_c=args.exact_margin_c,
        min_volume=args.min_volume,
        min_liquidity=args.min_liquidity,
    )
    _print_report(anomalies, notes, target_date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
