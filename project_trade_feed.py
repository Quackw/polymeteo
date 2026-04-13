import json
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

from project_paths import runtime_file


TRADE_FEED_FILE = runtime_file("polytrade_signals.json")


def iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(value) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build_trade_feed_entry(icao: str, name: str, station_state: Dict) -> Dict:
    last_signal = station_state.get("last_signal_snapshot") or {}
    best_signal = station_state.get("best_signal_snapshot") or {}
    decision = station_state.get("last_decision_info") or {}
    edge_info = station_state.get("last_edge_info") or {}

    return {
        "icao": icao,
        "name": name,
        "current_temp": _safe_float(station_state.get("wu_temp") or station_state.get("pws_temp") or station_state.get("temp_c")),
        "day_max": _safe_float(station_state.get("day_max")),
        "predicted_max": _safe_float(
            station_state.get("last_display_forecast")
            or station_state.get("predicted_max")
            or station_state.get("model_max_avg")
        ),
        "confidence": station_state.get("confidence"),
        "decision": decision.get("decision") or last_signal.get("decision"),
        "decision_reason": decision.get("reason") or last_signal.get("decision_reason"),
        "decision_score": _safe_float(decision.get("score") or last_signal.get("decision_score")),
        "contract_label": edge_info.get("contract_label") or last_signal.get("contract_label"),
        "edge_pct": _safe_float(edge_info.get("edge_pct") or last_signal.get("edge_pct")),
        "market_prob": _safe_float(edge_info.get("market_prob")),
        "our_prob": _safe_float(edge_info.get("our_prob")),
        "boundary_margin": _safe_float(edge_info.get("boundary_margin") or last_signal.get("boundary_margin")),
        "last_signal_time_utc": last_signal.get("timestamp_utc"),
        "best_signal_time_utc": best_signal.get("timestamp_utc"),
        "best_signal_decision": best_signal.get("decision"),
        "best_signal_edge_pct": _safe_float(best_signal.get("edge_pct")),
        "updated_at_utc": iso_now_utc(),
    }


def export_trade_feed(stations: Dict, state: Dict) -> Dict:
    cities: List[Dict] = []
    for icao, cfg in stations.items():
        if icao not in state:
            continue
        cities.append(build_trade_feed_entry(icao, cfg.get("name", icao), state[icao]))

    cities.sort(key=lambda item: abs(item.get("edge_pct") or 0.0), reverse=True)
    payload = {
        "generated_at_utc": iso_now_utc(),
        "city_count": len(cities),
        "cities": cities,
    }
    with open(TRADE_FEED_FILE, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return payload


def load_trade_feed() -> Dict:
    if not TRADE_FEED_FILE.exists():
        return {"generated_at_utc": None, "city_count": 0, "cities": []}

    try:
        with open(TRADE_FEED_FILE, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"generated_at_utc": None, "city_count": 0, "cities": []}

    cities = payload.get("cities")
    if not isinstance(cities, list):
        cities = []
    payload["cities"] = cities
    payload["city_count"] = int(payload.get("city_count") or len(cities))
    return payload


def top_trade_candidates(feed: Dict, limit: int = 5) -> List[Dict]:
    cities = list(feed.get("cities") or [])
    ranked = [
        city
        for city in cities
        if city.get("decision") in ("BUY", "WAIT", "REDUCE")
    ]
    ranked.sort(
        key=lambda item: (
            {"BUY": 3, "REDUCE": 2, "WAIT": 1}.get(item.get("decision"), 0),
            abs(item.get("edge_pct") or 0.0),
            item.get("decision_score") or 0.0,
        ),
        reverse=True,
    )
    return ranked[:limit]
