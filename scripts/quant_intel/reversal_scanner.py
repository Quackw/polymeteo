#!/usr/bin/env python3
from __future__ import annotations

"""
Sharp reversal detector for Polymeteo weather markets.

Read-only scanner: fetches current Gamma prices, compares them to local market
evidence cache, and prints shadow-only anomaly alerts when price falls while the
system forecast remains stable.
"""

import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import normalize_temperature_outcome
from project_paths import BASE_DIR
from scripts.quant_intel.liquidity_profiler import (
    CITY_SLUGS,
    QuantMarketSnapshot,
    fetch_current_open_market,
    safe_float,
)


MARKET_CACHE_PATH = BASE_DIR / "data" / "market_evidence_snapshots.jsonl"
FORECAST_HISTORY_PATH = BASE_DIR / "forecast_history.json"
DEFAULT_DROP_THRESHOLD = 0.15
DEFAULT_PRICE_FLOOR = 0.80
DEFAULT_FORECAST_DELTA_MAX_C = 0.20


@dataclass(frozen=True)
class HistoricalPricePoint:
    icao: str
    contract: str
    price: float
    forecast: Optional[float]
    timestamp_utc: str = ""


@dataclass(frozen=True)
class ReversalAlert:
    icao: str
    contract: str
    old_price: float
    new_price: float
    old_forecast: Optional[float]
    current_forecast: float
    price_drop: float
    event_url: str
    reason: str


def normalize_contract_label(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith(("≥", "≤")):
        return text
    return normalize_temperature_outcome(text)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def latest_forecast_by_icao() -> Dict[str, float]:
    payload = _read_json(FORECAST_HISTORY_PATH)
    forecasts: Dict[str, float] = {}
    if not isinstance(payload, Mapping):
        return forecasts
    for icao, rows in payload.items():
        if not isinstance(rows, list):
            continue
        for row in reversed(rows):
            if not isinstance(row, Mapping):
                continue
            for key in ("predicted_max", "forecast_max", "forecast_max_c", "display_tmax", "final_max"):
                value = safe_float(row.get(key))
                if value is not None:
                    forecasts[str(icao).upper()] = float(value)
                    break
            if str(icao).upper() in forecasts:
                break
    return forecasts


def load_market_cache(path: Path = MARKET_CACHE_PATH) -> Dict[Tuple[str, str], HistoricalPricePoint]:
    latest: Dict[Tuple[str, str], HistoricalPricePoint] = {}
    for row in _read_jsonl(path):
        icao = str(row.get("icao") or row.get("station") or "").strip().upper()
        contract = normalize_contract_label(row.get("contract_label") or row.get("bucket") or row.get("label") or "")
        price = safe_float(row.get("market_prob") or row.get("yes_price") or row.get("price"))
        forecast = safe_float(row.get("predicted_max_c") or row.get("forecast") or row.get("primary_forecast"))
        if not icao or not contract or price is None:
            continue
        latest[(icao, contract)] = HistoricalPricePoint(
            icao=icao,
            contract=contract,
            price=float(price),
            forecast=forecast,
            timestamp_utc=str(row.get("generated_at_utc") or row.get("fetched_at_utc") or row.get("timestamp_utc") or ""),
        )
    return latest


def detect_sharp_reversal(
    *,
    old_price: float,
    new_price: float,
    old_forecast: Optional[float],
    current_forecast: float,
    drop_threshold: float = DEFAULT_DROP_THRESHOLD,
    price_floor: float = DEFAULT_PRICE_FLOOR,
    forecast_delta_max_c: float = DEFAULT_FORECAST_DELTA_MAX_C,
) -> Tuple[bool, str]:
    forecast_delta = 0.0 if old_forecast is None else abs(float(current_forecast) - float(old_forecast))
    if forecast_delta > forecast_delta_max_c:
        return False, "forecast_changed"

    drop = float(old_price) - float(new_price)
    if drop > drop_threshold:
        return True, f"price_drop>{drop_threshold:.2f}"
    if float(old_price) >= price_floor and float(new_price) < price_floor:
        return True, f"crossed_below_{price_floor:.2f}"
    return False, "price_move_small"


def find_reversal_alerts(
    *,
    current_markets: Mapping[str, QuantMarketSnapshot],
    historical: Mapping[Tuple[str, str], HistoricalPricePoint],
    forecasts: Mapping[str, float],
    drop_threshold: float = DEFAULT_DROP_THRESHOLD,
    price_floor: float = DEFAULT_PRICE_FLOOR,
    forecast_delta_max_c: float = DEFAULT_FORECAST_DELTA_MAX_C,
) -> List[ReversalAlert]:
    alerts: List[ReversalAlert] = []
    for icao, snapshot in current_markets.items():
        code = str(icao or "").strip().upper()
        current_forecast = safe_float(forecasts.get(code))
        if current_forecast is None or not snapshot.ok:
            continue
        for outcome in snapshot.outcome_rows:
            contract = normalize_contract_label(outcome.label)
            new_price = safe_float(outcome.yes_price)
            historical_point = historical.get((code, contract))
            if historical_point is None or new_price is None:
                continue
            fired, reason = detect_sharp_reversal(
                old_price=historical_point.price,
                new_price=float(new_price),
                old_forecast=historical_point.forecast,
                current_forecast=float(current_forecast),
                drop_threshold=drop_threshold,
                price_floor=price_floor,
                forecast_delta_max_c=forecast_delta_max_c,
            )
            if not fired:
                continue
            alerts.append(
                ReversalAlert(
                    icao=code,
                    contract=contract,
                    old_price=historical_point.price,
                    new_price=float(new_price),
                    old_forecast=historical_point.forecast,
                    current_forecast=float(current_forecast),
                    price_drop=round(historical_point.price - float(new_price), 6),
                    event_url=snapshot.event_url,
                    reason=reason,
                )
            )
    alerts.sort(key=lambda item: (-item.price_drop, item.icao, item.contract))
    return alerts


def fetch_current_markets(*, sleep_sec: float = 0.25) -> Dict[str, QuantMarketSnapshot]:
    snapshots: Dict[str, QuantMarketSnapshot] = {}
    items = list(CITY_SLUGS.items())
    for index, (icao, city_slug) in enumerate(items):
        snapshots[icao] = fetch_current_open_market(icao=icao, city_slug=city_slug)
        if sleep_sec and index < len(items) - 1:
            time.sleep(max(0.0, sleep_sec))
    return snapshots


def _print_alerts(alerts: Sequence[ReversalAlert], skipped_context: str = "") -> None:
    print("=" * 96)
    print("SHARP REVERSAL SCANNER | Polymeteo weather markets | READ ONLY")
    print("=" * 96)
    if not alerts:
        print("No sharp reversal anomalies detected.")
        if skipped_context:
            print(skipped_context)
        return
    for alert in alerts:
        print(
            "[ANOMALY DETECTED] "
            f"{alert.icao} {alert.contract}: old={alert.old_price:.2f} new={alert.new_price:.2f} "
            f"drop={alert.price_drop:.2f} forecast={alert.current_forecast:.1f}C reason={alert.reason}"
        )
        print(f"  {alert.event_url}")


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Detect sharp Polymarket price reversals against stable Polymeteo forecasts.")
    parser.add_argument("--sleep-sec", type=float, default=0.25)
    parser.add_argument("--cache", type=Path, default=MARKET_CACHE_PATH)
    parser.add_argument("--drop-threshold", type=float, default=DEFAULT_DROP_THRESHOLD)
    parser.add_argument("--price-floor", type=float, default=DEFAULT_PRICE_FLOOR)
    parser.add_argument("--forecast-delta-max-c", type=float, default=DEFAULT_FORECAST_DELTA_MAX_C)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    historical = load_market_cache(args.cache)
    forecasts = latest_forecast_by_icao()
    current_markets = fetch_current_markets(sleep_sec=args.sleep_sec)
    alerts = find_reversal_alerts(
        current_markets=current_markets,
        historical=historical,
        forecasts=forecasts,
        drop_threshold=args.drop_threshold,
        price_floor=args.price_floor,
        forecast_delta_max_c=args.forecast_delta_max_c,
    )
    missing_context = ""
    if not historical:
        missing_context = "Historical market cache is empty or unavailable; scanner needs prior price points to compare."
    _print_alerts(alerts, missing_context)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
