"""Immutable weather passport attached to a paper decision.

The passport records only data available at decision time.  It is evidence for
later learning, not a permission gate and never sends an order or a message.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


AVIATION_FILE = "aviation_weather_enrichment/latest.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def build_passport(
    outputs: Path,
    candidate: dict[str, Any],
    book: dict[str, Any],
    decision_at_utc: str,
    neighbor_buckets: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return a compact, decision-time-only learning record.

    Missing neighbouring buckets are deliberately marked pending.  A later
    market outcome must never be used to fill this portion of the record.
    """
    source = _read_json(outputs / AVIATION_FILE)
    station = str(candidate.get("station") or "")
    aviation = ((source.get("rows") or {}).get(station) or {}) if station else {}
    fields = aviation.get("fields") if isinstance(aviation, dict) else {}
    fields = fields if isinstance(fields, dict) else {}
    return {
        "schema_version": "decision_weather_passport_v1",
        "captured_at_utc": decision_at_utc,
        "station": station,
        "candidate": {
            "city": candidate.get("city"),
            "market_date": candidate.get("date"),
            "target_bucket": candidate.get("target_bucket"),
            "side": candidate.get("side"),
            "selector_score": candidate.get("selector_score"),
        },
        "market_microstructure": {
            "book_captured_at_utc": book.get("captured_at_utc"),
            "bid": book.get("best_bid"), "ask": book.get("best_ask"),
            "bid_depth": book.get("bid_depth"), "ask_depth": book.get("ask_depth"),
            "fee": None,
        },
        "weather_before_move": {
            "observation_observed_at_utc": fields.get("observation_observed_at_utc"),
            "physics_observed_at_utc": fields.get("physics_observed_at_utc"),
            "current_temp_c": fields.get("current_temp_c"),
            "dew_point_c": fields.get("dew_point_c"),
            "humidity_pct": fields.get("humidity_pct"),
            "cloud_cover_category": fields.get("cloud_cover_category"),
            "cloud_cover_pct": fields.get("cloud_cover_pct"),
            "low_cloud_pct": fields.get("low_cloud_pct"),
            "shortwave_wm2": fields.get("shortwave_wm2"),
            "precip_mm_h": fields.get("precip_mm_h"),
            "cape_jkg": fields.get("cape_jkg"),
            "t850_c": fields.get("t850_c"),
            "wind_speed_kt": fields.get("wind_speed_kt"),
            "quality_grade": aviation.get("quality_grade") if isinstance(aviation, dict) else None,
        },
        "neighbor_buckets": {
            "status": "captured_from_same_book_cycle" if neighbor_buckets else "pending_from_same_book_cycle",
            "values": neighbor_buckets or [],
        },
        "outcome": {"official_status": "awaiting_official_resolution"},
        "safety": {"paper_only": True, "orders_sent": False, "telegram_sent": False},
    }
