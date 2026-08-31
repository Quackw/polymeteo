#!/usr/bin/env python3
"""Request the existing causal ladder only for a newly proven NOAA maximum.

This is a scheduling gate, not a weather or trading model.  It compares the
fresh executor state with the health-guarded server68 state and the high-water
already captured by the canonical ladder.  A zero exit status means that the
existing full ladder should run now; a non-zero status means that the normal
five-minute timer remains sufficient.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.market_source_passports import (  # noqa: E402
    NOAA_WRH_SETTLEMENT_STATIONS,
    market_source_passport,
)
from core.event_source_authority_v1 import (  # noqa: E402
    NOAA_WRH,
    declared_event_station_dates,
    exact_event_source_authority,
)
from core.peak_timing_advisory import ICAO_TIMEZONES  # noqa: E402


SCHEMA_VERSION = "source_first_seen_reached_trigger_v1"
PULL_BATCH_SCHEMA_VERSION = "source_high_water_receipt_pull_batch_v1"
FAHRENHEIT_TRIGGER_BOUNDARY_ID = (
    "FAHRENHEIT_SOURCE_FIRST_TRIGGER_V1_20260828T164500Z"
)
FAHRENHEIT_TRIGGER_BOUNDARY_UTC = datetime(
    2026, 8, 28, 16, 45, tzinfo=timezone.utc,
)
DEFAULT_EXECUTOR_STATE = Path("/opt/polymeteo_executor/data/day_state.json")
DEFAULT_HEALTH_STATE = ROOT / "outputs" / "weather_day_state_full_shadow.json"
DEFAULT_LADDER_STATE = (
    ROOT / "outputs" / "temperature_ladder_books" / "state.json"
)
DEFAULT_SOURCE_CONTRACT = Path(
    "/opt/weather-hunt/state/server68/outputs/"
    "settlement_source_identity_runtime_v1/latest.json"
)
DEFAULT_CLAIM_LIMIT = 512


def summary_payload(
    *,
    checked_at_utc: datetime,
    candidates: list[dict[str, Any]],
    diagnostics: list[dict[str, Any]],
) -> dict[str, Any]:
    """Return bounded operational output without duplicating fleet contracts.

    Full evidence remains in the canonical source contract and claim state.
    This projection is only stdout for journald and cannot affect scheduling.
    """

    reasons = Counter(str(row.get("reason") or "unknown") for row in diagnostics)
    return {
        "schema_version": SCHEMA_VERSION,
        "checked_at_utc": checked_at_utc.isoformat(),
        "trigger": bool(candidates),
        "candidate_count": len(candidates),
        "candidate_identities": [
            {
                "station": row.get("station"),
                "local_date": row.get("local_date"),
                "source_observation_id": row.get("source_observation_id"),
                "source_high_water_c": row.get("source_high_water_c"),
                "canonical_ladder_high_water_c": row.get(
                    "canonical_ladder_high_water_c"
                ),
            }
            for row in candidates
        ],
        "diagnostic_count": len(diagnostics),
        "diagnostic_reason_counts": dict(sorted(reasons.items())),
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def _read(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def claim_new_candidates(
    candidates: list[dict[str, Any]],
    *,
    claim_state: dict[str, Any],
    claimed_at_utc: datetime,
    limit: int = DEFAULT_CLAIM_LIMIT,
    retry_claimed_pending: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Claim each source observation once before the long ladder starts.

    The source observation id is immutable and station/date scoped.  Claiming
    it in ExecCondition prevents a second executor pull from scheduling the
    same heavy ladder while the first run is still updating canonical state.
    """

    prior = claim_state.get("claims")
    prior = prior if isinstance(prior, dict) else {}
    claims = dict(prior)
    fresh: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    for candidate in candidates:
        observation_id = str(candidate.get("source_observation_id") or "")
        station = str(candidate.get("station") or "").upper()
        local_date = str(candidate.get("local_date") or "")
        identity = f"{station}|{local_date}|{observation_id}"
        if not observation_id:
            duplicate = dict(candidate)
            duplicate["reason"] = "source_observation_id_missing"
            duplicates.append(duplicate)
            continue
        if identity in claims:
            existing = claims[identity]
            immutable_fields = (
                "station",
                "local_date",
                "source_observation_id",
                "source_first_seen_at_utc",
                "source_observed_at_utc",
                "source_high_water_c",
                "canonical_ladder_high_water_c",
            )
            identity_unchanged = all(
                str(existing.get(field) or "")
                == str(candidate.get(field) or "")
                for field in immutable_fields
            )
            duplicate = dict(candidate)
            duplicate["reason"] = (
                "source_observation_already_claimed"
                if identity_unchanged
                else "source_observation_claim_identity_changed"
            )
            duplicate["claimed_at_utc"] = claims[identity].get("claimed_at_utc")
            duplicates.append(duplicate)
            # A start request issued while the ladder unit is already active
            # is intentionally a no-op in systemd.  Keep requesting the exact
            # immutable claim on later executor pulls until the canonical
            # ladder high-water catches up.  No second concurrent collector is
            # possible and a changed claim always fails closed above.
            if retry_claimed_pending and identity_unchanged:
                retry = dict(candidate)
                retry["reason"] = "pending_exact_claim_retry"
                fresh.append(retry)
            continue
        # Preserve the complete pre-ladder causal comparison.  The ladder
        # run updates its own high-water before the downstream source bridge
        # executes, so identity alone is insufficient to prove the transition
        # which scheduled that run.  These fields are copied from the exact
        # trigger candidate before any canonical state is changed.
        claims[identity] = {
            **candidate,
            "station": station,
            "local_date": local_date,
            "source_observation_id": observation_id,
            "claimed_at_utc": claimed_at_utc.isoformat(),
        }
        fresh.append(candidate)
    if len(claims) > limit:
        ordered = sorted(
            claims.items(), key=lambda item: str(item[1].get("claimed_at_utc") or "")
        )
        claims = dict(ordered[-limit:])
    return fresh, duplicates, {
        "schema_version": "source_first_seen_reached_trigger_claim_state_v2",
        "updated_at_utc": claimed_at_utc.isoformat(),
        "claims": claims,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _station_row(state: dict[str, Any], station: str) -> dict[str, Any]:
    row = state.get(station)
    return row if isinstance(row, dict) else {}


def _metar_observed_at(
    metar: dict[str, Any], *, first_seen_at_utc: datetime | None,
) -> datetime | None:
    """Recover the observation clock carried by the causal METAR row.

    The executor parser can retain the canonical ``DDHHMMZ`` group while
    leaving ``obs_dt`` null.  This is still source evidence, not fetch-time
    inference: resolve that group against the already-proven first-seen clock
    and choose the nearest matching calendar date.  Fail closed when neither
    an ISO clock nor a canonical METAR clock exists.
    """

    if first_seen_at_utc is None:
        return None
    raw = str(metar.get("raw") or metar.get("_source_raw") or "")
    match = re.search(r"(?:^|\s)(\d{2})(\d{2})(\d{2})Z(?:\s|$)", raw)
    candidates: list[datetime] = []
    if match:
        day, hour, minute = (int(part) for part in match.groups())
        for delta in range(-31, 32):
            candidate_date = (first_seen_at_utc + timedelta(days=delta)).date()
            if candidate_date.day != day:
                continue
            candidates.append(datetime(
                candidate_date.year, candidate_date.month, candidate_date.day,
                hour, minute, tzinfo=timezone.utc,
            ))
    if candidates:
        # The canonical DDHHMMZ group is the observation clock signed by the
        # source bulletin.  Some executor projections round ``obs_dt`` to the
        # next model hour (for example raw 300750Z paired with obs_dt 08:00).
        # Prefer the bulletin clock so that a harmless projection defect
        # cannot either invent a future observation or delay the receipt path.
        return min(candidates, key=lambda value: abs(value - first_seen_at_utc))
    for key in ("obs_dt", "observed_at_utc", "timestamp_utc", "valid_time_utc"):
        direct = _time(metar.get(key))
        if direct is not None:
            return direct
    if not match:
        clock = re.fullmatch(
            r"\s*(\d{1,2}):(\d{2})Z?\s*", str(metar.get("time_utc") or ""),
        )
        if clock:
            hour, minute = (int(part) for part in clock.groups())
            for delta in (-1, 0, 1):
                candidate_date = (first_seen_at_utc + timedelta(days=delta)).date()
                candidates.append(datetime(
                    candidate_date.year, candidate_date.month, candidate_date.day,
                    hour, minute, tzinfo=timezone.utc,
                ))
    if not candidates:
        return None
    return min(candidates, key=lambda value: abs(value - first_seen_at_utc))


def _identity(row: dict[str, Any]) -> dict[str, Any]:
    metar = row.get("last_good_metar")
    metar = metar if isinstance(metar, dict) else {}
    observation_id = str(row.get("last_good_metar_observation_id") or "")
    first_seen_by_id = row.get("last_good_metar_first_seen_by_id")
    first_seen_by_id = (
        first_seen_by_id if isinstance(first_seen_by_id, dict) else {}
    )
    first_seen = first_seen_by_id.get(observation_id)
    if not first_seen:
        first_seen = row.get("last_good_metar_first_seen_at")
    first_seen_at_utc = _time(first_seen)
    return {
        "local_date": str(row.get("date") or ""),
        "day_max_c": _number(row.get("day_max")),
        "current_temp_c": _number(metar.get("temp_c")),
        "observed_at_utc": _metar_observed_at(
            metar, first_seen_at_utc=first_seen_at_utc,
        ),
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": first_seen_at_utc,
        "source_first_seen_status": str(
            row.get("last_good_metar_first_seen_status") or ""
        ),
        "source_station": str(metar.get("icao") or "").upper(),
    }


def find_trigger_candidates(
    *,
    executor_state: dict[str, Any],
    health_state: dict[str, Any],
    ladder_state: dict[str, Any],
    now_utc: datetime,
    source_contract: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return exact proven advances and bounded diagnostic rejections."""

    ladder_highs = ladder_state.get("aviation_max_by_case")
    ladder_highs = ladder_highs if isinstance(ladder_highs, dict) else {}
    candidates: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    if source_contract is None:
        # Unit tests and already-queued pre-boundary requests retain the
        # narrow legacy universe. Production always supplies the published
        # exact-event contract below.
        stations = set(NOAA_WRH_SETTLEMENT_STATIONS)
    else:
        stations = {
            station
            for station, _ in declared_event_station_dates(
                source_contract, provider=NOAA_WRH,
            )
        }
    for station in sorted(stations):
        direct_row = _station_row(executor_state, station)
        guarded_row = _station_row(health_state, station)
        if not direct_row and not guarded_row:
            continue
        direct = _identity(direct_row)
        guarded = _identity(guarded_row)
        reason = ""
        event_authority: dict[str, Any] | None = None
        if source_contract is not None:
            event_authority, authority_reason = exact_event_source_authority(
                source_contract, station=station, local_date=direct["local_date"],
            )
            if event_authority is None:
                reason = authority_reason
            elif event_authority.get("provider") != NOAA_WRH:
                reason = "event_source_provider_not_noaa_wrh"
            elif event_authority.get("market_unit") not in {"C", "F"}:
                reason = "market_unit_not_supported_by_transition_bridge"
            elif (
                event_authority.get("market_unit") == "F"
                and (
                    direct["source_first_seen_at_utc"] is None
                    or direct["source_first_seen_at_utc"]
                    < FAHRENHEIT_TRIGGER_BOUNDARY_UTC
                )
            ):
                # The scheduler may accelerate Fahrenheit markets only after
                # the exact interval route and atomic source binding are both
                # deployed. Older observations remain diagnostic and continue
                # through the normal five-minute collector without backfill.
                reason = "fahrenheit_trigger_preboundary_source_event"
        else:
            passport = market_source_passport(station)
            if not (
                passport.market_station == station
                and passport.settlement_station == station
                and passport.live_temperature_station == station
            ):
                reason = "source_passport_identity_mismatch"
        if not reason:
            if not direct["local_date"]:
                reason = "executor_local_date_missing"
            # Server174 is the canonical owner of the source observation and
            # its first-seen clock. The server68 health shadow is contextual;
            # an unrelated stale city must not suppress this exact station.
            elif (
                guarded["local_date"]
                and guarded["local_date"] != direct["local_date"]
            ):
                reason = "executor_health_local_date_mismatch"
            elif direct["source_station"] != station:
                reason = "source_station_mismatch"
            elif direct["source_first_seen_status"] != "PROVEN":
                reason = "source_first_seen_unproven"
            elif not direct["source_observation_id"]:
                reason = "source_observation_id_missing"
            elif (
                direct["day_max_c"] is None
                or direct["current_temp_c"] is None
                or direct["current_temp_c"] != direct["day_max_c"]
            ):
                reason = "latest_observation_not_high_water"
            elif (
                direct["observed_at_utc"] is None
                or direct["source_first_seen_at_utc"] is None
                or not direct["observed_at_utc"]
                <= direct["source_first_seen_at_utc"]
                <= now_utc
            ):
                reason = "source_first_seen_clock_invalid"
            else:
                timezone_name = str(ICAO_TIMEZONES.get(station) or "")
                if not timezone_name:
                    reason = "station_timezone_missing"
                elif (
                    direct["observed_at_utc"]
                    .astimezone(ZoneInfo(timezone_name))
                    .date()
                    .isoformat()
                    != direct["local_date"]
                ):
                    reason = "observation_local_date_mismatch"

        case_key = f"{station}|{direct['local_date']}"
        prior = ladder_highs.get(case_key)
        prior = prior if isinstance(prior, dict) else {}
        prior_max = _number(prior.get("retained_station_day_high_water_c"))
        if not reason and prior_max is None:
            reason = "canonical_ladder_high_water_missing"
        if not reason and direct["day_max_c"] <= prior_max:
            reason = "canonical_ladder_already_current"
        diagnostic = {
            "station": station,
            "local_date": direct["local_date"],
            "source_observation_id": direct["source_observation_id"],
            "source_first_seen_at_utc": (
                direct["source_first_seen_at_utc"].isoformat()
                if direct["source_first_seen_at_utc"] else None
            ),
            "source_observed_at_utc": (
                direct["observed_at_utc"].isoformat()
                if direct["observed_at_utc"] else None
            ),
            "source_high_water_c": direct["day_max_c"],
            "canonical_ladder_high_water_c": prior_max,
            "reason": reason or "new_proven_high_water",
            "event_source_authority": event_authority,
            "fahrenheit_trigger_boundary_id": (
                FAHRENHEIT_TRIGGER_BOUNDARY_ID
                if event_authority
                and event_authority.get("market_unit") == "F"
                else None
            ),
            "decision_influence": False,
        }
        (candidates if not reason else diagnostics).append(diagnostic)
    return candidates, diagnostics


def find_receipt_trigger_candidate(
    *, receipt: dict[str, Any], ladder_state: dict[str, Any],
    now_utc: datetime, source_contract: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Validate one transported immutable high-water receipt fail-closed."""

    station = str(receipt.get("station") or "").upper()
    local_date = str(receipt.get("local_date") or "")
    old_max = _number(receipt.get("previous_max_c"))
    new_max = _number(receipt.get("new_max_c"))
    observation_id = str(receipt.get("source_observation_id") or "")
    first_seen = _time(receipt.get("source_first_seen_at_utc"))
    persisted = _time(receipt.get("source_persisted_at_utc"))
    observation = receipt.get("source_observation")
    observation = observation if isinstance(observation, dict) else {}
    observed = _metar_observed_at(observation, first_seen_at_utc=first_seen)
    reasons: list[str] = []
    if receipt.get("schema_version") != "source_high_water_receipt_v1":
        reasons.append("source_receipt_schema_mismatch")
    identity = {
        "station": station,
        "local_date": local_date,
        "previous_max_c": old_max,
        "new_max_c": new_max,
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": str(receipt.get("source_first_seen_at_utc") or ""),
        "source_persisted_at_utc": str(receipt.get("source_persisted_at_utc") or ""),
    }
    expected_id = hashlib.sha256(
        json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if str(receipt.get("receipt_id") or "") != expected_id:
        reasons.append("source_receipt_identity_hash_mismatch")
    if str(observation.get("icao") or station).upper() != station:
        reasons.append("source_receipt_station_mismatch")
    if receipt.get("source_first_seen_status") != "PROVEN":
        reasons.append("source_receipt_first_seen_not_proven")
    if (
        old_max is None or new_max is None or new_max <= old_max
        or not station or not local_date or not observation_id
    ):
        reasons.append("source_receipt_transition_invalid")
    if (
        observed is None or first_seen is None or persisted is None
        or not observed <= first_seen <= persisted <= now_utc
    ):
        reasons.append("source_receipt_causal_clock_invalid")
    authority, authority_reason = exact_event_source_authority(
        source_contract, station=station, local_date=local_date,
    )
    if authority is None:
        reasons.append(authority_reason)
    elif authority.get("provider") != NOAA_WRH:
        reasons.append("event_source_provider_not_noaa_wrh")
    elif authority.get("market_unit") == "F" and (
        first_seen is None or first_seen < FAHRENHEIT_TRIGGER_BOUNDARY_UTC
    ):
        reasons.append("fahrenheit_trigger_preboundary_source_event")
    # The immutable receipt is produced from the canonical monotonic source
    # high-water state and seals both previous_max_c and new_max_c in its
    # identity.  Requiring the background ladder to repeat previous_max_c here
    # recreates the very dependency this receipt path is meant to remove.
    # Ladder equivalence remains a shadow/control proof in the bridge; it is
    # not an admission prerequisite for this exact receipt.
    row = {
        "station": station,
        "local_date": local_date,
        "source_observation_id": observation_id,
        "source_first_seen_at_utc": first_seen.isoformat() if first_seen else None,
        "source_observed_at_utc": observed.isoformat() if observed else None,
        "source_high_water_c": new_max,
        "canonical_ladder_high_water_c": old_max,
        "high_water_baseline_authority": "immutable_source_receipt_previous_max",
        "source_receipt_id": receipt.get("receipt_id"),
        "source_persisted_at_utc": persisted.isoformat() if persisted else None,
        "reason": sorted(set(reasons))[0] if reasons else "new_proven_high_water_receipt",
        "event_source_authority": authority,
        "decision_influence": False,
    }
    return ([row], []) if not reasons else ([], [row])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--executor-state", type=Path, default=DEFAULT_EXECUTOR_STATE)
    parser.add_argument("--health-state", type=Path, default=DEFAULT_HEALTH_STATE)
    parser.add_argument("--ladder-state", type=Path, default=DEFAULT_LADDER_STATE)
    parser.add_argument("--source-contract", type=Path, default=DEFAULT_SOURCE_CONTRACT)
    parser.add_argument("--source-receipt", type=Path)
    parser.add_argument("--source-receipt-batch", type=Path)
    parser.add_argument("--source-receipt-dir", type=Path)
    parser.add_argument("--claim-state", type=Path)
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="print a bounded journald projection; canonical evidence is unchanged",
    )
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    if args.source_receipt_batch is not None:
        batch = _read(args.source_receipt_batch)
        receipt_ids = batch.get("receipt_ids") if isinstance(batch, dict) else []
        if not (
            batch.get("schema_version") == PULL_BATCH_SCHEMA_VERSION
            and isinstance(receipt_ids, list)
            and args.source_receipt_dir is not None
        ):
            candidates, diagnostics = [], [{"reason": "source_receipt_batch_invalid"}]
        else:
            candidates, diagnostics = [], []
            ladder_state = _read(args.ladder_state)
            source_contract = _read(args.source_contract)
            for receipt_id in receipt_ids:
                receipt_id = str(receipt_id or "")
                if len(receipt_id) != 64 or any(
                    char not in "0123456789abcdef" for char in receipt_id
                ):
                    diagnostics.append({"reason": "source_receipt_batch_id_invalid"})
                    continue
                found, rejected = find_receipt_trigger_candidate(
                    receipt=_read(args.source_receipt_dir / f"{receipt_id}.json"),
                    ladder_state=ladder_state,
                    now_utc=now,
                    source_contract=source_contract,
                )
                candidates.extend(found)
                diagnostics.extend(rejected)
    elif args.source_receipt is not None:
        candidates, diagnostics = find_receipt_trigger_candidate(
            receipt=_read(args.source_receipt),
            ladder_state=_read(args.ladder_state),
            now_utc=now,
            source_contract=_read(args.source_contract),
        )
    else:
        candidates, diagnostics = find_trigger_candidates(
            executor_state=_read(args.executor_state),
            health_state=_read(args.health_state),
            ladder_state=_read(args.ladder_state),
            now_utc=now,
            source_contract=_read(args.source_contract),
        )
    if args.claim_state is not None and candidates:
        candidates, duplicate_diagnostics, claim_state = claim_new_candidates(
            candidates,
            claim_state=_read(args.claim_state),
            claimed_at_utc=now,
            # An immutable transported receipt is delivered repeatedly as the
            # current manifest until the next high-water.  Retrying that same
            # receipt on every pull turns one source event into an unbounded
            # stream of systemd starts.  The periodic executor-state control
            # path keeps its bounded pending retry; direct receipts are
            # idempotent after their first durable claim.
            retry_claimed_pending=(
                args.source_receipt is None
                and args.source_receipt_batch is None
            ),
        )
        diagnostics.extend(duplicate_diagnostics)
        _write_atomic(args.claim_state, claim_state)
    full_payload = {
        "schema_version": SCHEMA_VERSION,
        "checked_at_utc": now.isoformat(),
        "trigger": bool(candidates),
        "candidates": candidates,
        "diagnostics": diagnostics,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }
    output = (
        summary_payload(
            checked_at_utc=now,
            candidates=candidates,
            diagnostics=diagnostics,
        )
        if args.summary_only
        else full_payload
    )
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0 if candidates else 1


if __name__ == "__main__":
    raise SystemExit(main())
