from __future__ import annotations

from datetime import timezone
from typing import Dict, Iterable, List, Optional, Sequence


def _latest_iso(values: Iterable[Optional[str]], *, parse_iso_fn) -> Optional[str]:
    parsed = []
    for value in values:
        dt = parse_iso_fn(value)
        if dt is not None:
            parsed.append(dt)
    if not parsed:
        return None
    return max(parsed).astimezone(timezone.utc).isoformat(timespec="seconds")


def derive_odds_source_from_city_state(
    state: Dict,
    now_ts: float,
    *,
    age_seconds_fn,
    trim_list_fn,
    latest_iso_fn,
    source_stale_after_sec: int,
) -> Optional[Dict]:
    city_rows = [
        (icao, city_state)
        for icao, city_state in (state or {}).items()
        if isinstance(city_state, dict) and city_state.get("odds_status")
    ]
    if not city_rows:
        return None

    live_cities = [
        icao for icao, city_state in city_rows if city_state.get("odds_status") == "live_quotes"
    ]
    context_cities = [
        icao
        for icao, city_state in city_rows
        if city_state.get("odds_status") == "cached_context_only"
    ]
    inactive_cities = [
        icao for icao, city_state in city_rows if city_state.get("odds_status") == "inactive_market"
    ]
    failed_cities = [
        icao
        for icao, city_state in city_rows
        if city_state.get("odds_status") in {"fetch_failed", "needs_verification"}
    ]
    latest_live_at = latest_iso_fn(
        city_state.get("odds_updated_at") or city_state.get("odds_last_checked_at")
        for _, city_state in city_rows
        if city_state.get("odds_status") == "live_quotes"
    )
    latest_checked_at = latest_iso_fn(
        city_state.get("odds_last_checked_at") or city_state.get("odds_updated_at")
        for _, city_state in city_rows
    )

    if live_cities:
        last_success_at = latest_live_at or latest_checked_at
        age_seconds = age_seconds_fn(last_success_at, now_ts)
        status = "fresh" if age_seconds is not None and age_seconds <= source_stale_after_sec else "stale"
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": last_success_at,
            "age_seconds": age_seconds,
            "status": status,
            "health_state": "healthy" if status == "fresh" else "degraded",
            "publish_eligible": status == "fresh",
            "last_error": None,
            "last_detail": (
                f"city_live_quotes={len(live_cities)} "
                f"context_only={len(context_cities)} inactive_market={len(inactive_cities)}"
            ),
            "current_mode": "live_quotes",
            "mode_detail": "derived_from_city_odds",
            "consecutive_failures": 0,
            "successful_cities": trim_list_fn(live_cities),
            "failed_cities": trim_list_fn(failed_cities),
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    if context_cities:
        age_seconds = age_seconds_fn(latest_checked_at, now_ts)
        status = "partial" if age_seconds is not None and age_seconds <= source_stale_after_sec else "stale"
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": latest_checked_at,
            "age_seconds": age_seconds,
            "status": status,
            "health_state": "degraded",
            "publish_eligible": False,
            "last_error": None,
            "last_detail": f"context_only={len(context_cities)} inactive_market={len(inactive_cities)}",
            "current_mode": "cached_context_only",
            "mode_detail": "derived_from_city_odds",
            "consecutive_failures": 0,
            "successful_cities": trim_list_fn(context_cities),
            "failed_cities": trim_list_fn(failed_cities),
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    if inactive_cities and not failed_cities:
        age_seconds = age_seconds_fn(latest_checked_at, now_ts)
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": latest_checked_at,
            "age_seconds": age_seconds,
            "status": "standby",
            "health_state": "healthy",
            "publish_eligible": False,
            "last_error": None,
            "last_detail": f"inactive_market={len(inactive_cities)}",
            "current_mode": "inactive_market",
            "mode_detail": "derived_from_city_odds",
            "consecutive_failures": 0,
            "successful_cities": [],
            "failed_cities": [],
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    return None


def derive_odds_source_from_trade_feed(
    trade_feed_payload: Optional[Dict],
    now_ts: float,
    *,
    age_seconds_fn,
    trim_list_fn,
    latest_iso_fn,
    source_stale_after_sec: int,
) -> Optional[Dict]:
    cities = [
        row
        for row in (trade_feed_payload or {}).get("cities", [])
        if isinstance(row, dict) and row.get("odds_status")
    ]
    if not cities:
        return None

    live_rows = [row for row in cities if row.get("odds_status") == "live_quotes"]
    context_rows = [row for row in cities if row.get("odds_status") == "cached_context_only"]
    inactive_rows = [row for row in cities if row.get("odds_status") == "inactive_market"]
    failed_rows = [
        row for row in cities if row.get("odds_status") in {"fetch_failed", "needs_verification", "unknown"}
    ]
    latest_checked_at = latest_iso_fn(
        row.get("odds_last_checked_at") or row.get("odds_updated_at") or row.get("updated_at_utc")
        for row in cities
    )
    latest_live_at = latest_iso_fn(
        row.get("odds_updated_at") or row.get("odds_last_checked_at") or row.get("updated_at_utc")
        for row in live_rows
    )

    def _city_codes(rows: Sequence[Dict]) -> List[str]:
        return trim_list_fn(row.get("icao") for row in rows)

    if live_rows:
        last_success_at = latest_live_at or latest_checked_at
        age_seconds = age_seconds_fn(last_success_at, now_ts)
        status = "fresh" if age_seconds is not None and age_seconds <= source_stale_after_sec else "stale"
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": last_success_at,
            "age_seconds": age_seconds,
            "status": status,
            "health_state": "healthy" if status == "fresh" else "degraded",
            "publish_eligible": status == "fresh",
            "last_error": None,
            "last_detail": (
                f"city_live_quotes={len(live_rows)} "
                f"context_only={len(context_rows)} inactive_market={len(inactive_rows)}"
            ),
            "current_mode": "live_quotes",
            "mode_detail": "derived_from_trade_feed",
            "consecutive_failures": 0,
            "successful_cities": _city_codes(live_rows),
            "failed_cities": _city_codes(failed_rows),
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    if context_rows:
        age_seconds = age_seconds_fn(latest_checked_at, now_ts)
        status = "partial" if age_seconds is not None and age_seconds <= source_stale_after_sec else "stale"
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": latest_checked_at,
            "age_seconds": age_seconds,
            "status": status,
            "health_state": "degraded",
            "publish_eligible": False,
            "last_error": None,
            "last_detail": f"context_only={len(context_rows)} inactive_market={len(inactive_rows)}",
            "current_mode": "cached_context_only",
            "mode_detail": "derived_from_trade_feed",
            "consecutive_failures": 0,
            "successful_cities": _city_codes(context_rows),
            "failed_cities": _city_codes(failed_rows),
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    if inactive_rows and not failed_rows:
        age_seconds = age_seconds_fn(latest_checked_at, now_ts)
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": latest_checked_at,
            "age_seconds": age_seconds,
            "status": "standby",
            "health_state": "healthy",
            "publish_eligible": False,
            "last_error": None,
            "last_detail": f"inactive_market={len(inactive_rows)}",
            "current_mode": "inactive_market",
            "mode_detail": "derived_from_trade_feed",
            "consecutive_failures": 0,
            "successful_cities": [],
            "failed_cities": [],
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    if failed_rows:
        age_seconds = age_seconds_fn(latest_checked_at, now_ts)
        return {
            "name": "odds",
            "last_attempt_at": latest_checked_at,
            "last_success_at": latest_checked_at,
            "age_seconds": age_seconds,
            "status": "failed",
            "health_state": "down",
            "publish_eligible": False,
            "last_error": "trade_feed_odds_unavailable",
            "last_detail": f"failed_or_unknown={len(failed_rows)}",
            "current_mode": "unavailable",
            "mode_detail": "derived_from_trade_feed",
            "consecutive_failures": 1,
            "successful_cities": [],
            "failed_cities": _city_codes(failed_rows),
            "stale_after_sec": source_stale_after_sec,
            "transient_failure_graced": False,
        }

    return None


def sync_odds_source_from_trade_feed(
    bot_state: Dict,
    trade_feed_payload: Optional[Dict],
    *,
    ensure_source_fn,
    trim_list_fn,
    latest_iso_fn,
    source_stale_after_sec: int,
) -> Optional[Dict]:
    derived = derive_odds_source_from_trade_feed(
        trade_feed_payload,
        now_ts=0.0,
        age_seconds_fn=lambda _value, _now_ts: 0,
        trim_list_fn=trim_list_fn,
        latest_iso_fn=latest_iso_fn,
        source_stale_after_sec=source_stale_after_sec,
    )
    if not derived:
        return None
    source = ensure_source_fn(bot_state, "odds", stale_after_sec=source_stale_after_sec)
    source.update(
        {
            "last_attempt_at": derived.get("last_attempt_at"),
            "last_success_at": derived.get("last_success_at"),
            "status": derived.get("status"),
            "last_error": derived.get("last_error"),
            "last_detail": derived.get("last_detail"),
            "consecutive_failures": 0 if derived.get("status") != "failed" else int(source.get("consecutive_failures") or 0) + 1,
            "successful_cities": list(derived.get("successful_cities") or []),
            "failed_cities": list(derived.get("failed_cities") or []),
            "current_mode": derived.get("current_mode"),
            "mode_detail": derived.get("mode_detail"),
        }
    )
    return source


def build_ltac_runtime_source(
    snapshot: Dict,
    *,
    now_ts: float,
    age_seconds_fn,
    source_stale_after_sec: int,
) -> Dict:
    prediction_timestamp = snapshot.get("prediction_timestamp")
    status = snapshot.get("status")
    publish_status = snapshot.get("publish_status")
    status_context = dict(snapshot.get("status_context") or {})
    requested_day = str(status_context.get("requested_forecast_date") or "")
    available_day = str(status_context.get("available_forecast_date") or snapshot.get("forecast_date") or "")
    stale_day_mismatch = (
        status == "stale"
        and bool(requested_day)
        and bool(available_day)
        and requested_day != available_day
    )

    if status == "success" and publish_status == "published":
        source_status = "fresh"
        publish_eligible = True
        current_mode = "published"
        mode_detail = snapshot.get("source_kind")
    elif stale_day_mismatch:
        source_status = "standby"
        publish_eligible = False
        current_mode = "inactive_stale_day"
        mode_detail = f"latest_available={available_day}"
    elif publish_status == "blocked":
        source_status = "blocked"
        publish_eligible = False
        current_mode = "blocked"
        mode_detail = snapshot.get("publish_block_reason") or snapshot.get("source_kind")
    elif status in {"dns_unavailable", "source_unavailable", "stale", "partial"}:
        source_status = "stale"
        publish_eligible = False
        current_mode = "degraded"
        mode_detail = snapshot.get("error_reason") or snapshot.get("source_kind")
    elif status in {"model_unavailable", "inference_failed", "invalid/latest_missing"}:
        source_status = "failed"
        publish_eligible = False
        current_mode = "failed"
        mode_detail = snapshot.get("error_reason") or snapshot.get("source_kind")
    else:
        source_status = "partial"
        publish_eligible = False
        current_mode = "partial"
        mode_detail = snapshot.get("source_kind")

    return {
        "name": "ltac_published_surface",
        "last_attempt_at": prediction_timestamp,
        "last_success_at": prediction_timestamp if source_status in {"fresh", "standby"} else None,
        "age_seconds": age_seconds_fn(prediction_timestamp, now_ts),
        "status": source_status,
        "publish_eligible": publish_eligible,
        "publish_status": publish_status,
        "last_error": snapshot.get("error_reason"),
        "last_detail": mode_detail or snapshot.get("source_kind"),
        "current_mode": current_mode,
        "mode_detail": mode_detail,
        "consecutive_failures": 0 if source_status in {"fresh", "standby"} else 1,
        "successful_cities": ["LTAC"] if source_status in {"fresh", "standby"} else [],
        "failed_cities": [] if source_status in {"fresh", "standby"} else ["LTAC"],
        "stale_after_sec": source_stale_after_sec,
        "snapshot": {
            "status": status,
            "fallback_used": bool(snapshot.get("fallback_used")),
            "prediction_timestamp": prediction_timestamp,
            "publish_block_reason": snapshot.get("publish_block_reason"),
            "requested_forecast_date": requested_day,
            "available_forecast_date": available_day,
        },
    }
