#!/usr/bin/env python3
"""Capture causal WU settlement-station observations for paper research.

This observer is deliberately separate from WU current and daily-summary
collectors.  It uses the cumulative historical endpoint behind the market's
declared WU page, validates every scoped observation against the exact
settlement identity, and retains a monotonic station-day high-water without
backdating when the collector first learned it.

It never sends orders or Telegram messages and has no live/risk interface.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import tempfile
import urllib.parse
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.wu_registry import WU_META, settlement_observation_url  # noqa: E402


SCHEMA_VERSION = "wu_intraday_station_observations_state_v1"
ROW_SCHEMA_VERSION = "wu_intraday_settlement_station_observation_v1"
NORMALIZED_OBSERVATION_SCHEMA_VERSION = "wu_intraday_normalized_observation_v1"
# Twelve requests is the already-proved bounded fast-WU envelope on server68.
# The intraday settlement collector used to keep the older eight-request cap,
# which meant a decision-relevant ninth station could not receive a causal
# receipt before the paired ladder capture.  Priority selection still happens
# before fair rotation; this raises evidence throughput only and grants no
# weather or money authority.
MAX_REQUESTS_PER_CYCLE = 12
MAX_PRIORITY_SOURCE_AGE_SECONDS = 15 * 60
SOURCE_ONLY_PRIORITY_REASONS = {
    "settlement_source_candidate_bucket_not_confirmed",
    "open_day_daily_summary_not_station_observation_proof",
}
POST_PEAK_PREWARM_REASONS = {
    "post_peak_cooling_not_confirmed",
    "source_integrity_not_proven",
}
MIN_PREWARM_EXPECTED_PNL_USD = 0.05


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds") if value else None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def canonical_hash(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
            stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def load_api_key() -> str:
    value = os.getenv("WU_HISTORY_API_KEY") or os.getenv("WU_API_KEY")
    if value:
        return value.strip()
    credential_directory = os.getenv("CREDENTIALS_DIRECTORY")
    if credential_directory:
        credential = Path(credential_directory) / "wu_history_api_key"
        try:
            return credential.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def load_active_targets(path: Path) -> list[dict[str, Any]]:
    payload = read_json(path)
    raw = payload.get("targets") if isinstance(payload.get("targets"), list) else []
    deduped: dict[tuple[str, str], dict[str, Any]] = {}
    for value in raw:
        if not isinstance(value, dict):
            continue
        station = str(value.get("station") or "").upper()
        local_date = str(value.get("date") or value.get("local_date") or "")
        if station not in WU_META or station == "HKO" or not local_date:
            continue
        registry_unit = "F" if WU_META[station].get("units") == "e" else "C"
        deduped[(station, local_date)] = {
            **value,
            "station": station,
            "local_date": local_date,
            "target_market_unit": str(
                value.get("market_unit") or value.get("native_unit") or ""
            ).upper(),
            "native_unit": registry_unit,
        }
    return [deduped[key] for key in sorted(deduped)]


def current_station_day_targets(
    targets: list[dict[str, Any]], reference: datetime,
) -> list[dict[str, Any]]:
    result = []
    for target in targets:
        station = str(target.get("station") or "").upper()
        meta = WU_META.get(station) or {}
        timezone_name = str(meta.get("timezone") or "")
        if not timezone_name:
            continue
        current_date = reference.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        if str(target.get("local_date") or "") == current_date:
            result.append(target)
    return result


def select_rotation(
    targets: list[dict[str, Any]], *, cursor: int, limit: int,
) -> tuple[list[dict[str, Any]], int]:
    if limit <= 0 or not targets:
        return [], 0
    count = min(limit, len(targets))
    start = cursor % len(targets)
    selected = [targets[(start + offset) % len(targets)] for offset in range(count)]
    return selected, (start + count) % len(targets)


def _load_priority_target_tiers_one(
    path: Path | None, *, reference: datetime,
) -> tuple[dict[tuple[str, str], int], str]:
    """Read the previous paper decision board without granting authority.

    Timing can only prioritize which exact station is refreshed.  It cannot
    authorize money or alter a weather fact.  A stale/malformed/non-paper
    board therefore falls back to bounded fair rotation.
    """

    if path is None:
        return {}, "not_configured"
    payload = read_json(path)
    safety = payload.get("safety") if isinstance(payload.get("safety"), dict) else {}
    generated = parse_time(
        payload.get("generated_at_utc") or payload.get("decision_at_utc")
    )
    age_seconds = (
        (reference - generated).total_seconds() if generated is not None else None
    )
    if not (
        safety.get("paper_only") is True
        and safety.get("shadow_only") is True
        and safety.get("orders_sent") is False
        and safety.get("telegram_sent") is False
        and safety.get("live_changed") is False
        and safety.get("risk_changed") is False
    ):
        return {}, "safety_contract_invalid"
    if age_seconds is None or not (
        -60 <= age_seconds <= MAX_PRIORITY_SOURCE_AGE_SECONDS
    ):
        return {}, "stale_or_future"
    # The architecture observer publishes observations rather than Airport
    # events.  An executable operational reached-bucket diagnostic may only
    # prioritize a future exact receipt; it never grants weather authority.
    if payload.get("schema_version") == "weather_architecture_repair_shadow_report_v4":
        tiers: dict[tuple[str, str], int] = {}
        for value in payload.get("observations") or []:
            if not isinstance(value, dict):
                continue
            station = str(value.get("station") or "").upper()
            local_date = str(value.get("local_date") or "")
            if (
                value.get("family") == "OPERATIONAL_REACHED_BUCKET_DIAGNOSTIC"
                and value.get("diagnostic_status") == "OBSERVED_EXECUTABLE"
                and value.get("priority_hint_for_next_settlement_receipt") is True
                and value.get("operational_indicator_only") is True
                and value.get("probability_authority") is False
                and value.get("monetary_permission") is False
                and station in WU_META and station != "HKO" and local_date
            ):
                tiers[(station, local_date)] = 0
        return tiers, "PROVEN"
    # The single owner may discover a causal, paper-only exact-next candidate
    # between two settlement receipts.  While that candidate is inside its
    # bounded authority wait window, refresh its exact settlement station on
    # the next collector pass.  This is scheduling only: the board cannot
    # authorize the weather fact, create a position, or relax freshness.
    if payload.get("schema_version") == "single_owner_proposal_board_v2":
        tiers: dict[tuple[str, str], int] = {}
        for card in payload.get("cards") or []:
            if not isinstance(card, dict):
                continue
            station = str(card.get("station") or "").upper()
            local_date = str(card.get("local_date") or "")
            selection = (
                card.get("selection")
                if isinstance(card.get("selection"), dict) else {}
            )
            policies = (
                card.get("execution_policies")
                if isinstance(card.get("execution_policies"), dict) else {}
            )
            policy = (
                policies.get("EXACT_BOUNDARY_ADAPTIVE")
                if isinstance(policies.get("EXACT_BOUNDARY_ADAPTIVE"), dict)
                else {}
            )
            if (
                policy.get("status") == "WAITING_SETTLEMENT_AUTHORITY"
                and card.get("strategy_id") == "causal_transaction_orchestrator_v1"
                and card.get("side") == "YES"
                and selection.get("proposal_class") == "EXACT_NEXT_CAUSAL"
                and selection.get("weather_selected_before_sizing") is True
                and station in WU_META and station != "HKO" and local_date
            ):
                tiers[(station, local_date)] = -2
        return tiers, "PROVEN"
    events = payload.get("events") if isinstance(payload.get("events"), list) else []
    tiers: dict[tuple[str, str], int] = {}
    portfolio = (
        payload.get("combined_portfolio")
        if isinstance(payload.get("combined_portfolio"), dict) else {}
    )
    active_positions = (
        portfolio.get("active_positions")
        if isinstance(portfolio.get("active_positions"), dict) else {}
    )
    for raw_key, value in active_positions.items():
        if not isinstance(value, dict) or value.get("strategy") != (
            "CONFIRMED_FACT_LAG_YES"
        ):
            continue
        key_station, separator, key_date = str(raw_key).partition("|")
        station = str(
            value.get("settlement_station")
            or value.get("station")
            or value.get("icao")
            or key_station
            or ""
        ).upper()
        local_date = str(
            value.get("market_date")
            or value.get("local_date")
            or (key_date if separator else "")
            or ""
        )
        if station in WU_META and station != "HKO" and local_date:
            tiers[(station, local_date)] = -1
    for value in events:
        if not isinstance(value, dict):
            continue
        station = str(value.get("icao") or "").upper()
        local_date = str(value.get("local_date") or "")
        if station not in WU_META or station == "HKO" or not local_date:
            continue
        timing = (
            value.get("timing_evidence")
            if isinstance(value.get("timing_evidence"), dict) else {}
        )
        phase = str(timing.get("phase") or "")
        verdict = str(timing.get("fifth_layer_verdict") or "")
        observation = (
            (value.get("strategy_observations") or {}).get(
                "CONFIRMED_FACT_LAG_YES"
            )
            if isinstance(value.get("strategy_observations"), dict) else {}
        )
        observation = observation if isinstance(observation, dict) else {}
        candidate = (
            observation.get("candidate")
            if isinstance(observation.get("candidate"), dict) else {}
        )
        contract = (
            candidate.get("monetary_shadow_contract")
            if isinstance(candidate.get("monetary_shadow_contract"), dict) else {}
        )
        contract_status = str(contract.get("status") or "")
        contract_reasons = {
            str(reason) for reason in (contract.get("reasons") or [])
            if str(reason)
        }
        source_gap_only = bool(
            "settlement_source_candidate_bucket_not_confirmed"
            in contract_reasons
            and contract_reasons <= SOURCE_ONLY_PRIORITY_REASONS
        )
        non_wu_gates_ready = bool(
            contract_status == "ELIGIBLE" or source_gap_only
        )
        tier = None
        if (
            non_wu_gates_ready
            and phase == "AFTER_EXPECTED_WINDOW"
            and verdict == "COOLING_STARTED"
        ):
            tier = 0
        elif (
            non_wu_gates_ready
            and phase == "EXPECTED_PEAK_WINDOW"
            and verdict == "COOLING_STARTED"
        ):
            tier = 1
        # Other AFTER/EXPECTED rows stay in background rotation until their
        # independent thermal verdict reaches COOLING_STARTED and every
        # non-WU money gate is already clear.  Treating every after-window city
        # as urgent would exceed the proved request budget and make the
        # five-minute receipt contract false.
        if tier is not None:
            key = (station, local_date)
            tiers[key] = min(tier, tiers.get(key, tier))

        # A positive, executable POST_PEAK_UPPER_NO can become actionable as
        # soon as cooling is confirmed.  Refresh its exact settlement station
        # while it is still in the expected peak window so the next decision
        # does not inherit an arbitrary rotation delay.  This is evidence
        # scheduling only: negative/unexecutable candidates, already-reached
        # NO buckets, and candidates with any other blocker stay in rotation.
        post_peak_observation = (
            (value.get("strategy_observations") or {}).get(
                "POST_PEAK_UPPER_NO"
            )
            if isinstance(value.get("strategy_observations"), dict) else {}
        )
        post_peak_observation = (
            post_peak_observation
            if isinstance(post_peak_observation, dict) else {}
        )
        post_peak_candidate = (
            post_peak_observation.get("candidate")
            if isinstance(post_peak_observation.get("candidate"), dict) else {}
        )
        post_peak_contract = (
            post_peak_candidate.get("monetary_shadow_contract")
            if isinstance(
                post_peak_candidate.get("monetary_shadow_contract"), dict
            ) else {}
        )
        post_peak_reasons = {
            str(reason) for reason in (post_peak_contract.get("reasons") or [])
            if str(reason)
        }
        post_peak_economics = (
            post_peak_candidate.get("economics")
            if isinstance(post_peak_candidate.get("economics"), dict) else {}
        )
        expected_pnl = number(
            post_peak_economics.get("expected_settlement_pnl_usd")
        )
        prewarm_ready = bool(
            phase == "EXPECTED_PEAK_WINDOW"
            and post_peak_contract.get("status") == "OBSERVATION_ONLY"
            and post_peak_reasons
            and post_peak_reasons <= POST_PEAK_PREWARM_REASONS
            and post_peak_economics.get("entry_status") == "executable"
            and expected_pnl is not None
            and expected_pnl >= MIN_PREWARM_EXPECTED_PNL_USD
        )
        if prewarm_ready:
            key = (station, local_date)
            tiers[key] = min(2, tiers.get(key, 2))
    return tiers, "PROVEN"


def load_priority_target_tiers(
    paths: Path | Iterable[Path] | None, *, reference: datetime,
) -> tuple[dict[tuple[str, str], int], str]:
    """Merge independent paper-only priority hints without granting authority."""

    if paths is None or isinstance(paths, Path):
        return _load_priority_target_tiers_one(paths, reference=reference)
    merged: dict[tuple[str, str], int] = {}
    statuses: list[str] = []
    for path in paths:
        tiers, status = _load_priority_target_tiers_one(
            Path(path), reference=reference,
        )
        statuses.append(status)
        for key, tier in tiers.items():
            merged[key] = min(tier, merged.get(key, tier))
    if any(status == "PROVEN" for status in statuses):
        return merged, "PROVEN"
    return merged, statuses[0] if statuses else "not_configured"


def select_priority_then_rotation(
    targets: list[dict[str, Any]], *, priority_tiers: dict[tuple[str, str], int],
    cursor: int, limit: int,
) -> tuple[list[dict[str, Any]], int, int, int]:
    if limit <= 0 or not targets:
        return [], 0, 0, 0
    by_key = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or "")): row
        for row in targets
    }
    priority = sorted(
        (row for key, row in by_key.items() if key in priority_tiers),
        key=lambda row: (
            priority_tiers[(str(row["station"]), str(row["local_date"]))],
            str(row["station"]), str(row["local_date"]),
        ),
    )
    if len(priority) > limit:
        # Preserve strict tier precedence, but rotate inside the first tier
        # that does not fit.  The previous ``priority[:limit]`` permanently
        # starved alphabetically later station-days whenever the actionable
        # set exceeded the eight-request source budget.  Rotation changes only
        # evidence scheduling: it does not authorize a weather fact, relax a
        # gate, or raise the bounded API request ceiling.
        selected_priority: list[dict[str, Any]] = []
        next_cursor = cursor
        for tier in sorted(set(priority_tiers.values())):
            tier_rows = [
                row for row in priority
                if priority_tiers[(
                    str(row["station"]), str(row["local_date"]),
                )] == tier
            ]
            remaining_capacity = limit - len(selected_priority)
            if remaining_capacity <= 0:
                break
            if len(tier_rows) <= remaining_capacity:
                selected_priority.extend(tier_rows)
                continue
            rotated, next_cursor = select_rotation(
                tier_rows, cursor=cursor, limit=remaining_capacity,
            )
            selected_priority.extend(rotated)
            break
        return (
            selected_priority,
            next_cursor,
            len(priority),
            len(priority) - len(selected_priority),
        )
    selected_priority = priority[:limit]
    selected_keys = {
        (str(row["station"]), str(row["local_date"]))
        for row in selected_priority
    }
    remaining = [
        row for key, row in sorted(by_key.items()) if key not in selected_keys
    ]
    fill, next_cursor = select_rotation(
        remaining, cursor=cursor, limit=max(0, limit - len(selected_priority)),
    )
    return (
        [*selected_priority, *fill], next_cursor,
        len(priority), max(0, len(priority) - len(selected_priority)),
    )


def expected_identity(station: str) -> tuple[str, str | None]:
    meta = WU_META[station]
    expected_id = str(meta.get("settlement_expected_observation_id") or station)
    expected_name = str(meta.get("settlement_expected_observation_name") or "").strip()
    return expected_id, expected_name or None


def fetch_payload(
    station: str,
    local_date: str,
    native_unit: str,
    api_key: str,
    *,
    timeout: float,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, Any] | None, str | None, str]:
    meta = WU_META[station]
    units = "e" if native_unit == "F" else "m"
    params = {
        "apiKey": api_key,
        "units": units,
        "startDate": local_date.replace("-", ""),
        "endDate": local_date.replace("-", ""),
    }
    base = settlement_observation_url(meta, "historical")
    url = f"{base}?{urllib.parse.urlencode(params)}"
    public_url = f"{base}?{urllib.parse.urlencode({**params, 'apiKey': '<redacted>'})}"
    try:
        with opener(url, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        # Exception strings from urllib may contain the full request URL and
        # therefore the API key.  Persist only a bounded, secret-free class and
        # optional HTTP status.
        error = type(exc).__name__
        if isinstance(exc, urllib.error.HTTPError):
            error = f"{error}:http_{exc.code}"
        return None, error, public_url
    return payload if isinstance(payload, dict) else None, None, public_url


def normalize_payload(
    station: str,
    local_date: str,
    native_unit: str,
    payload: dict[str, Any],
    *,
    fetched_at: datetime,
    public_url: str,
    max_observation_age_seconds: float,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    meta = WU_META[station]
    timezone_name = str(meta.get("timezone") or "")
    expected_id, expected_name = expected_identity(station)
    payload_hash = canonical_hash(payload)
    observations = payload.get("observations")
    reasons: list[str] = []
    if not isinstance(observations, list):
        observations = []
        reasons.append("observations_missing")
    scoped: list[dict[str, Any]] = []
    row_quarantine: list[dict[str, Any]] = []
    identity_rows: list[tuple[str, str, str]] = []
    for row_index, raw in enumerate(observations):
        if not isinstance(raw, dict):
            continue
        epoch = number(raw.get("valid_time_gmt"))
        if epoch is None:
            reasons.append("observation_time_missing")
            continue
        try:
            observed_at = datetime.fromtimestamp(epoch, timezone.utc)
        except (OSError, OverflowError, ValueError):
            reasons.append("observation_time_invalid")
            continue
        observed_local = observed_at.astimezone(ZoneInfo(timezone_name))
        if observed_local.date().isoformat() != local_date:
            continue
        observation_id = str(raw.get("obs_id") or "").strip()
        key = str(raw.get("key") or "").strip()
        observation_name = str(raw.get("obs_name") or "").strip()
        identity_rows.append((observation_id, key, observation_name))
        temperature = number(raw.get("temp"))
        if temperature is None:
            row_quarantine.append({
                "row_index": row_index,
                "reasons": ["observation_temperature_missing"],
                "observation_id": observation_id or None,
                "observation_key": key or None,
                "observation_name": observation_name or None,
                "observed_at_utc": iso(observed_at),
                "source_payload_sha256": payload_hash,
                "decision_influence": False,
            })
            continue
        if observed_at > fetched_at:
            reasons.append("observation_after_fetch")
        scoped.append({
            "schema_version": NORMALIZED_OBSERVATION_SCHEMA_VERSION,
            "station": station,
            "local_date": local_date,
            "timezone": timezone_name,
            "native_unit": native_unit,
            "observation_id": observation_id or None,
            "observation_key": key or None,
            "observation_name": observation_name or None,
            "observed_at_utc": iso(observed_at),
            "observed_at_local": observed_local.isoformat(timespec="seconds"),
            "temp_native": temperature,
            "source_payload_sha256": payload_hash,
            "query_role": "settlement",
            "provisional_not_final": True,
            "decision_influence": False,
        })
    if not scoped:
        reasons.extend(
            reason
            for quarantined in row_quarantine
            for reason in quarantined["reasons"]
        )
        reasons.append("station_day_observations_empty")
    ids = {row[0] for row in identity_rows if row[0]}
    keys = {row[1] for row in identity_rows if row[1]}
    names = {row[2] for row in identity_rows if row[2]}
    if not identity_rows or any(not obs_id or not key for obs_id, key, _ in identity_rows):
        reasons.append("observation_identity_missing")
    if ids != {expected_id} or keys != {expected_id}:
        reasons.append("observation_identity_set_not_exact")
    if not identity_rows or any(not name for _, _, name in identity_rows):
        reasons.append("observation_name_missing")
    if len(names) != 1:
        reasons.append("observation_name_set_not_exact")
    if expected_name and (
        names != {expected_name}
        or any(name != expected_name for _, _, name in identity_rows)
    ):
        reasons.append("observation_name_set_not_exact")
    scoped.sort(key=lambda row: (str(row["observed_at_utc"]), str(row["observation_id"])))
    temperatures = [float(row["temp_native"]) for row in scoped]
    maximum = max(temperatures) if temperatures else None
    maximum_rows = [row for row in scoped if row["temp_native"] == maximum]
    latest_at = parse_time(scoped[-1]["observed_at_utc"]) if scoped else None
    maximum_at = parse_time(maximum_rows[0]["observed_at_utc"]) if maximum_rows else None
    age_seconds = (
        (fetched_at - latest_at).total_seconds()
        if latest_at is not None else None
    )
    freshness = (
        "fresh" if age_seconds is not None
        and -300 <= age_seconds <= max_observation_age_seconds
        else "future" if age_seconds is not None and age_seconds < -300
        else "stale"
    )
    if freshness == "future":
        reasons.append("latest_observation_after_fetch")
    status = "PROVEN" if not reasons else "NO_EVIDENCE"
    row_rejection_reasons = sorted({
        reason
        for quarantined in row_quarantine
        for reason in quarantined["reasons"]
    })
    payload_quality_status = (
        "PROVEN_WITH_ROW_QUARANTINE"
        if status == "PROVEN" and row_quarantine else status
    )
    row = {
        "schema_version": ROW_SCHEMA_VERSION,
        "status": status,
        "reason": (
            (
                "exact_settlement_station_observations_collected_with_row_quarantine"
                if row_quarantine else "exact_settlement_station_observations_collected"
            )
            if status == "PROVEN" else "settlement_station_observations_not_usable"
        ),
        "rejection_reasons": sorted(set(reasons)),
        "payload_quality_status": payload_quality_status,
        "row_rejection_reasons": row_rejection_reasons,
        "quarantined_row_count": len(row_quarantine),
        "quarantined_rows": row_quarantine,
        "valid_row_count": len(scoped),
        "station": station,
        "local_date": local_date,
        "timezone": timezone_name,
        "native_unit": native_unit,
        "query_role": "settlement",
        "expected_observation_id": expected_id,
        "expected_observation_name": expected_name,
        "observation_ids": sorted(ids),
        "observation_names": sorted(names),
        "settlement_source_identity_status": (
            "PROVEN" if not any("identity" in reason or "name" in reason for reason in reasons)
            else "NO_EVIDENCE"
        ),
        "settlement_query_matches_registry": not any(
            "identity" in reason or "name" in reason for reason in reasons
        ),
        "observation_count": len(scoped),
        "station_day_max_native": maximum,
        "station_day_max_observed_at_utc": iso(maximum_at),
        "latest_observation_at_utc": iso(latest_at),
        "latest_observation_age_seconds_at_fetch": (
            round(age_seconds, 3) if age_seconds is not None else None
        ),
        "observation_freshness_status": freshness,
        "fetched_at_utc": iso(fetched_at),
        "source_payload_sha256": payload_hash,
        "source_url": public_url,
        "normalized_observations": scoped,
        "all_observations_retained": True,
        "provisional_not_final": True,
        "decision_influence": False,
        "new_money_authorized": False,
        "paper_only": True,
    }
    return row, scoped


def valid_previous_high_water(
    previous: dict[str, Any], *, station: str, local_date: str, native_unit: str,
    fetched_at: datetime,
) -> bool:
    evidence = (
        previous.get("station_day_high_water_evidence")
        if isinstance(previous.get("station_day_high_water_evidence"), dict)
        else previous
    )
    first_seen = parse_time(evidence.get("station_day_max_first_seen_at_utc"))
    maximum_at = parse_time(evidence.get("station_day_max_observed_at_utc"))
    maximum = number(evidence.get("station_day_max_native"))
    maximum_hash = str(
        evidence.get("station_day_max_source_payload_sha256") or ""
    )
    expected_id, expected_name = expected_identity(station)
    timezone_name = str((WU_META.get(station) or {}).get("timezone") or "")
    maximum_matches_local_date = False
    if maximum_at is not None and timezone_name:
        try:
            maximum_matches_local_date = (
                maximum_at.astimezone(ZoneInfo(timezone_name)).date().isoformat()
                == local_date
            )
        except (KeyError, ValueError):
            maximum_matches_local_date = False
    observed_ids = {
        str(value or "").strip()
        for value in (evidence.get("observation_ids") or [])
        if str(value or "").strip()
    }
    observed_names = {
        str(value or "").strip()
        for value in (evidence.get("observation_names") or [])
        if str(value or "").strip()
    }
    return bool(
        str(evidence.get("station") or "").upper() == station
        and str(evidence.get("local_date") or "") == local_date
        and str(evidence.get("native_unit") or "").upper() == native_unit
        and maximum is not None
        and maximum_at is not None
        and maximum_matches_local_date
        and first_seen is not None
        and maximum_at <= first_seen <= fetched_at
        and len(maximum_hash) == 64
        and all(character in "0123456789abcdef" for character in maximum_hash.lower())
        and evidence.get("query_role") == "settlement"
        and evidence.get("settlement_source_identity_status") == "PROVEN"
        and evidence.get("settlement_query_matches_registry") is True
        and str(evidence.get("expected_observation_id") or "").strip()
        == expected_id
        and observed_ids == {expected_id}
        and len(observed_names) == 1
        and (not expected_name or observed_names == {expected_name})
        and evidence.get("provisional_not_final") is True
        and evidence.get("decision_influence") is False
    )


def high_water_evidence(row: dict[str, Any]) -> dict[str, Any]:
    """Freeze only the exact causal facts needed across fetch failures."""

    return {
        "schema_version": "wu_intraday_station_day_high_water_evidence_v1",
        "station": row.get("station"),
        "local_date": row.get("local_date"),
        "native_unit": row.get("native_unit"),
        "query_role": "settlement",
        "expected_observation_id": row.get("expected_observation_id"),
        "expected_observation_name": row.get("expected_observation_name"),
        "observation_ids": list(row.get("observation_ids") or []),
        "observation_names": list(row.get("observation_names") or []),
        "settlement_source_identity_status": "PROVEN",
        "settlement_query_matches_registry": True,
        "station_day_max_native": row.get("station_day_max_native"),
        "station_day_max_observed_at_utc": row.get(
            "station_day_max_observed_at_utc"
        ),
        "station_day_max_first_seen_at_utc": row.get(
            "station_day_max_first_seen_at_utc"
        ),
        "station_day_max_source_payload_sha256": row.get(
            "station_day_max_source_payload_sha256"
        ),
        "provisional_not_final": True,
        "decision_influence": False,
        "new_money_authorized": False,
    }


def merge_high_water(
    previous: dict[str, Any], current: dict[str, Any], *, fetched_at: datetime,
) -> dict[str, Any]:
    merged = dict(current)
    station = str(current.get("station") or "").upper()
    local_date = str(current.get("local_date") or "")
    native_unit = str(current.get("native_unit") or "").upper()
    previous_valid = valid_previous_high_water(
        previous, station=station, local_date=local_date,
        native_unit=native_unit, fetched_at=fetched_at,
    )
    previous_evidence = (
        previous.get("station_day_high_water_evidence")
        if isinstance(previous.get("station_day_high_water_evidence"), dict)
        else previous
    )
    previous_max = (
        number(previous_evidence.get("station_day_max_native"))
        if previous_valid else None
    )
    current_max = number(current.get("station_day_max_native"))
    current_proven = current.get("status") == "PROVEN"
    if current_proven and (previous_max is None or (current_max is not None and current_max > previous_max)):
        merged["station_day_max_first_seen_at_utc"] = iso(fetched_at)
        merged["station_day_max_source_payload_sha256"] = current.get(
            "source_payload_sha256"
        )
        merged["station_day_max_advanced"] = True
        merged["station_day_high_water_evidence"] = high_water_evidence(merged)
    elif previous_valid and previous_max is not None:
        merged["station_day_max_native"] = previous_max
        merged["station_day_max_observed_at_utc"] = previous_evidence.get(
            "station_day_max_observed_at_utc"
        )
        merged["station_day_max_first_seen_at_utc"] = previous_evidence.get(
            "station_day_max_first_seen_at_utc"
        )
        merged["station_day_max_source_payload_sha256"] = previous_evidence.get(
            "station_day_max_source_payload_sha256"
        )
        merged["station_day_high_water_evidence"] = dict(previous_evidence)
        merged["station_day_max_advanced"] = False
        if current_proven and current_max is not None and current_max < previous_max:
            merged["status"] = "NO_EVIDENCE"
            merged["reason"] = "source_max_regression_retained"
            merged["rejection_reasons"] = sorted(set([
                *(merged.get("rejection_reasons") or []),
                "source_station_day_max_regressed",
            ]))
            merged["raw_station_day_max_native"] = current_max
    else:
        if current_max is not None and not current_proven:
            merged["raw_station_day_max_native"] = current_max
            merged["station_day_max_native"] = None
            merged["station_day_max_observed_at_utc"] = None
        merged["station_day_max_first_seen_at_utc"] = None
        merged["station_day_max_source_payload_sha256"] = None
        merged["station_day_max_advanced"] = False
        merged.pop("station_day_high_water_evidence", None)
    if current_proven:
        merged["last_successful_fetched_at_utc"] = current.get("fetched_at_utc")
        merged["last_successful_source_payload_sha256"] = current.get(
            "source_payload_sha256"
        )
    else:
        merged["last_successful_fetched_at_utc"] = previous.get(
            "last_successful_fetched_at_utc"
        )
        merged["last_successful_source_payload_sha256"] = previous.get(
            "last_successful_source_payload_sha256"
        )
    merged["new_money_authorized"] = False
    had_previous_high_water = bool(
        previous.get("station_day_high_water_evidence")
        or number(previous.get("station_day_max_native")) is not None
    )
    merged["prior_high_water_quarantined"] = bool(
        had_previous_high_water and not previous_valid
    )
    return merged


def observation_key(row: dict[str, Any]) -> str:
    return canonical_hash({
        field: row.get(field)
        for field in (
            "station", "local_date", "observation_id", "observation_key",
            "observation_name", "observed_at_utc", "temp_native",
            "capture_validation_status", "capture_rejection_reasons",
        )
    })


def failure_row(
    previous: dict[str, Any], target: dict[str, Any], *, fetched_at: datetime,
    reason: str, source_error: str | None,
) -> dict[str, Any]:
    station = str(target.get("station") or "").upper()
    local_date = str(target.get("local_date") or "")
    native_unit = str(target.get("native_unit") or "").upper()
    previous_valid = bool(previous) and valid_previous_high_water(
        previous, station=station, local_date=local_date,
        native_unit=native_unit, fetched_at=fetched_at,
    )
    previous_evidence = (
        previous.get("station_day_high_water_evidence")
        if isinstance(previous.get("station_day_high_water_evidence"), dict)
        else previous
    )
    expected_id, expected_name = expected_identity(station)
    row = {
        "schema_version": ROW_SCHEMA_VERSION,
        "status": "NO_EVIDENCE",
        "reason": reason,
        "rejection_reasons": [reason],
        "station": station,
        "local_date": local_date,
        "native_unit": native_unit,
        "timezone": str((WU_META.get(station) or {}).get("timezone") or ""),
        "query_role": "settlement",
        "expected_observation_id": expected_id,
        "expected_observation_name": expected_name,
        "observation_ids": [],
        "observation_names": [],
        "observation_count": 0,
        "settlement_source_identity_status": "NO_EVIDENCE",
        "settlement_query_matches_registry": False,
        "fetched_at_utc": None,
        "last_fetch_attempt_at_utc": iso(fetched_at),
        "latest_fetch_error": source_error,
        "source_payload_sha256": None,
        "latest_observation_at_utc": None,
        "latest_observation_age_seconds_at_fetch": None,
        "observation_freshness_status": "NO_EVIDENCE",
        "normalized_observations": [],
        "new_observations_this_fetch": 0,
        "seen_observation_keys": list(previous.get("seen_observation_keys") or []),
        "last_successful_fetched_at_utc": previous.get(
            "last_successful_fetched_at_utc"
        ),
        "last_successful_source_payload_sha256": previous.get(
            "last_successful_source_payload_sha256"
        ),
        "all_observations_retained": True,
        "provisional_not_final": True,
        "decision_influence": False,
        "paper_only": True,
        "new_money_authorized": False,
        "prior_high_water_quarantined": bool(previous and not previous_valid),
    }
    if previous_valid:
        row.update({
            "station_day_max_native": previous_evidence.get(
                "station_day_max_native"
            ),
            "station_day_max_observed_at_utc": previous_evidence.get(
                "station_day_max_observed_at_utc"
            ),
            "station_day_max_first_seen_at_utc": previous_evidence.get(
                "station_day_max_first_seen_at_utc"
            ),
            "station_day_max_source_payload_sha256": previous_evidence.get(
                "station_day_max_source_payload_sha256"
            ),
            "station_day_high_water_evidence": dict(previous_evidence),
            "prior_high_water_quarantined": False,
        })
    else:
        row.update({
            "station_day_max_native": None,
            "station_day_max_observed_at_utc": None,
            "station_day_max_first_seen_at_utc": None,
            "station_day_max_source_payload_sha256": None,
        })
    return row


def run_cycle(
    *,
    active_targets: Path,
    state_path: Path,
    output_path: Path,
    journal_path: Path,
    limit: int,
    timeout: float,
    max_observation_age_seconds: float,
    priority_events: Path | Iterable[Path] | None = None,
    reference: datetime | None = None,
    receipt_clock: Callable[[], datetime] | None = None,
    opener: Callable[..., Any] = urllib.request.urlopen,
    api_key: str | None = None,
) -> dict[str, Any]:
    now = (reference or utc_now()).astimezone(timezone.utc).replace(microsecond=0)
    receive_time = receipt_clock or (
        (lambda: now) if reference is not None else utc_now
    )
    state = read_json(state_path)
    station_days = dict(state.get("station_days") or {})
    targets = current_station_day_targets(load_active_targets(active_targets), now)
    effective_limit = min(max(0, int(limit)), MAX_REQUESTS_PER_CYCLE)
    priority_tiers, priority_source_status = load_priority_target_tiers(
        priority_events, reference=now,
    )
    selected, cursor, priority_target_count, priority_overflow_count = (
        select_priority_then_rotation(
            targets, priority_tiers=priority_tiers,
            cursor=int(state.get("rotation_cursor") or 0),
            limit=effective_limit,
        )
    )
    secret = api_key if api_key is not None else load_api_key()
    journal_rows: list[dict[str, Any]] = []
    requests = 0
    fetched = 0
    failures = 0
    for target in selected:
        station = str(target["station"])
        local_date = str(target["local_date"])
        native_unit = str(target.get("native_unit") or "").upper()
        target_market_unit = str(target.get("target_market_unit") or "").upper()
        key = f"{station}|{local_date}"
        previous = station_days.get(key) if isinstance(station_days.get(key), dict) else {}
        fetched_at = now
        if native_unit not in {"C", "F"}:
            station_days[key] = failure_row(
                previous, target, fetched_at=fetched_at,
                reason="market_unit_missing_or_invalid", source_error=None,
            )
            failures += 1
            continue
        if target_market_unit not in {"C", "F"}:
            station_days[key] = failure_row(
                previous, target, fetched_at=fetched_at,
                reason="target_market_unit_missing_or_invalid", source_error=None,
            )
            failures += 1
            continue
        if target_market_unit != native_unit:
            station_days[key] = failure_row(
                previous, target, fetched_at=fetched_at,
                reason="target_market_unit_mismatch_registry", source_error=None,
            )
            failures += 1
            continue
        if not secret:
            station_days[key] = failure_row(
                previous, target, fetched_at=fetched_at,
                reason="wu_history_api_key_missing", source_error=None,
            )
            failures += 1
            continue
        requests += 1
        payload, error, public_url = fetch_payload(
            station, local_date, native_unit, secret,
            timeout=timeout, opener=opener,
        )
        fetched_at = receive_time().astimezone(timezone.utc).replace(microsecond=0)
        if payload is None:
            station_days[key] = failure_row(
                previous, target, fetched_at=fetched_at,
                reason="wu_intraday_fetch_failed", source_error=error,
            )
            failures += 1
            continue
        current, observations = normalize_payload(
            station, local_date, native_unit, payload,
            fetched_at=fetched_at, public_url=public_url,
            max_observation_age_seconds=max_observation_age_seconds,
        )
        merged = merge_high_water(previous, current, fetched_at=fetched_at)
        seen = set(previous.get("seen_observation_keys") or [])
        new_observations = []
        validation_reasons = sorted(set(current.get("rejection_reasons") or []))
        row_quarantine_reasons = sorted(set(
            current.get("row_rejection_reasons") or []
        ))
        for observation in observations:
            retained_observation = {
                **observation,
                "capture_validation_status": current.get("status"),
                "capture_rejection_reasons": validation_reasons,
                "capture_payload_quality_status": current.get(
                    "payload_quality_status"
                ),
                "capture_row_quarantine_reasons": row_quarantine_reasons,
                "settlement_source_identity_status": current.get(
                    "settlement_source_identity_status"
                ),
                "decision_influence": False,
            }
            identity = observation_key(retained_observation)
            if identity in seen:
                continue
            seen.add(identity)
            new_observations.append({
                **retained_observation,
                "journaled_at_utc": iso(fetched_at),
                "observation_identity_key": identity,
            })
        merged["seen_observation_keys"] = sorted(seen)
        merged["normalized_observations"] = observations
        merged["new_observations_this_fetch"] = len(new_observations)
        station_days[key] = merged
        journal_rows.extend(new_observations)
        fetched += 1
        failures += merged.get("status") != "PROVEN"

    append_jsonl(journal_path, journal_rows)
    collector_sha = file_hash(Path(__file__).resolve())
    payload = {
        "schema_version": SCHEMA_VERSION,
        "updated_at_utc": iso(now),
        "collector_sha256": collector_sha,
        "active_target_count": len(targets),
        "selected_target_count": len(selected),
        "priority_source_status": priority_source_status,
        "priority_target_count": priority_target_count,
        "priority_selected_count": min(priority_target_count, effective_limit),
        "priority_overflow_count": priority_overflow_count,
        "decision_relevant_coverage_status": (
            "PROVEN" if priority_source_status == "PROVEN"
            and priority_overflow_count == 0 else "NO_EVIDENCE"
        ),
        "rotation_cursor": cursor,
        "request_limit": effective_limit,
        "hard_request_ceiling": MAX_REQUESTS_PER_CYCLE,
        "requests_made": requests,
        "fetches_completed": fetched,
        "failures": failures,
        "station_days": station_days,
        "journal": str(journal_path),
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    atomic_json(state_path, payload)
    atomic_json(output_path, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--active-targets", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--priority-events", type=Path, action="append")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument("--max-observation-age-seconds", type=float, default=5400.0)
    args = parser.parse_args()
    result = run_cycle(
        active_targets=args.active_targets,
        state_path=args.state,
        output_path=args.output,
        journal_path=args.journal,
        priority_events=args.priority_events,
        limit=max(0, args.limit),
        timeout=max(1.0, args.timeout),
        max_observation_age_seconds=max(1.0, args.max_observation_age_seconds),
    )
    print(json.dumps({
        key: result[key]
        for key in (
            "schema_version", "updated_at_utc", "active_target_count",
            "selected_target_count", "request_limit", "requests_made",
            "fetches_completed", "failures", "priority_source_status",
            "priority_target_count", "priority_overflow_count",
            "decision_relevant_coverage_status", "safety",
        )
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
