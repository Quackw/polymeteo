import json
import time
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional, Sequence

from ltac_provider import read_ltac_model_snapshot
from project_config import TELEGRAM_LISTENER_ENABLED
from project_paths import runtime_file
from project_runtime import log_event


MINUTE_RUNTIME_STATE_FILE = runtime_file("polymeteo_minute_state.json")
MINUTE_RUNTIME_CYCLE_LOG_FILE = runtime_file("polymeteo_minute_cycles.jsonl")
MINUTE_RUNTIME_ALERTS_FILE = runtime_file("polymeteo_minute_alerts.jsonl")

CYCLE_STALE_MULTIPLIER = 3
CYCLE_STALE_PER_CITY_SEC = 50
LISTENER_STALE_SEC = 90
TELEGRAM_TRANSIENT_FAILURE_GRACE_SEC = 180
TELEGRAM_TRANSIENT_FAILURE_LIMIT = 3
DEFAULT_CITY_STALE_SEC = 180
SOURCE_STALE_AFTER_SEC = {
    "telegram_listener": 90,
    "metar_pipeline": 300,
    "taf_fetch": 300,
    "metar_avwx": 180,
    "metar_noaa": 300,
    "metar_checkwx": 300,
    "models": 3600,
    "forecast": 7200,
    "satellite": 1800,
    "pws": 600,
    "odds": 1800,
    "ltac_published_surface": 3600,
}
ALERT_COOLDOWN_SEC = 1800
STARTUP_CYCLE_GRACE_SEC = 180
NON_CRITICAL_SOURCES = {
    "forecast",
    "ltac_published_surface",
    "odds",
    "metar_avwx",
    "metar_noaa",
    "metar_checkwx",
    "pws",
    "satellite",
}
WATCHDOG_REPEAT_SEC = {
    "info": 3600,
    "warning": 900,
    "error": 300,
}
WATCHDOG_STATE_KEY = "runtime_watchdog_state"
WATCHDOG_WARMUP_REASONS = {"trade_snapshot_not_ready"}


def _now_ts() -> float:
    return time.time()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        normalized = str(value).replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    except Exception:
        return None


def _age_seconds(value: Optional[str], now_ts: float) -> Optional[int]:
    dt = _parse_iso(value)
    if dt is None:
        return None
    return max(0, int(now_ts - dt.timestamp()))


def _trim_list(values: Iterable[str], limit: int = 12) -> List[str]:
    seen = []
    for value in values:
        if not value or value in seen:
            continue
        seen.append(str(value))
    return seen[-limit:]


def _runtime_stale_after_sec(poll_interval: int, station_count: int = 1) -> int:
    station_count = max(1, int(station_count or 1))
    return max(
        DEFAULT_CITY_STALE_SEC,
        int(poll_interval) * CYCLE_STALE_MULTIPLIER,
        station_count * CYCLE_STALE_PER_CITY_SEC,
    )


def _ensure_runtime_structures(bot_state: Dict) -> None:
    bot_state.setdefault("runtime_sources", {})
    bot_state.setdefault("runtime_cycle", {})
    bot_state.setdefault("runtime_alerts", {})
    bot_state.setdefault(WATCHDOG_STATE_KEY, {})


def is_non_critical_source(source_name: Optional[str]) -> bool:
    return str(source_name or "") in NON_CRITICAL_SOURCES


def is_watchdog_warmup_reason(reason: Optional[str], cycle_status: Optional[str] = None) -> bool:
    normalized_reason = str(reason or "")
    normalized_cycle = str(cycle_status or "")
    return normalized_reason in WATCHDOG_WARMUP_REASONS or (
        normalized_reason == "blocked" and normalized_cycle == "warming_up"
    )


def mark_cycle_start(bot_state: Dict, cycle_name: str = "station_poll") -> None:
    _ensure_runtime_structures(bot_state)
    for source in (bot_state.get("runtime_sources") or {}).values():
        source["successful_cities"] = []
        source["failed_cities"] = []
    bot_state["runtime_cycle"] = {
        "cycle_name": cycle_name,
        "started_at": _now_iso(),
        "finished_at": None,
        "duration_sec": None,
        "status": "running",
        "updated_cities": [],
        "partial_cities": [],
        "failed_cities": [],
    }


def finish_cycle(
    bot_state: Dict,
    *,
    updated_cities: Iterable[str],
    partial_cities: Iterable[str],
    failed_cities: Iterable[str],
) -> Dict:
    _ensure_runtime_structures(bot_state)
    cycle = bot_state.setdefault("runtime_cycle", {})
    started_at = cycle.get("started_at")
    now_iso = _now_iso()
    duration_sec = None
    if started_at:
        started_dt = _parse_iso(started_at)
        if started_dt is not None:
            duration_sec = round(max(0.0, _now_ts() - started_dt.timestamp()), 2)

    updated = _trim_list(updated_cities)
    partial = _trim_list(partial_cities)
    failed = _trim_list(failed_cities)
    if failed and not updated:
        status = "failed"
    elif failed or partial:
        status = "partial"
    else:
        status = "success"

    cycle.update(
        {
            "finished_at": now_iso,
            "duration_sec": duration_sec,
            "status": status,
            "updated_cities": updated,
            "partial_cities": partial,
            "failed_cities": failed,
        }
    )
    if updated or partial:
        bot_state["last_successful_cycle_at"] = now_iso

    event = {
        "recorded_at": now_iso,
        "cycle_name": cycle.get("cycle_name") or "station_poll",
        "status": status,
        "duration_sec": duration_sec,
        "updated_cities": updated,
        "partial_cities": partial,
        "failed_cities": failed,
    }
    try:
        with open(MINUTE_RUNTIME_CYCLE_LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
    except Exception:
        pass
    return event


def _ensure_source(bot_state: Dict, source_name: str, stale_after_sec: Optional[int] = None) -> Dict:
    _ensure_runtime_structures(bot_state)
    sources = bot_state["runtime_sources"]
    source = sources.setdefault(
        source_name,
        {
            "name": source_name,
            "last_attempt_at": None,
            "last_success_at": None,
            "status": "unknown",
            "last_error": None,
            "last_detail": None,
            "consecutive_failures": 0,
            "stale_after_sec": stale_after_sec or SOURCE_STALE_AFTER_SEC.get(source_name, DEFAULT_CITY_STALE_SEC),
            "successful_cities": [],
            "failed_cities": [],
            "current_mode": None,
            "mode_detail": None,
        },
    )
    if stale_after_sec is not None:
        source["stale_after_sec"] = stale_after_sec
    return source


def set_source_mode(
    bot_state: Dict,
    source_name: str,
    *,
    mode: Optional[str],
    detail: Optional[str] = None,
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["current_mode"] = mode
    if detail is not None:
        source["mode_detail"] = detail


def mark_source_attempt(
    bot_state: Dict,
    source_name: str,
    *,
    city: Optional[str] = None,
    detail: Optional[str] = None,
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["last_attempt_at"] = _now_iso()
    if detail:
        source["last_detail"] = detail
    if city:
        source["last_city"] = city


def mark_source_success(
    bot_state: Dict,
    source_name: str,
    *,
    cities: Optional[Iterable[str]] = None,
    detail: Optional[str] = None,
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["last_success_at"] = _now_iso()
    source["status"] = "fresh"
    source["last_error"] = None
    source["consecutive_failures"] = 0
    if detail:
        source["last_detail"] = detail
    if cities:
        source["successful_cities"] = _trim_list(list(source.get("successful_cities", [])) + list(cities))


def mark_source_standby(
    bot_state: Dict,
    source_name: str,
    *,
    detail: Optional[str] = None,
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["last_success_at"] = _now_iso()
    source["status"] = "standby"
    source["last_error"] = None
    source["consecutive_failures"] = 0
    if detail:
        source["last_detail"] = detail


def mark_source_partial(
    bot_state: Dict,
    source_name: str,
    *,
    success_cities: Optional[Iterable[str]] = None,
    failed_cities: Optional[Iterable[str]] = None,
    detail: Optional[str] = None,
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["last_success_at"] = _now_iso()
    source["status"] = "partial"
    if success_cities:
        source["successful_cities"] = _trim_list(list(source.get("successful_cities", [])) + list(success_cities))
    if failed_cities:
        source["failed_cities"] = _trim_list(list(source.get("failed_cities", [])) + list(failed_cities))
        source["consecutive_failures"] = int(source.get("consecutive_failures") or 0) + len(list(failed_cities))
    if detail:
        source["last_detail"] = detail


def mark_source_failure(
    bot_state: Dict,
    source_name: str,
    reason: str,
    *,
    city: Optional[str] = None,
    detail: Optional[str] = None,
    status: str = "failed",
    stale_after_sec: Optional[int] = None,
) -> None:
    source = _ensure_source(bot_state, source_name, stale_after_sec=stale_after_sec)
    source["status"] = status
    source["last_error"] = reason
    source["consecutive_failures"] = int(source.get("consecutive_failures") or 0) + 1
    if detail:
        source["last_detail"] = detail
    if city:
        source["failed_cities"] = _trim_list(list(source.get("failed_cities", [])) + [city])
        source["last_city"] = city


def mark_station_attempt(station_state: Dict, *, sources: Optional[Iterable[str]] = None) -> None:
    station_state["runtime_last_attempt_at"] = _now_iso()
    if sources:
        station_state["runtime_updated_sources"] = _trim_list(list(sources))


def mark_station_success(
    station_state: Dict,
    *,
    updated_sources: Optional[Iterable[str]] = None,
    publish_eligible: bool = True,
    publish_status: str = "updated",
    detail: Optional[str] = None,
) -> None:
    now_iso = _now_iso()
    station_state["runtime_last_success_at"] = now_iso
    station_state["runtime_last_processed_at"] = now_iso
    if publish_status == "updated":
        station_state["runtime_last_published_at"] = now_iso
    station_state["runtime_status"] = "fresh"
    station_state["runtime_publish_status"] = publish_status
    station_state["runtime_publish_eligible"] = bool(publish_eligible)
    station_state["runtime_last_error"] = None
    station_state["runtime_last_error_stage"] = None
    station_state["runtime_last_detail"] = detail
    if updated_sources:
        station_state["runtime_updated_sources"] = _trim_list(updated_sources)


def mark_station_issue(
    station_state: Dict,
    *,
    status: str,
    stage: str,
    reason: str,
    publish_eligible: bool = False,
    publish_status: Optional[str] = None,
    updated_sources: Optional[Iterable[str]] = None,
) -> None:
    now_iso = _now_iso()
    station_state["runtime_last_processed_at"] = now_iso
    station_state["runtime_status"] = status
    station_state["runtime_publish_status"] = publish_status or ("blocked" if not publish_eligible else "unchanged")
    station_state["runtime_publish_eligible"] = bool(publish_eligible)
    station_state["runtime_last_error"] = reason
    station_state["runtime_last_error_stage"] = stage
    if updated_sources:
        station_state["runtime_updated_sources"] = _trim_list(updated_sources)


def _classify_status(explicit_status: Optional[str], age_seconds: Optional[int], stale_after_sec: int) -> str:
    status = explicit_status or "unknown"
    if status == "standby":
        if age_seconds is not None and age_seconds > stale_after_sec:
            return "stale"
        return "standby"
    if status in {"failed", "blocked", "partial"}:
        if age_seconds is not None and age_seconds > stale_after_sec and status != "failed":
            return "stale"
        return status
    if age_seconds is None:
        return status if status != "unknown" else "blocked"
    if age_seconds > stale_after_sec:
        return "stale"
    return "fresh"


def _build_station_row(
    icao: str,
    cfg: Dict,
    station_state: Dict,
    poll_interval: int,
    now_ts: float,
    *,
    stale_after_sec: Optional[int] = None,
) -> Dict:
    stale_after_sec = stale_after_sec or _runtime_stale_after_sec(poll_interval)
    last_success_at = station_state.get("runtime_last_success_at")
    age_seconds = _age_seconds(last_success_at, now_ts)
    status = _classify_status(station_state.get("runtime_status"), age_seconds, stale_after_sec)
    publish_status = station_state.get("runtime_publish_status") or "unknown"
    if publish_status == "updated" and status != "fresh":
        publish_status = "stale"

    return {
        "icao": icao,
        "name": cfg["name"],
        "last_attempt_at": station_state.get("runtime_last_attempt_at"),
        "last_success_at": last_success_at,
        "last_processed_at": station_state.get("runtime_last_processed_at"),
        "last_published_at": station_state.get("runtime_last_published_at"),
        "age_seconds": age_seconds,
        "status": status,
        "publish_eligible": bool(station_state.get("runtime_publish_eligible")),
        "publish_status": publish_status,
        "last_error": station_state.get("runtime_last_error"),
        "last_error_stage": station_state.get("runtime_last_error_stage"),
        "updated_sources": list(station_state.get("runtime_updated_sources") or []),
        "temperature_text": None if station_state.get("last_metar") is None else station_state.get("last_metar_raw"),
        "metar_age_min": station_state.get("metar_age_min"),
        "model_available": station_state.get("model_max_avg") is not None,
        "source_quality_summary": (station_state.get("last_source_qc_info") or {}).get("quality_summary"),
        "source_quality_grade": (station_state.get("last_source_qc_info") or {}).get("source_quality_grade"),
        "source_verification_ready": (station_state.get("last_source_qc_info") or {}).get("verification_ready_flag"),
        "source_observation_trust_score": (station_state.get("last_source_qc_info") or {}).get("observation_trust_score"),
        "source_reliability_score": (station_state.get("last_source_reliability_info") or {}).get("reliability_score"),
        "stale_after_sec": stale_after_sec,
    }


def _build_source_row(source_name: str, info: Dict, now_ts: float) -> Dict:
    stale_after_sec = int(info.get("stale_after_sec") or SOURCE_STALE_AFTER_SEC.get(source_name, DEFAULT_CITY_STALE_SEC))
    age_seconds = _age_seconds(info.get("last_success_at"), now_ts)
    status = _classify_status(info.get("status"), age_seconds, stale_after_sec)
    transient_failure_graced = False
    if source_name == "telegram_listener" and status in {"failed", "partial"}:
        consecutive_failures = int(info.get("consecutive_failures") or 0)
        grace_sec = max(stale_after_sec, TELEGRAM_TRANSIENT_FAILURE_GRACE_SEC)
        # Telegram long polling can briefly reset while the listener is still healthy.
        # Treat a short failure burst after a fresh success as transient so watchdog
        # does not page on normal getUpdates connection churn.
        if age_seconds is not None and age_seconds <= grace_sec and consecutive_failures < TELEGRAM_TRANSIENT_FAILURE_LIMIT:
            status = "fresh"
            transient_failure_graced = True
    if status in {"fresh", "standby"}:
        health_state = "healthy"
    elif status in {"partial", "stale", "blocked"}:
        health_state = "degraded"
    else:
        health_state = "down"
    return {
        "name": source_name,
        "last_attempt_at": info.get("last_attempt_at"),
        "last_success_at": info.get("last_success_at"),
        "age_seconds": age_seconds,
        "status": status,
        "health_state": health_state,
        "publish_eligible": status == "fresh",
        "last_error": info.get("last_error"),
        "last_detail": info.get("last_detail"),
        "current_mode": info.get("current_mode"),
        "mode_detail": info.get("mode_detail"),
        "consecutive_failures": int(info.get("consecutive_failures") or 0),
        "successful_cities": list(info.get("successful_cities") or []),
        "failed_cities": list(info.get("failed_cities") or []),
        "stale_after_sec": stale_after_sec,
        "transient_failure_graced": transient_failure_graced,
    }


def _latest_iso(values: Iterable[Optional[str]]) -> Optional[str]:
    parsed = []
    for value in values:
        dt = _parse_iso(value)
        if dt is not None:
            parsed.append(dt)
    if not parsed:
        return None
    return max(parsed).astimezone(timezone.utc).isoformat(timespec="seconds")


def _derive_odds_source_from_city_state(state: Dict, now_ts: float) -> Optional[Dict]:
    """Use city-level live quote refreshes when the batch odds source marker lags.

    Hot-market/background refreshes update individual city odds without always
    updating the aggregate `runtime_sources["odds"]` row. The watchdog should
    follow the freshest usable city-level odds evidence, not page on that stale
    aggregate marker.
    """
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
    latest_live_at = _latest_iso(
        city_state.get("odds_updated_at") or city_state.get("odds_last_checked_at")
        for _, city_state in city_rows
        if city_state.get("odds_status") == "live_quotes"
    )
    latest_checked_at = _latest_iso(
        city_state.get("odds_last_checked_at") or city_state.get("odds_updated_at")
        for _, city_state in city_rows
    )
    stale_after_sec = SOURCE_STALE_AFTER_SEC["odds"]

    if live_cities:
        last_success_at = latest_live_at or latest_checked_at
        age_seconds = _age_seconds(last_success_at, now_ts)
        status = "fresh" if age_seconds is not None and age_seconds <= stale_after_sec else "stale"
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
            "successful_cities": _trim_list(live_cities),
            "failed_cities": _trim_list(failed_cities),
            "stale_after_sec": stale_after_sec,
            "transient_failure_graced": False,
        }

    if context_cities:
        age_seconds = _age_seconds(latest_checked_at, now_ts)
        status = "partial" if age_seconds is not None and age_seconds <= stale_after_sec else "stale"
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
            "successful_cities": _trim_list(context_cities),
            "failed_cities": _trim_list(failed_cities),
            "stale_after_sec": stale_after_sec,
            "transient_failure_graced": False,
        }

    if inactive_cities and not failed_cities:
        age_seconds = _age_seconds(latest_checked_at, now_ts)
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
            "stale_after_sec": stale_after_sec,
            "transient_failure_graced": False,
        }

    return None


def sync_odds_source_from_trade_feed(bot_state: Dict, trade_feed_payload: Optional[Dict]) -> Optional[Dict]:
    """Keep aggregate odds health aligned with the exported city-level trade feed.

    The trade-feed export is the place where city rows expose their live quote
    status. When that export succeeds after the minute snapshot was built, this
    sync prevents watchdog health from lagging behind the freshest market data.
    """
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
    latest_checked_at = _latest_iso(
        row.get("odds_last_checked_at") or row.get("odds_updated_at") or row.get("updated_at_utc")
        for row in cities
    )
    latest_live_at = _latest_iso(
        row.get("odds_updated_at") or row.get("odds_last_checked_at") or row.get("updated_at_utc")
        for row in live_rows
    )
    source = _ensure_source(bot_state, "odds", stale_after_sec=SOURCE_STALE_AFTER_SEC["odds"])

    def _city_codes(rows: Sequence[Dict]) -> List[str]:
        return _trim_list(row.get("icao") for row in rows)

    if live_rows:
        source.update(
            {
                "last_attempt_at": latest_checked_at,
                "last_success_at": latest_live_at or latest_checked_at,
                "status": "fresh",
                "last_error": None,
                "last_detail": (
                    f"city_live_quotes={len(live_rows)} "
                    f"context_only={len(context_rows)} inactive_market={len(inactive_rows)}"
                ),
                "consecutive_failures": 0,
                "successful_cities": _city_codes(live_rows),
                "failed_cities": _city_codes(failed_rows),
                "current_mode": "live_quotes",
                "mode_detail": "derived_from_trade_feed",
            }
        )
        return source

    if context_rows:
        source.update(
            {
                "last_attempt_at": latest_checked_at,
                "last_success_at": latest_checked_at,
                "status": "partial",
                "last_error": None,
                "last_detail": f"context_only={len(context_rows)} inactive_market={len(inactive_rows)}",
                "consecutive_failures": 0,
                "successful_cities": _city_codes(context_rows),
                "failed_cities": _city_codes(failed_rows),
                "current_mode": "cached_context_only",
                "mode_detail": "derived_from_trade_feed",
            }
        )
        return source

    if inactive_rows and not failed_rows:
        source.update(
            {
                "last_attempt_at": latest_checked_at,
                "last_success_at": latest_checked_at,
                "status": "standby",
                "last_error": None,
                "last_detail": f"inactive_market={len(inactive_rows)}",
                "consecutive_failures": 0,
                "successful_cities": [],
                "failed_cities": [],
                "current_mode": "inactive_market",
                "mode_detail": "derived_from_trade_feed",
            }
        )
        return source

    if failed_rows:
        source.update(
            {
                "last_attempt_at": latest_checked_at,
                "status": "failed",
                "last_error": "trade_feed_odds_unavailable",
                "last_detail": f"failed_or_unknown={len(failed_rows)}",
                "consecutive_failures": int(source.get("consecutive_failures") or 0) + 1,
                "successful_cities": [],
                "failed_cities": _city_codes(failed_rows),
                "current_mode": "unavailable",
                "mode_detail": "derived_from_trade_feed",
            }
        )
        return source

    return None


def _ltac_runtime_source() -> Dict:
    snapshot = read_ltac_model_snapshot()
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
        "age_seconds": _age_seconds(prediction_timestamp, _now_ts()),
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
        "stale_after_sec": SOURCE_STALE_AFTER_SEC["ltac_published_surface"],
        "snapshot": {
            "status": status,
            "fallback_used": bool(snapshot.get("fallback_used")),
            "prediction_timestamp": prediction_timestamp,
            "publish_block_reason": snapshot.get("publish_block_reason"),
            "requested_forecast_date": requested_day,
            "available_forecast_date": available_day,
        },
    }


def build_minute_runtime_snapshot(
    *,
    stations: Dict,
    state: Dict,
    bot_state: Dict,
    network_health: Dict,
    poll_interval: int,
) -> Dict:
    _ensure_runtime_structures(bot_state)
    now_ts = _now_ts()
    cycle = dict(bot_state.get("runtime_cycle") or {})
    station_count = len(stations or {})
    last_successful_cycle_at = bot_state.get("last_successful_cycle_at")
    cycle_age_seconds = _age_seconds(last_successful_cycle_at, now_ts)
    cycle_stale_after_sec = _runtime_stale_after_sec(poll_interval, station_count)
    cycle_started_age_seconds = _age_seconds(cycle.get("started_at"), now_ts)
    cycle_is_running = str(cycle.get("status") or "").lower() == "running"
    startup_ts = bot_state.get("startup_ts")
    startup_age_seconds = None
    try:
        if startup_ts is not None:
            startup_age_seconds = max(0, int(now_ts - float(startup_ts)))
    except Exception:
        startup_age_seconds = None
    startup_warming_up = cycle_age_seconds is None and startup_age_seconds is not None and startup_age_seconds <= STARTUP_CYCLE_GRACE_SEC

    city_rows = {
        icao: _build_station_row(
            icao,
            cfg,
            state[icao],
            poll_interval,
            now_ts,
            stale_after_sec=cycle_stale_after_sec,
        )
        for icao, cfg in stations.items()
    }
    source_rows = {
        name: _build_source_row(name, info, now_ts)
        for name, info in (bot_state.get("runtime_sources") or {}).items()
    }
    odds_source_from_city_state = _derive_odds_source_from_city_state(state, now_ts)
    current_odds_source = source_rows.get("odds") or {}
    if odds_source_from_city_state and (
        not current_odds_source
        or current_odds_source.get("status") in {"stale", "blocked", "unknown", "failed", "partial"}
        or (
            odds_source_from_city_state.get("status") == "fresh"
            and (
                current_odds_source.get("age_seconds") is None
                or odds_source_from_city_state.get("age_seconds", 10**9)
                < current_odds_source.get("age_seconds", 10**9)
            )
        )
    ):
        source_rows["odds"] = odds_source_from_city_state
    source_rows["ltac_published_surface"] = _ltac_runtime_source()

    if not TELEGRAM_LISTENER_ENABLED:
        source_rows.pop("telegram_listener", None)

    listener = source_rows.get("telegram_listener")
    listener_age = listener.get("age_seconds") if listener else None
    listener_stale_after = int((listener or {}).get("stale_after_sec") or LISTENER_STALE_SEC)
    listener_stale = bool(listener) and (
        listener.get("status") == "stale"
        or (
            listener.get("status") in {"failed", "blocked"}
            and (listener_age is None or listener_age > listener_stale_after)
        )
    )
    metar_pipeline_fresh = (source_rows.get("metar_pipeline") or {}).get("status") == "fresh"
    suppressed_metar_leg_issues = {"metar_avwx", "metar_noaa", "metar_checkwx"} if metar_pipeline_fresh else set()

    stale_cities = [icao for icao, row in city_rows.items() if row["status"] == "stale"]
    failed_cities = [icao for icao, row in city_rows.items() if row["status"] == "failed"]
    partial_cities = [icao for icao, row in city_rows.items() if row["status"] == "partial"]
    blocked_cities = [icao for icao, row in city_rows.items() if row["publish_status"] in {"blocked", "failed"}]
    stale_sources_all = [name for name, row in source_rows.items() if row["status"] == "stale" and name not in suppressed_metar_leg_issues]
    failed_sources_all = [name for name, row in source_rows.items() if row["status"] == "failed" and name not in suppressed_metar_leg_issues]
    partial_sources_all = [name for name, row in source_rows.items() if row["status"] == "partial" and name not in suppressed_metar_leg_issues]
    blocked_sources_all = [name for name, row in source_rows.items() if row.get("publish_status") == "blocked"]
    stale_sources = [name for name in stale_sources_all if name not in NON_CRITICAL_SOURCES]
    failed_sources = [name for name in failed_sources_all if name not in NON_CRITICAL_SOURCES]
    partial_sources = [name for name in partial_sources_all if name not in NON_CRITICAL_SOURCES]
    blocked_sources = [name for name in blocked_sources_all if name not in NON_CRITICAL_SOURCES]
    critical_failed_sources = list(failed_sources)
    critical_blocked_sources = list(blocked_sources)
    non_critical_source_issues = [
        name
        for name in set(failed_sources_all + blocked_sources_all + partial_sources_all + stale_sources_all)
        if name in NON_CRITICAL_SOURCES
    ]

    if cycle_is_running and cycle_started_age_seconds is not None:
        cycle_missing = cycle_started_age_seconds > cycle_stale_after_sec
    else:
        cycle_missing = cycle_age_seconds is None or cycle_age_seconds > cycle_stale_after_sec

    if cycle_missing and not startup_warming_up:
        overall_status = "alert"
    elif failed_cities or critical_failed_sources or critical_blocked_sources:
        overall_status = "alert"
    elif (
        stale_cities
        or stale_sources
        or partial_cities
        or partial_sources
        or listener_stale
    ):
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    snapshot = {
        "generated_at": _now_iso(),
        "overall_status": overall_status,
        "cycle": {
            "cycle_name": cycle.get("cycle_name") or "station_poll",
            "last_started_at": cycle.get("started_at"),
            "last_finished_at": cycle.get("finished_at"),
            "last_successful_cycle_at": last_successful_cycle_at,
            "cycle_duration_sec": cycle.get("duration_sec"),
            "cycle_status": cycle.get("status") or ("warming_up" if startup_warming_up else "unknown"),
            "cycle_age_seconds": cycle_age_seconds,
            "cycle_running_age_seconds": cycle_started_age_seconds if cycle_is_running else None,
            "cycle_stale_after_sec": cycle_stale_after_sec,
            "startup_age_seconds": startup_age_seconds,
            "startup_warming_up": startup_warming_up,
            "updated_cities": list(cycle.get("updated_cities") or []),
            "partial_cities": list(cycle.get("partial_cities") or []),
            "failed_cities": list(cycle.get("failed_cities") or []),
        },
        "network": network_health,
        "sources": source_rows,
        "cities": city_rows,
        "counts": {
            "cities_total": len(city_rows),
            "cities_fresh": sum(1 for row in city_rows.values() if row["status"] == "fresh"),
            "cities_stale": len(stale_cities),
            "cities_partial": len(partial_cities),
            "cities_failed": len(failed_cities),
            "cities_publish_blocked": len(blocked_cities),
            "sources_total": len(source_rows),
            "sources_stale": len(stale_sources),
            "sources_partial": len(partial_sources),
            "sources_failed": len(failed_sources),
        },
        "issues": {
            "cycle_missing": cycle_missing and not startup_warming_up,
            "startup_warming_up": startup_warming_up,
            "listener_stale": listener_stale,
            "stale_cities": stale_cities,
            "failed_cities": failed_cities,
            "partial_cities": partial_cities,
            "publish_blocked_cities": blocked_cities,
            "stale_sources": stale_sources,
            "failed_sources": failed_sources,
            "partial_sources": partial_sources,
            "publish_blocked_sources": blocked_sources,
            "non_critical_source_issues": non_critical_source_issues,
        },
    }
    return snapshot


def seed_startup_runtime_snapshot(
    *,
    stations: Dict,
    state: Dict,
    bot_state: Dict,
    network_health: Dict,
    poll_interval: int,
) -> Dict:
    snapshot = build_minute_runtime_snapshot(
        stations=stations,
        state=state,
        bot_state=bot_state,
        network_health=network_health,
        poll_interval=poll_interval,
    )
    write_minute_runtime_snapshot(snapshot)
    return snapshot


def write_minute_runtime_snapshot(snapshot: Dict) -> None:
    try:
        MINUTE_RUNTIME_STATE_FILE.write_text(
            json.dumps(snapshot, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        log_event("MinuteRuntime", f"[ERROR] failed to write minute snapshot: {exc}")


def read_minute_runtime_snapshot() -> Optional[Dict]:
    if not MINUTE_RUNTIME_STATE_FILE.exists():
        return None
    try:
        payload = json.loads(MINUTE_RUNTIME_STATE_FILE.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def log_runtime_issue(level: str, message: str, payload: Optional[Dict] = None) -> None:
    line = {"logged_at": _now_iso(), "level": level, "message": message, "payload": payload or {}}
    try:
        with open(MINUTE_RUNTIME_ALERTS_FILE, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass
    log_event("MinuteRuntime", f"[{level.upper()}] {message}")


def should_emit_runtime_alert(bot_state: Dict, key: str, cooldown_sec: int = ALERT_COOLDOWN_SEC) -> bool:
    _ensure_runtime_structures(bot_state)
    now_ts = _now_ts()
    last_ts = float(bot_state["runtime_alerts"].get(key, 0.0) or 0.0)
    if now_ts - last_ts < cooldown_sec:
        return False
    bot_state["runtime_alerts"][key] = now_ts
    return True


def _format_runtime_age_short(age_seconds: Optional[int]) -> str:
    if age_seconds is None:
        return "unknown"
    if age_seconds < 60:
        return f"{age_seconds}s"
    minutes = age_seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours = minutes // 60
    rem_minutes = minutes % 60
    if rem_minutes == 0:
        return f"{hours}h"
    return f"{hours}h{rem_minutes}m"


def _severity_rank(severity: str) -> int:
    return {"info": 0, "warning": 1, "error": 2, "recovered": 3}.get(str(severity), 0)


def _incident_repeat_sec(incident: Dict) -> int:
    explicit = incident.get("repeat_sec")
    if explicit is not None:
        return int(explicit)
    return WATCHDOG_REPEAT_SEC.get(str(incident.get("severity") or "warning"), 900)


def build_watchdog_incidents(minute_snapshot: Dict, network_health: Optional[Dict] = None) -> List[Dict]:
    incidents: List[Dict] = []
    issues = dict((minute_snapshot or {}).get("issues") or {})
    cycle = dict((minute_snapshot or {}).get("cycle") or {})
    sources = dict((minute_snapshot or {}).get("sources") or {})
    cities = dict((minute_snapshot or {}).get("cities") or {})

    if network_health and network_health.get("status") == "degraded":
        degraded_lines = list(network_health.get("degraded_lines") or [])
        degraded_names = [item.get("endpoint") for item in degraded_lines if item.get("endpoint")]
        if degraded_names:
            worst_age = max((item.get("last_success_age_sec") or 0) for item in degraded_lines)
            incidents.append(
                {
                    "key": "network:degraded",
                    "severity": "warning",
                    "summary": f"telegram/network degraded: {', '.join(degraded_names[:3])}",
                    "message": f"WATCHDOG WARNING: network degraded for {', '.join(degraded_names[:3])}, last success about {_format_runtime_age_short(worst_age)} ago",
                    "payload": {"endpoints": degraded_names, "network": network_health},
                }
            )

    if issues.get("startup_warming_up"):
        startup_age = cycle.get("startup_age_seconds")
        incidents.append(
            {
                "key": "runtime:start_warming_up",
                "severity": "info",
                "summary": "startup warming up",
                "message": f"WATCHDOG INFO: startup warmup, first successful minute cycle still pending after {_format_runtime_age_short(startup_age)}",
                "payload": {"cycle": cycle},
                "repeat_sec": 3600,
            }
        )

    if issues.get("cycle_missing"):
        cycle_age = cycle.get("cycle_age_seconds")
        incidents.append(
            {
                "key": "runtime:cycle_missing",
                "severity": "error",
                "summary": "minute cycle missing",
                "message": f"WATCHDOG ERROR: minute cycle missing for {_format_runtime_age_short(cycle_age)}",
                "payload": {"cycle": cycle},
            }
        )

    if issues.get("listener_stale"):
        listener = sources.get("telegram_listener") or {}
        incidents.append(
            {
                "key": "source:telegram_listener",
                "severity": "warning",
                "summary": "telegram listener stale",
                "message": f"WATCHDOG WARNING: telegram listener stale for {_format_runtime_age_short(listener.get('age_seconds'))}, bot loop alive",
                "payload": {"source": listener},
            }
        )

    source_names = sorted(
        set(issues.get("failed_sources") or [])
        | set(issues.get("stale_sources") or [])
        | set(issues.get("partial_sources") or [])
        | set(issues.get("publish_blocked_sources") or [])
        | set(issues.get("non_critical_source_issues") or [])
    )
    for source_name in source_names:
        source_row = dict(sources.get(source_name) or {})
        source_status = str(source_row.get("status") or "unknown")
        if is_non_critical_source(source_name):
            severity = "info"
        elif source_status == "failed":
            severity = "error"
        else:
            severity = "warning"
        descriptor = "non-critical" if is_non_critical_source(source_name) else "source"
        incidents.append(
            {
                "key": f"source:{source_name}",
                "severity": severity,
                "summary": f"{source_name} {source_status}",
                "message": (
                    f"WATCHDOG {severity.upper()}: {source_name} {source_status} for "
                    f"{_format_runtime_age_short(source_row.get('age_seconds'))} ({descriptor})"
                ),
                "payload": {"source_name": source_name, "source": source_row},
                "repeat_sec": 3600 if severity == "info" else None,
            }
        )

    for icao in sorted(issues.get("publish_blocked_cities") or []):
        city_row = dict(cities.get(icao) or {})
        reason = str(city_row.get("last_error") or city_row.get("publish_status") or "blocked")
        is_warmup_reason = is_watchdog_warmup_reason(reason, cycle.get("cycle_status"))
        severity = "info" if is_warmup_reason else "warning"
        incidents.append(
            {
                "key": f"city_publish:{icao}",
                "severity": severity,
                "summary": f"{icao} publish blocked",
                "message": (
                    f"WATCHDOG {severity.upper()}: {icao} publish {city_row.get('publish_status') or 'blocked'} "
                    f"because {reason}"
                ),
                "payload": {"icao": icao, "city": city_row, "cycle": cycle},
                "repeat_sec": 3600 if severity == "info" else None,
            }
        )

    return incidents


def emit_watchdog_incidents(
    bot_state: Dict,
    incidents: Sequence[Dict],
    *,
    log_fn=log_runtime_issue,
) -> List[Dict]:
    _ensure_runtime_structures(bot_state)
    now_ts = _now_ts()
    state = bot_state.setdefault(WATCHDOG_STATE_KEY, {})
    active_keys = set()
    emitted: List[Dict] = []

    for incident in incidents:
        key = str(incident["key"])
        active_keys.add(key)
        entry = state.get(key) or {}
        first_seen = float(entry.get("first_seen_ts") or now_ts)
        last_logged = float(entry.get("last_logged_ts") or 0.0)
        was_active = bool(entry.get("active"))
        previous_severity = str(entry.get("severity") or "")
        previous_summary = str(entry.get("summary") or "")
        severity = str(incident.get("severity") or "warning")
        summary = str(incident.get("summary") or key)
        message = str(incident.get("message") or summary)
        repeat_sec = _incident_repeat_sec(incident)

        should_emit = False
        if not was_active:
            first_seen = now_ts
            should_emit = True
        elif _severity_rank(severity) > _severity_rank(previous_severity):
            should_emit = True
        elif summary != previous_summary:
            should_emit = True
        elif now_ts - last_logged >= repeat_sec:
            duration = _format_runtime_age_short(int(max(0, now_ts - first_seen)))
            message = f"{message} (ongoing {duration})"
            should_emit = True

        state[key] = {
            "active": True,
            "severity": severity,
            "summary": summary,
            "first_seen_ts": first_seen,
            "last_seen_ts": now_ts,
            "last_logged_ts": now_ts if should_emit else last_logged,
            "payload": incident.get("payload") or {},
        }
        if should_emit:
            log_fn(severity, message, incident.get("payload") or {})
            emitted.append({"key": key, "severity": severity, "message": message})

    for key, entry in list(state.items()):
        if key in active_keys or not entry.get("active"):
            continue
        duration = _format_runtime_age_short(int(max(0, now_ts - float(entry.get("first_seen_ts") or now_ts))))
        summary = str(entry.get("summary") or key)
        recovery_message = f"WATCHDOG RECOVERED: {summary} after {duration}"
        log_fn("info", recovery_message, entry.get("payload") or {})
        emitted.append({"key": key, "severity": "recovered", "message": recovery_message})
        state[key] = {
            "active": False,
            "severity": "recovered",
            "summary": summary,
            "first_seen_ts": entry.get("first_seen_ts"),
            "last_seen_ts": now_ts,
            "last_logged_ts": now_ts,
            "payload": entry.get("payload") or {},
        }

    return emitted
