import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from core.ltac_provider import read_ltac_model_snapshot
from core.minute_runtime_watchdog import (
    NON_CRITICAL_SOURCES,
    WATCHDOG_STATE_KEY,
    build_watchdog_incidents as _build_watchdog_incidents_impl,
    emit_watchdog_incidents as _emit_watchdog_incidents_impl,
    is_non_critical_source,
    is_watchdog_warmup_reason,
)
from core.minute_runtime_source_health import (
    _latest_iso as _source_latest_iso,
    build_ltac_runtime_source,
    derive_odds_source_from_city_state,
    derive_odds_source_from_trade_feed,
    sync_odds_source_from_trade_feed as _sync_odds_source_from_trade_feed,
)
from project_config import TELEGRAM_LISTENER_ENABLED
from project_paths import runtime_file
from core.project_runtime import log_event


MINUTE_RUNTIME_STATE_FILE = runtime_file("polymeteo_minute_state.json")
TRADE_FEED_RUNTIME_FILE = runtime_file("polytrade_signals.json")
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


def _runtime_cgroup_dir() -> Optional[Path]:
    """Resolve this process' cgroup-v2 directory without shelling out."""
    try:
        for line in Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines():
            parts = line.split(":", 2)
            if len(parts) == 3 and parts[0] == "0":
                return Path("/sys/fs/cgroup") / parts[2].lstrip("/")
    except Exception:
        return None
    return None


def _read_cgroup_value(name: str) -> Optional[str]:
    base = _runtime_cgroup_dir()
    if base is None:
        return None
    try:
        return (base / name).read_text(encoding="utf-8").strip()
    except Exception:
        return None


def _cgroup_number(value: Optional[str]) -> Optional[int]:
    if value in {None, "", "max"}:
        return None
    try:
        return max(0, int(str(value)))
    except (TypeError, ValueError):
        return None


def runtime_memory_health() -> Dict[str, Any]:
    """Expose cgroup pressure instead of treating a live PID as healthy."""
    current = _cgroup_number(_read_cgroup_value("memory.current"))
    high = _cgroup_number(_read_cgroup_value("memory.high"))
    maximum = _cgroup_number(_read_cgroup_value("memory.max"))
    swap_current = _cgroup_number(_read_cgroup_value("memory.swap.current"))
    swap_max = _cgroup_number(_read_cgroup_value("memory.swap.max"))
    events = {}
    for line in (_read_cgroup_value("memory.events") or "").splitlines():
        key, _, raw_value = line.partition(" ")
        parsed = _cgroup_number(raw_value)
        if key and parsed is not None:
            events[key] = parsed

    high_ratio = (current / high) if current is not None and high else None
    swap_ratio = (
        swap_current / swap_max
        if swap_current is not None and swap_max else None
    )
    if current is None:
        status = "unavailable"
        reason = "cgroup_memory_current_unavailable"
    elif (high is not None and current >= high) or (
        swap_ratio is not None and swap_ratio >= 0.98
    ):
        status = "alert"
        reason = "memory_high_exceeded_or_swap_exhausted"
    elif (high_ratio is not None and high_ratio >= 0.90) or (
        swap_ratio is not None and swap_ratio >= 0.80
    ):
        status = "degraded"
        reason = "memory_pressure_margin_low"
    else:
        status = "healthy"
        reason = "memory_pressure_within_limits"
    return {
        "status": status,
        "reason": reason,
        "current_bytes": current,
        "high_bytes": high,
        "max_bytes": maximum,
        "swap_current_bytes": swap_current,
        "swap_max_bytes": swap_max,
        "high_ratio": round(high_ratio, 6) if high_ratio is not None else None,
        "swap_ratio": round(swap_ratio, 6) if swap_ratio is not None else None,
        "events": events,
    }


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


def _startup_warmup_in_progress(
    *,
    cycle_age_seconds: Optional[int],
    startup_age_seconds: Optional[int],
    cycle: Dict,
    source_rows: Dict[str, Dict],
    station_count: int,
) -> bool:
    startup_candidate = (
        cycle_age_seconds is None
        and startup_age_seconds is not None
        and startup_age_seconds <= STARTUP_CYCLE_GRACE_SEC
    )
    if not startup_candidate:
        return False

    progressed_cities = len(list(cycle.get("updated_cities") or [])) + len(list(cycle.get("partial_cities") or []))
    minimum_ready_cities = min(5, max(1, station_count // 10))
    core_source_names = ("metar_pipeline", "models", "forecast")
    core_sources_ready = all(
        not source_rows.get(name)
        or str((source_rows.get(name) or {}).get("status") or "") in {"fresh", "partial", "standby"}
        for name in core_source_names
    )
    listener_ready = True
    if TELEGRAM_LISTENER_ENABLED:
        listener_ready = str((source_rows.get("telegram_listener") or {}).get("status") or "") == "fresh"

    if progressed_cities >= minimum_ready_cities and core_sources_ready and listener_ready:
        return False
    return True


def _is_benign_non_critical_source_issue(name: str, row: Dict[str, Any]) -> bool:
    source_name = str(name or "").strip()
    if source_name != "satellite":
        return False
    if str((row or {}).get("status") or "") != "partial":
        return False
    if row.get("last_error") not in {None, ""}:
        return False
    detail = str((row or {}).get("last_detail") or "")
    if "no_hourly_coverage=" not in detail:
        return False
    if "invalid_payloads=0" not in detail:
        return False
    return bool((row or {}).get("successful_cities")) and bool((row or {}).get("failed_cities"))


def _ensure_runtime_structures(bot_state: Dict) -> None:
    bot_state.setdefault("runtime_sources", {})
    bot_state.setdefault("runtime_cycle", {})
    bot_state.setdefault("runtime_alerts", {})
    bot_state.setdefault(WATCHDOG_STATE_KEY, {})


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


def update_cycle_progress(
    bot_state: Dict,
    *,
    updated_cities: Iterable[str],
    partial_cities: Iterable[str],
    failed_cities: Iterable[str],
) -> Dict:
    """Expose in-flight station progress before the full cycle finishes."""
    _ensure_runtime_structures(bot_state)
    cycle = bot_state.setdefault("runtime_cycle", {})
    cycle.setdefault("cycle_name", "station_poll")
    cycle.setdefault("started_at", _now_iso())
    cycle["status"] = cycle.get("status") or "running"
    cycle["updated_cities"] = _trim_list(updated_cities)
    cycle["partial_cities"] = _trim_list(partial_cities)
    cycle["failed_cities"] = _trim_list(failed_cities)
    return cycle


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


def should_emit_partial_trade_feed_export(
    *,
    poll_index: int,
    cycle_started_at: float,
    last_export_poll_index: Optional[int],
    last_export_elapsed_sec: Optional[float],
    refresh_every_cities: int,
    refresh_every_sec: int,
    now_ts: Optional[float] = None,
) -> bool:
    refresh_every_cities = max(1, int(refresh_every_cities or 1))
    refresh_every_sec = max(1, int(refresh_every_sec or 1))
    if poll_index <= 0:
        return False

    now_ts = _now_ts() if now_ts is None else float(now_ts)
    elapsed_sec = max(0.0, now_ts - float(cycle_started_at or now_ts))
    cities_since_export = poll_index if last_export_poll_index is None else max(0, poll_index - int(last_export_poll_index))
    secs_since_export = elapsed_sec if last_export_elapsed_sec is None else max(0.0, elapsed_sec - float(last_export_elapsed_sec))

    return cities_since_export >= refresh_every_cities or secs_since_export >= refresh_every_sec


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


def _derive_odds_source_from_city_state(state: Dict, now_ts: float) -> Optional[Dict]:
    """Use city-level live quote refreshes when the batch odds source marker lags.

    Hot-market/background refreshes update individual city odds without always
    updating the aggregate `runtime_sources["odds"]` row. The watchdog should
    follow the freshest usable city-level odds evidence, not page on that stale
    aggregate marker.
    """
    return derive_odds_source_from_city_state(
        state,
        now_ts,
        age_seconds_fn=_age_seconds,
        trim_list_fn=_trim_list,
        latest_iso_fn=lambda values: _source_latest_iso(values, parse_iso_fn=_parse_iso),
        source_stale_after_sec=SOURCE_STALE_AFTER_SEC["odds"],
    )


def _load_runtime_trade_feed_payload() -> Optional[Dict]:
    if not TRADE_FEED_RUNTIME_FILE.exists():
        return None
    try:
        payload = json.loads(TRADE_FEED_RUNTIME_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def _derive_odds_source_from_trade_feed(now_ts: float) -> Optional[Dict]:
    payload = _load_runtime_trade_feed_payload()
    if not payload:
        return None
    return derive_odds_source_from_trade_feed(
        payload,
        now_ts,
        age_seconds_fn=_age_seconds,
        trim_list_fn=_trim_list,
        latest_iso_fn=lambda values: _source_latest_iso(values, parse_iso_fn=_parse_iso),
        source_stale_after_sec=SOURCE_STALE_AFTER_SEC["odds"],
    )


def sync_odds_source_from_trade_feed(bot_state: Dict, trade_feed_payload: Optional[Dict]) -> Optional[Dict]:
    """Keep aggregate odds health aligned with the exported city-level trade feed.

    The trade-feed export is the place where city rows expose their live quote
    status. When that export succeeds after the minute snapshot was built, this
    sync prevents watchdog health from lagging behind the freshest market data.
    """
    return _sync_odds_source_from_trade_feed(
        bot_state,
        trade_feed_payload,
        ensure_source_fn=_ensure_source,
        trim_list_fn=_trim_list,
        latest_iso_fn=lambda values: _source_latest_iso(values, parse_iso_fn=_parse_iso),
        source_stale_after_sec=SOURCE_STALE_AFTER_SEC["odds"],
    )


def _ltac_runtime_source() -> Dict:
    return build_ltac_runtime_source(
        read_ltac_model_snapshot(),
        now_ts=_now_ts(),
        age_seconds_fn=_age_seconds,
        source_stale_after_sec=SOURCE_STALE_AFTER_SEC["ltac_published_surface"],
    )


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
    memory_health = runtime_memory_health()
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
        current_odds_source = source_rows["odds"]

    odds_source_from_trade_feed = _derive_odds_source_from_trade_feed(now_ts)
    if odds_source_from_trade_feed and (
        not current_odds_source
        or current_odds_source.get("status") in {"stale", "blocked", "unknown", "failed", "partial"}
        or (
            odds_source_from_trade_feed.get("status") == "fresh"
            and (
                current_odds_source.get("age_seconds") is None
                or odds_source_from_trade_feed.get("age_seconds", 10**9)
                < current_odds_source.get("age_seconds", 10**9)
            )
        )
    ):
        source_rows["odds"] = odds_source_from_trade_feed
    source_rows["ltac_published_surface"] = _ltac_runtime_source()

    if not TELEGRAM_LISTENER_ENABLED:
        source_rows.pop("telegram_listener", None)

    startup_warming_up = _startup_warmup_in_progress(
        cycle_age_seconds=cycle_age_seconds,
        startup_age_seconds=startup_age_seconds,
        cycle=cycle,
        source_rows=source_rows,
        station_count=station_count,
    )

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
        and not _is_benign_non_critical_source_issue(name, source_rows.get(name) or {})
    ]

    if cycle_is_running and cycle_started_age_seconds is not None:
        cycle_missing = cycle_started_age_seconds > cycle_stale_after_sec
    else:
        cycle_missing = cycle_age_seconds is None or cycle_age_seconds > cycle_stale_after_sec

    if memory_health.get("status") == "alert":
        overall_status = "alert"
    elif cycle_missing and not startup_warming_up:
        overall_status = "alert"
    elif failed_cities or critical_failed_sources or critical_blocked_sources:
        overall_status = "alert"
    elif (
        stale_cities
        or stale_sources
        or partial_cities
        or partial_sources
        or listener_stale
        or memory_health.get("status") == "degraded"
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
        "resources": {"memory": memory_health},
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
            "memory_pressure": memory_health.get("status") in {"degraded", "alert"},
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


def build_watchdog_incidents(minute_snapshot: Dict, network_health: Optional[Dict] = None) -> List[Dict]:
    return _build_watchdog_incidents_impl(minute_snapshot, network_health)


def emit_watchdog_incidents(
    bot_state: Dict,
    incidents: Sequence[Dict],
    *,
    log_fn=log_runtime_issue,
) -> List[Dict]:
    _ensure_runtime_structures(bot_state)
    return _emit_watchdog_incidents_impl(
        bot_state,
        incidents,
        log_fn=log_fn,
        now_ts_fn=_now_ts,
    )
