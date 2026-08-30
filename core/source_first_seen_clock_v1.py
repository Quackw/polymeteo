"""Immutable first-seen clocks for raw weather observations.

The legacy ``last_good_metar_at`` field is a last-successful-poll clock.  It is
updated even when a collector reads the same METAR again and therefore cannot
prove when that observation first entered Polymeteo.  This module keeps a
stable observation identity and preserves the first receipt time until the
source observation actually changes.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping


SCHEMA_VERSION = "source_first_seen_clock_v1"
MAX_OBSERVATION_CLOCKS = 32


def _utc(value: Any) -> datetime | None:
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


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def metar_observation_identity(payload: Mapping[str, Any] | None) -> str | None:
    """Return a stable identity for one source observation, never a poll.

    Raw METAR text is authoritative when present.  The bounded fallback uses
    only source-observation fields and deliberately excludes fetch/age clocks,
    which change on repeated polls.
    """

    if not isinstance(payload, Mapping):
        return None
    raw = _text(payload.get("raw") or payload.get("_source_raw"))
    if raw is not None:
        normalized_raw = " ".join(raw.split())
        for transport_prefix in ("METAR ", "SPECI "):
            if normalized_raw.startswith(transport_prefix):
                normalized_raw = normalized_raw[len(transport_prefix):]
                break
        material: dict[str, Any] = {"raw": normalized_raw}
    else:
        material = {
            key: payload.get(key)
            for key in (
                "reportTime", "observation_time", "observed_at_utc",
                "timestamp_utc", "time_utc", "temp_c", "temp_c_precise",
                "dewpoint_c", "wind_direction_deg", "wind_speed_knots",
                "wind_gust_knots", "cloud_cover_category", "phenomena",
            )
            if payload.get(key) is not None
        }
    if not material:
        return None
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def advance_first_seen_clock(
    *,
    previous_observation_id: Any,
    previous_first_seen_at_utc: Any,
    previous_first_seen_by_id: Mapping[str, Any] | None = None,
    payload: Mapping[str, Any] | None,
    received_at_utc: Any,
) -> dict[str, Any]:
    """Preserve first receipt for a repeated observation; advance on change.

    A poll can traverse more than one provider representation before choosing
    its final payload.  The bounded identity map prevents an ``A -> B -> A``
    traversal from falsely resetting A's original first-seen clock.
    """

    observation_id = metar_observation_identity(payload)
    received = _utc(received_at_utc)
    previous_first_seen = _utc(previous_first_seen_at_utc)
    if observation_id is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NO_EVIDENCE",
            "reason": "source_observation_identity_missing",
            "source_observation_id": None,
            "source_first_seen_at_utc": None,
            "observation_changed": None,
            "decision_influence": False,
        }
    if received is None:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NO_EVIDENCE",
            "reason": "source_received_clock_missing",
            "source_observation_id": observation_id,
            "source_first_seen_at_utc": None,
            "observation_changed": None,
            "decision_influence": False,
        }
    history = {
        str(key): parsed.isoformat(timespec="seconds")
        for key, value in (previous_first_seen_by_id or {}).items()
        if str(key) and (parsed := _utc(value)) is not None
    }
    historical_first_seen = _utc(history.get(observation_id))
    repeated = historical_first_seen is not None or (
        str(previous_observation_id or "") == observation_id
        and previous_first_seen is not None
    )
    first_seen = (
        historical_first_seen
        or (previous_first_seen if repeated else None)
        or received
    )
    history[observation_id] = first_seen.isoformat(timespec="seconds")
    history = dict(list(history.items())[-MAX_OBSERVATION_CLOCKS:])
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "PROVEN",
        "reason": (
            "same_source_observation_first_seen_preserved"
            if repeated else "new_source_observation_first_seen_recorded"
        ),
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": first_seen.isoformat(timespec="seconds"),
        "source_first_seen_by_id": history,
        "observation_changed": not repeated,
        "decision_influence": False,
    }
