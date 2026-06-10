"""Freshness and state helpers for source response integrity audit.

Pure helpers only: no report writes, no source fetches, no gate/TG/live side
effects. The active audit entrypoint remains
``scripts/source_response_integrity_audit.py``.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping

CITY_QC_STALE_WARNING_MIN = 45
OBS_STALE_WARNING_MIN = 25
RUNTIME_STALE_WARNING_MIN = 20


def observation_and_market_fresh(row: Mapping[str, Any]) -> bool:
    """City QC can lag while live obs and market topology are still usable."""
    fastest_obs_age = safe_float(row.get("fastest_obs_age_min"))
    return (
        fastest_obs_age is not None
        and fastest_obs_age < OBS_STALE_WARNING_MIN
        and row.get("actual_bucket_scanned") is not False
        and bool(str(row.get("scanned_strikes") or "").strip())
        and (row.get("topology_status") not in {"", None, "missing"})
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def age_minutes(value: Any, *, now: datetime) -> float | None:
    dt = parse_dt(value)
    if dt is None:
        return None
    return round(max(0.0, (now - dt).total_seconds() / 60.0), 2)


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def effective_metar_age_from_state(
    qc: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    now: datetime,
) -> tuple[float | None, float | None, str]:
    """Prefer fresh observed METAR state over a stale QC age snapshot.

    The live runtime can refresh ``last_good_metar`` between source-QC cycles.
    When that happens, the QC contract may still carry a stale ``metar_age_min``
    even though the city state already has a fresh raw METAR. Keep the audit
    conservative, but do not page a false stale-observation critical.
    """

    qc_age = safe_float(qc.get("metar_age_min"))
    last_good = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), Mapping) else {}
    last_good_age = safe_float(last_good.get("obs_age_min"))
    if last_good_age is None:
        last_good_age = age_minutes(
            last_good.get("obs_dt") or last_good.get("time_utc") or last_good.get("valid_time_utc"),
            now=now,
        )

    if last_good_age is not None and (qc_age is None or last_good_age + 5.0 < qc_age):
        return last_good_age, qc_age, "last_good_metar"
    return qc_age, qc_age, "source_qc"


def join_flags(*values: Any) -> str:
    flags: list[str] = []
    for value in values:
        if isinstance(value, list):
            flags.extend(str(item) for item in value if str(item))
        elif isinstance(value, str):
            flags.extend(item for item in value.split("|") if item)
    return "|".join(sorted(dict.fromkeys(flags)))


def latest_topology_by_icao(rows: Iterable[Mapping[str, str]], local_date: str | None) -> dict[str, Mapping[str, str]]:
    out: dict[str, Mapping[str, str]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        if local_date and row.get("local_date") != local_date:
            continue
        previous = out.get(icao)
        if previous is None or int(row.get("open_child_market_count") or 0) > int(previous.get("open_child_market_count") or 0):
            out[icao] = row
    return out


def row_status(issue_severity: Counter[str]) -> str:
    if issue_severity.get("critical"):
        return "critical"
    if issue_severity.get("warning"):
        return "warning"
    return "ok"
