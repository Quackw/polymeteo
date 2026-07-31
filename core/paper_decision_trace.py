"""Non-blocking timing trace for paper weather decisions.

The trace only joins evidence that already exists.  It never decides whether
an observation may enter, replace, notify, or trade.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any


SCHEMA_VERSION = "paper_decision_trace_v1"


def parse_utc(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _iso(value: Any) -> str | None:
    parsed = parse_utc(value)
    return parsed.isoformat().replace("+00:00", "Z") if parsed else None


def _first_time(source: Any, keys: tuple[str, ...]) -> str | None:
    if not isinstance(source, dict):
        return None
    for key in keys:
        value = _iso(source.get(key))
        if value:
            return value
    for value in source.values():
        if isinstance(value, dict):
            found = _first_time(value, keys)
            if found:
                return found
    return None


def weather_time(weather_facts: Any) -> str | None:
    return _first_time(
        weather_facts,
        (
            "observed_at_utc",
            "observation_at_utc",
            "reported_at_utc",
            "source_timestamp_utc",
            "captured_at_utc",
            "recorded_at_utc",
            "at_utc",
        ),
    )


def case_trace_id(*, city: Any, market_date: Any, token_id: Any, bucket: Any) -> str:
    identity = "|".join(
        str(value or "").strip().lower()
        for value in (city, market_date, token_id or bucket)
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]


def build_decision_trace(
    *,
    city: Any,
    market_date: Any,
    token_id: Any = None,
    bucket: Any = None,
    weather_at_utc: Any = None,
    model_at_utc: Any = None,
    book_source_at_utc: Any = None,
    book_captured_at_utc: Any = None,
    paper_at_utc: Any = None,
    telegram_at_utc: Any = None,
    telegram_status: Any = None,
) -> dict[str, Any]:
    stages = {
        "weather_at_utc": _iso(weather_at_utc),
        "model_at_utc": _iso(model_at_utc),
        "book_source_at_utc": _iso(book_source_at_utc),
        "book_captured_at_utc": _iso(book_captured_at_utc),
        "paper_at_utc": _iso(paper_at_utc),
        "telegram_at_utc": _iso(telegram_at_utc),
    }
    order = tuple(stages)
    lags: dict[str, float | None] = {}
    anomalies: list[str] = []
    previous_key: str | None = None
    previous_time: datetime | None = None
    for key in order:
        current = parse_utc(stages[key])
        if current is None:
            continue
        if previous_time is not None and previous_key is not None:
            lag = round((current - previous_time).total_seconds(), 3)
            lag_key = f"{previous_key.removesuffix('_at_utc')}_to_{key.removesuffix('_at_utc')}_seconds"
            lags[lag_key] = lag
            if lag < 0:
                anomalies.append(f"timestamp_inversion:{previous_key}>{key}")
        previous_key = key
        previous_time = current
    identity = case_trace_id(
        city=city,
        market_date=market_date,
        token_id=token_id,
        bucket=bucket,
    )
    decision_seed = "|".join(
        [identity, *(stages[key] or "" for key in order)]
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "case_trace_id": identity,
        "decision_trace_id": hashlib.sha256(
            decision_seed.encode("utf-8")
        ).hexdigest()[:24],
        "city": city,
        "market_date": market_date,
        "token_id": token_id,
        "bucket": bucket,
        "stages": stages,
        "lags": lags,
        "timestamp_anomalies": anomalies,
        "telegram_status": telegram_status,
        "observation_only": True,
        "changes_eligibility": False,
    }
