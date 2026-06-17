from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional, Sequence, Set


WATCHDOG_REPEAT_SEC = {
    "info": 3600,
    "warning": 900,
    "error": 300,
    "recovered": 3,
}
WATCHDOG_STATE_KEY = "runtime_watchdog_state"
WATCHDOG_WARMUP_REASONS = {"trade_snapshot_not_ready"}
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


def is_non_critical_source(source_name: Optional[str]) -> bool:
    return str(source_name or "") in NON_CRITICAL_SOURCES


def is_watchdog_warmup_reason(reason: Optional[str], cycle_status: Optional[str] = None) -> bool:
    normalized_reason = str(reason or "")
    normalized_cycle = str(cycle_status or "")
    return normalized_reason in WATCHDOG_WARMUP_REASONS or (
        normalized_reason == "blocked" and normalized_cycle == "warming_up"
    )


def _listener_stale_is_brief(listener: Dict) -> bool:
    age_seconds = listener.get("age_seconds")
    stale_after_sec = int(listener.get("stale_after_sec") or 90)
    try:
        if age_seconds is None:
            return False
        return int(age_seconds) <= stale_after_sec + 60
    except (TypeError, ValueError):
        return False


def _is_hko_passport_only_publish_block(
    *,
    icao: str,
    city_row: Dict,
    issues: Dict,
) -> bool:
    publish_blocked = {str(item).upper() for item in (issues.get("publish_blocked_cities") or [])}
    failed_cities = {str(item).upper() for item in (issues.get("failed_cities") or [])}
    stale_cities = {str(item).upper() for item in (issues.get("stale_cities") or [])}
    failed_sources = {str(item) for item in (issues.get("failed_sources") or [])}
    stale_sources = {str(item) for item in (issues.get("stale_sources") or [])}
    reason = str(city_row.get("last_error") or city_row.get("publish_status") or "").strip()
    return (
        str(icao or "").upper() == "HKO"
        and reason == "metar_unavailable"
        and publish_blocked == {"HKO"}
        and not failed_cities
        and not stale_cities
        and not failed_sources
        and not stale_sources
    )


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
        brief_listener_stale = _listener_stale_is_brief(listener)
        incidents.append(
            {
                "key": "source:telegram_listener",
                "severity": "info" if brief_listener_stale else "warning",
                "summary": "telegram listener stale",
                "message": (
                    f"WATCHDOG {'INFO' if brief_listener_stale else 'WARNING'}: "
                    f"telegram listener stale for {_format_runtime_age_short(listener.get('age_seconds'))}, bot loop alive"
                ),
                "payload": {"source": listener},
                "repeat_sec": 3600 if brief_listener_stale else None,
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
        warmup_reason = is_watchdog_warmup_reason(reason, cycle.get("cycle_status"))
        hko_passport_only = _is_hko_passport_only_publish_block(
            icao=icao,
            city_row=city_row,
            issues=issues,
        )
        severity = "info" if (warmup_reason or hko_passport_only) else "warning"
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
    log_fn: Callable[[str, str, Optional[Dict]], None],
    now_ts_fn: Callable[[], float] = time.time,
) -> List[Dict]:
    now_ts = now_ts_fn()
    state = bot_state.setdefault(WATCHDOG_STATE_KEY, {})
    active_keys: Set[str] = set()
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
