#!/usr/bin/env python3
"""Build and persist Airport Degree Transition Shadow v1."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import hashlib
import json
import math
import os
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from core.airport_degree_transition_shadow_v1 import (  # noqa: E402
    MONEY_CONTRACT_VERSION,
    STRATEGIES,
    TRANSITION_STRATEGIES,
    build_airport_transition_event,
    quote_freshness,
    sell_to_bids,
    transition_exit_policy_proven,
)
from core.degree_transition_shadow_contract import taker_fee  # noqa: E402
from work.pair_settlement import token_settlements  # noqa: E402
from work.audit_airport_transition_active_entries import (  # noqa: E402
    audit as audit_active_entries,
)


DEFAULT_ATOMIC = ROOT / "outputs/atomic_probability_passport/latest.json"
DEFAULT_ATOMIC_ARCHIVE = ROOT / "outputs/atomic_probability_passport/archive"
DEFAULT_TIMING = ROOT / "outputs/peak_timing_shadow_v2/state.json"
DEFAULT_OUTPUT = ROOT / "outputs/airport_degree_transition_shadow_v1/latest.json"
DEFAULT_HEALTH = ROOT / "outputs/airport_degree_transition_shadow_v1/health.json"
DEFAULT_ACTIVE_ENTRY_AUDIT = (
    ROOT / "outputs/airport_degree_transition_shadow_v1/active_entry_audit.json"
)
DEFAULT_STATE = ROOT / "outputs/airport_degree_transition_shadow_v1/state.json"
DEFAULT_JOURNAL = ROOT / "outputs/airport_degree_transition_shadow_v1/journal"
DEFAULT_SETTLEMENT_CACHE = ROOT / "outputs/pair_market_settlement_cache.json"
DEFAULT_OFFICIAL_WEATHER_CLOSEOUTS = ROOT / "outputs/official_weather_closeouts/latest.json"
CAPTURE_GAP_TOLERANCE_SECONDS = 10 * 60
POSITION_PASSPORT_VERSION = "airport_transition_position_passport_v3"
ENTRY_EXECUTION_RECEIPT_VERSION = "airport_transition_entry_execution_receipt_v1"
REQUIRED_LADDER_ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
ACCOUNTING_STATE_VERSION = "airport_transition_accounting_state_v3"


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def read_atomic_archive_generation(archive_dir: Path, generation: str) -> dict[str, Any]:
    """Read legacy JSON or the compact verified gzip generation."""

    legacy = archive_dir / f"{generation}.json"
    if legacy.exists():
        return read_json(legacy)
    compressed = archive_dir / f"{generation}.json.gz"
    try:
        with gzip.open(compressed, "rt", encoding="utf-8") as stream:
            payload = json.load(stream)
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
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


def _canonical(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _time(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)) or str(value).strip().isdigit():
            epoch = float(value)
            if epoch > 10_000_000_000:
                epoch /= 1000.0
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _atomic_decision_time(atomic: Mapping[str, Any]) -> datetime | None:
    parsed = _time(atomic.get("captured_at_utc") or atomic.get("generated_at_utc"))
    if parsed is not None:
        return parsed
    for event in atomic.get("events") or []:
        if not isinstance(event, Mapping):
            continue
        for quote in event.get("market_ladder") or []:
            if not isinstance(quote, Mapping):
                continue
            parsed = _time(quote.get("captured_at_utc"))
            if parsed is not None:
                return parsed
    return None


def _quote_index(raw_event: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for quote in raw_event.get("market_ladder") or []:
        if isinstance(quote, Mapping) and quote.get("token_id"):
            result[str(quote["token_id"])] = dict(quote)
    return result


def _station_date_key(event: Mapping[str, Any]) -> str:
    return f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"


def _timing_deadline_utc(
    timing_row: Mapping[str, Any] | None, local_date: Any, percentile: str,
) -> datetime | None:
    if not isinstance(timing_row, Mapping):
        return None
    zone_name = str(timing_row.get("timezone") or "")
    clock = (timing_row.get("expected_peak_local") or {}).get(percentile)
    try:
        day = date.fromisoformat(str(local_date))
        local_clock = time.fromisoformat(str(clock))
        zone = ZoneInfo(zone_name)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        return None
    return datetime.combine(day, local_clock, tzinfo=zone).astimezone(timezone.utc)


def _complete_four_book_capture(
    raw_event: Mapping[str, Any], expected_generation: str,
) -> tuple[bool, str]:
    roles = raw_event.get("ladder_roles")
    if not isinstance(roles, Mapping):
        return False, "ladder_roles_missing"
    next_quote = roles.get("higher_step_1_yes")
    next_label = str(
        next_quote.get("bucket_label") if isinstance(next_quote, Mapping) else ""
    ).strip().lower()
    terminal_next = (
        next_label.startswith("≥")
        or "or above" in next_label
        or "or higher" in next_label
    )
    current_quote = roles.get("current_yes")
    current_label = str(
        current_quote.get("bucket_label")
        if isinstance(current_quote, Mapping) else ""
    ).strip().lower()
    terminal_current = (
        current_label.startswith("≥")
        or "or above" in current_label
        or "or higher" in current_label
    )
    next_no = roles.get("higher_step_1_no")
    plus_two = roles.get("higher_step_2_yes")
    explicitly_unavailable = ["higher_step_1_yes", "higher_step_1_no", "higher_step_2_yes"] if (
        terminal_current
        and isinstance(next_quote, Mapping)
        and next_quote.get("present") is False
        and next_quote.get("status") == "market_bucket_not_listed"
        and isinstance(next_no, Mapping)
        and next_no.get("present") is False
        and next_no.get("status") == "market_bucket_not_listed"
        and isinstance(plus_two, Mapping)
        and plus_two.get("present") is False
        and plus_two.get("status") == "market_bucket_not_listed"
    ) else ["higher_step_2_yes"] if (
        isinstance(plus_two, Mapping)
        and plus_two.get("present") is False
        and plus_two.get("status") == "market_bucket_not_listed"
        and terminal_next
    ) else []
    missing = [
        role for role in REQUIRED_LADDER_ROLES
        if not isinstance(roles.get(role), Mapping)
        or (
            roles[role].get("present") is not True
            and role not in explicitly_unavailable
        )
    ]
    if missing:
        return False, f"missing_roles={','.join(missing)}"
    present_roles = [role for role in REQUIRED_LADDER_ROLES if roles[role].get("present") is True]
    generations = {
        str(roles[role].get("capture_generation_id") or "")
        for role in present_roles
    }
    if "" in generations or len(generations) != 1:
        return False, f"role_generation_ids={sorted(generations)}"
    if expected_generation and generations != {expected_generation}:
        return False, (
            f"role_generation_id={next(iter(generations))}; "
            f"atomic_generation_id={expected_generation}"
        )
    if explicitly_unavailable:
        return True, (
            "available roles share one generation; explicit market_not_listed="
            + ",".join(explicitly_unavailable)
        )
    return True, "four roles present in one capture generation"


def _finite_number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _retain_same_station_aviation_high_water(
    coverage_row: dict[str, Any],
    raw_event: dict[str, Any],
    timing_row: Mapping[str, Any] | None,
    *,
    capture_at: datetime | None,
    capture_generation_id: str,
) -> None:
    """Retain a causal same-station aviation maximum across source regressions.

    Some runtime station-day snapshots have been observed to fall after a
    higher same-airport METAR value was already captured.  A daily maximum is
    monotonic, so the lower later snapshot must remain visible as a source
    regression while the prior causal high-water continues to protect shadow
    NO decisions.  Nearby aviation references (notably VHHH for HKO) never
    enter this evidence path.
    """

    weather = (
        raw_event.get("weather")
        if isinstance(raw_event.get("weather"), dict) else {}
    )
    aviation = (
        weather.get("aviation_context")
        if isinstance(weather.get("aviation_context"), Mapping) else {}
    )
    capture_high_water_evidence = (
        aviation.get("station_day_high_water_evidence")
        if isinstance(
            aviation.get("station_day_high_water_evidence"), Mapping
        ) else {}
    )
    raw_icao = str(raw_event.get("icao") or "").upper()
    station = raw_icao
    settlement_station = str(
        weather.get("settlement_station") or ""
    ).upper()
    market_station = str(weather.get("market_station") or "").upper()
    aviation_station = str(aviation.get("station") or "").upper()
    local_date = str(raw_event.get("local_date") or "")
    context_only = bool(
        raw_icao == "HKO"
        or station == "HKO"
        or aviation.get("cannot_set_hko_maximum") is True
        or str(aviation.get("role") or "").lower()
        == "nearby_aviation_reference"
    )
    observation = _time(aviation.get("observation_utc"))
    zone_name = str(
        timing_row.get("timezone") if isinstance(timing_row, Mapping) else ""
    )
    observation_local_date = None
    if observation is not None and zone_name:
        try:
            observation_local_date = observation.astimezone(
                ZoneInfo(zone_name)
            ).date().isoformat()
        except ZoneInfoNotFoundError:
            observation_local_date = None
    source_reported_max = _finite_number(
        aviation.get("source_reported_running_daily_max_c")
    )
    if source_reported_max is None:
        source_reported_max = _finite_number(
            aviation.get("running_daily_max_c")
        )
    capture_retained_max = _finite_number(
        aviation.get("retained_station_day_high_water_c")
    )
    capture_retained_observation = _time(
        capture_high_water_evidence.get("high_water_observation_utc")
    )
    capture_retained_observation_local_date = None
    if capture_retained_observation is not None and zone_name:
        try:
            capture_retained_observation_local_date = (
                capture_retained_observation.astimezone(
                    ZoneInfo(zone_name)
                ).date().isoformat()
            )
        except ZoneInfoNotFoundError:
            capture_retained_observation_local_date = None
    capture_retained_candidate = bool(
        capture_high_water_evidence.get("physical_pass_guard_influence")
        is True
        and capture_high_water_evidence.get("positive_selection_influence")
        is False
        and str(capture_high_water_evidence.get("station") or "").upper()
        == station
        and str(capture_high_water_evidence.get("local_date") or "")
        == local_date
        and capture_retained_max is not None
    )
    capture_retained_rejection_reason = None
    if capture_retained_candidate:
        if capture_retained_observation is None:
            capture_retained_rejection_reason = (
                "capture_high_water_observation_time_missing"
            )
        elif not zone_name or capture_retained_observation_local_date is None:
            capture_retained_rejection_reason = (
                "capture_high_water_local_date_unverifiable"
            )
        elif capture_retained_observation_local_date != local_date:
            capture_retained_rejection_reason = (
                "capture_high_water_local_date_mismatch"
            )
        elif capture_at is None:
            capture_retained_rejection_reason = "capture_time_missing"
        elif capture_retained_observation > capture_at:
            capture_retained_rejection_reason = (
                "capture_high_water_observation_after_capture"
            )
    capture_retained_is_same_station = bool(
        capture_retained_candidate
        and capture_retained_rejection_reason is None
    )
    current_max = (
        capture_retained_max
        if capture_retained_is_same_station else source_reported_max
    )
    same_station_candidate = bool(
        station
        and local_date
        and settlement_station == station
        and market_station == station
        and aviation_station == station
        and not context_only
        and current_max is not None
    )
    future_observation = bool(
        observation is not None
        and capture_at is not None
        and observation > capture_at
    )
    rejection_reason = None
    identity_candidate = bool(
        station
        and local_date
        and aviation_station
        and current_max is not None
        and not context_only
    )
    if identity_candidate and (
        settlement_station != station
        or market_station != station
        or aviation_station != station
    ):
        rejection_reason = "aviation_station_identity_mismatch"
    elif same_station_candidate:
        if observation is None:
            rejection_reason = "aviation_observation_time_missing"
        elif not zone_name or observation_local_date is None:
            rejection_reason = (
                "aviation_observation_local_date_unverifiable"
            )
        elif observation_local_date != local_date:
            rejection_reason = "aviation_observation_local_date_mismatch"
        elif weather.get("date_aligned") is False:
            rejection_reason = "aviation_context_date_alignment_rejected"
        elif capture_at is None:
            rejection_reason = "capture_time_missing"
        elif future_observation:
            rejection_reason = "aviation_observation_after_capture"
    current_is_causal = bool(
        same_station_candidate and rejection_reason is None
    )
    if identity_candidate and rejection_reason is not None:
        rejection = {
            "schema_version": "same_station_aviation_high_water_rejection_v1",
            "status": "NO_EVIDENCE",
            "reason": rejection_reason,
            "station": station,
            "local_date": local_date,
            "running_daily_max_c": current_max,
            "observation_utc": aviation.get("observation_utc"),
            "capture_at_utc": (
                capture_at.isoformat() if capture_at is not None else None
            ),
            "capture_generation_id": capture_generation_id or None,
            "decision_influence": False,
        }
        coverage_row["latest_same_station_aviation_high_water_rejection"] = (
            rejection
        )
        weather["same_station_aviation_high_water_rejection"] = deepcopy(
            rejection
        )

    if (
        capture_retained_candidate
        and capture_retained_rejection_reason is not None
    ):
        capture_rejection = {
            "schema_version": "same_station_aviation_high_water_rejection_v1",
            "status": "NO_EVIDENCE",
            "reason": capture_retained_rejection_reason,
            "station": station,
            "local_date": local_date,
            "running_daily_max_c": capture_retained_max,
            "observation_utc": capture_high_water_evidence.get(
                "high_water_observation_utc"
            ),
            "capture_at_utc": (
                capture_at.isoformat() if capture_at is not None else None
            ),
            "capture_generation_id": capture_generation_id or None,
            "decision_influence": False,
            "physical_pass_guard_influence": False,
            "positive_selection_influence": False,
        }
        coverage_row["quarantined_capture_station_day_high_water"] = {
            "retained_station_day_high_water_c": capture_retained_max,
            "evidence": deepcopy(capture_high_water_evidence),
        }
        coverage_row["latest_capture_high_water_rejection"] = (
            capture_rejection
        )
        weather["same_station_aviation_high_water_rejection"] = deepcopy(
            capture_rejection
        )

    retained = coverage_row.get("same_station_aviation_high_water")
    if not isinstance(retained, dict):
        retained = {}
    retained_observation = _time(retained.get("high_water_observation_utc"))
    retained_observation_local_date = None
    if retained_observation is not None and zone_name:
        try:
            retained_observation_local_date = retained_observation.astimezone(
                ZoneInfo(zone_name)
            ).date().isoformat()
        except ZoneInfoNotFoundError:
            retained_observation_local_date = None
    retained_is_causal = bool(
        not retained
        or (
            retained.get("status") == "PROVEN"
            and str(retained.get("station") or "").upper() == station
            and str(retained.get("local_date") or "") == local_date
            and retained.get("decision_influence") is False
            and retained.get("physical_pass_guard_influence") is True
            and retained.get("positive_selection_influence") is False
            and retained_observation is not None
            and capture_at is not None
            and retained_observation <= capture_at
            and retained_observation_local_date == local_date
        )
    )
    if retained and not retained_is_causal:
        if retained.get("status") != "PROVEN":
            prior_rejection_reason = "retained_high_water_status_not_proven"
        elif retained.get("physical_pass_guard_influence") is not True:
            prior_rejection_reason = "retained_high_water_not_authorized_for_guard"
        elif retained.get("positive_selection_influence") is not False:
            prior_rejection_reason = "retained_high_water_positive_selection_not_forbidden"
        elif retained_observation is None:
            prior_rejection_reason = "retained_high_water_time_missing"
        elif capture_at is None:
            prior_rejection_reason = "capture_time_missing"
        elif retained_observation > capture_at:
            prior_rejection_reason = "retained_high_water_after_capture"
        elif retained_observation_local_date != local_date:
            prior_rejection_reason = "retained_high_water_local_date_mismatch"
        else:
            prior_rejection_reason = "retained_high_water_station_day_identity_mismatch"
        prior_rejection = {
            "schema_version": "same_station_aviation_high_water_rejection_v1",
            "status": "NO_EVIDENCE",
            "reason": prior_rejection_reason,
            "station": station,
            "local_date": local_date,
            "running_daily_max_c": _finite_number(
                retained.get("running_daily_max_c")
            ),
            "observation_utc": retained.get("high_water_observation_utc"),
            "capture_at_utc": (
                capture_at.isoformat() if capture_at is not None else None
            ),
            "capture_generation_id": capture_generation_id or None,
            "decision_influence": False,
            "physical_pass_guard_influence": False,
            "positive_selection_influence": False,
        }
        coverage_row["quarantined_same_station_aviation_high_water"] = (
            deepcopy(retained)
        )
        coverage_row["latest_retained_high_water_rejection"] = (
            prior_rejection
        )
        if rejection_reason is None:
            weather["same_station_aviation_high_water_rejection"] = deepcopy(
                prior_rejection
            )
        retained = {}
    previous_max = _finite_number(retained.get("running_daily_max_c"))
    if current_is_causal:
        high_water = (
            current_max
            if previous_max is None else max(previous_max, current_max)
        )
        capture_source_regression = bool(
            capture_retained_is_same_station
            and capture_high_water_evidence.get("source_regression_detected")
            is True
        )
        regression = bool(
            capture_source_regression
            or (
                previous_max is not None
                and source_reported_max is not None
                and source_reported_max < previous_max - 1e-9
            )
        )
        regression_ever = bool(
            retained.get("source_regression_detected") is True or regression
        )
        observation_utc = str(aviation.get("observation_utc") or "")
        current_regression_signature = (
            f"{observation_utc}|{float(source_reported_max):.4f}|"
            f"{float(high_water):.4f}"
            if regression and observation_utc and source_reported_max is not None
            else None
        )
        prior_regression_signature = retained.get(
            "latest_source_regression_signature"
        )
        if not prior_regression_signature and retained.get(
            "latest_source_regression_observation_utc"
        ):
            prior_reported = _finite_number(
                retained.get("latest_reported_running_daily_max_c")
            )
            prior_high_water = _finite_number(
                retained.get("running_daily_max_c")
            )
            if prior_reported is not None and prior_high_water is not None:
                prior_regression_signature = (
                    f"{retained['latest_source_regression_observation_utc']}|"
                    f"{prior_reported:.4f}|{prior_high_water:.4f}"
                )
        new_regression_evidence = bool(
            current_regression_signature
            and current_regression_signature != prior_regression_signature
        )
        prior_regression_count = int(retained.get("source_regression_count") or 0)
        prior_delta = (
            float(previous_max - source_reported_max)
            if previous_max is not None
            and source_reported_max is not None
            and source_reported_max < previous_max
            else 0.0
        )
        capture_delta = float(
            capture_high_water_evidence.get("source_regression_delta_c")
            or 0.0
        )
        current_regression_delta = max(prior_delta, capture_delta)
        prior_max_regression_delta = float(
            retained.get("maximum_source_regression_delta_c") or 0.0
        )
        prior_contract = (
            retained.get("source_regression_recovery_contract")
            if isinstance(
                retained.get("source_regression_recovery_contract"), Mapping
            ) else {}
        )
        prior_recovery_signature = str(
            retained.get("latest_source_recovery_signature") or ""
        )
        prior_recovery_observations = [
            dict(row)
            for row in retained.get("source_regression_recovery_observations") or []
            if isinstance(row, Mapping)
            and str(row.get("station") or "").upper() == station
            and str(row.get("local_date") or "") == local_date
            and str(row.get("capture_generation_id") or "")
            and _time(row.get("observation_utc")) is not None
            and capture_at is not None
            and _time(row.get("observation_utc")) <= capture_at
        ][-2:] if prior_contract.get("version") == (
            "two_distinct_causal_observations_v2"
        ) else []
        prior_recovery_streak = len(prior_recovery_observations)
        latest_regression_time = _time(
            aviation.get("observation_utc")
            if regression
            else retained.get("latest_source_regression_observation_utc")
        )
        current_observation_time = _time(aviation.get("observation_utc"))
        recovery_signature = (
            f"{observation_utc}|{float(source_reported_max):.4f}|"
            f"{float(high_water):.4f}"
            if observation_utc and source_reported_max is not None
            else ""
        )
        recovery_observation_is_new = bool(
            recovery_signature and recovery_signature != prior_recovery_signature
        )
        recovery_observation_is_after_regression = bool(
            current_observation_time is not None
            and latest_regression_time is not None
            and current_observation_time > latest_regression_time
        )
        recovery_observation_is_consistent = bool(
            regression_ever
            and not regression
            and source_reported_max is not None
            and source_reported_max >= high_water - 1e-9
            and recovery_observation_is_after_regression
            and current_observation_time is not None
            and capture_at is not None
            and current_observation_time <= capture_at
            and bool(capture_generation_id)
        )
        if regression:
            recovery_streak = 0
            recovery_observations: list[dict[str, Any]] = []
            latest_recovery_signature = ""
        elif recovery_observation_is_consistent and recovery_observation_is_new:
            recovery_streak = prior_recovery_streak + 1
            recovery_observations = [
                *prior_recovery_observations,
                {
                    "station": station,
                    "local_date": local_date,
                    "observation_utc": observation_utc,
                    "reported_running_daily_max_c": round(
                        float(source_reported_max), 4
                    ),
                    "retained_running_daily_max_c": round(float(high_water), 4),
                    "capture_generation_id": capture_generation_id or None,
                    "decision_influence": False,
                },
            ][-2:]
            latest_recovery_signature = recovery_signature
        else:
            recovery_streak = prior_recovery_streak
            recovery_observations = prior_recovery_observations
            latest_recovery_signature = prior_recovery_signature
        monetary_recovery_proven = bool(
            regression_ever
            and recovery_streak >= 2
            and len({row.get("observation_utc") for row in recovery_observations}) >= 2
            and len({
                row.get("capture_generation_id")
                for row in recovery_observations
                if row.get("capture_generation_id")
            }) >= 2
        )
        if previous_max is None or current_max > previous_max + 1e-9:
            high_water_observation_utc = (
                capture_high_water_evidence.get(
                    "high_water_observation_utc"
                )
                if capture_retained_is_same_station else None
            ) or aviation.get("observation_utc")
            high_water_generation_id = capture_generation_id or None
        else:
            high_water_observation_utc = retained.get(
                "high_water_observation_utc"
            )
            high_water_generation_id = retained.get(
                "high_water_capture_generation_id"
            )
        retained = {
            "schema_version": "same_station_aviation_high_water_v1",
            "status": "PROVEN",
            "station": station,
            "local_date": local_date,
            "running_daily_max_c": round(float(high_water), 4),
            "high_water_observation_utc": high_water_observation_utc,
            "high_water_capture_generation_id": high_water_generation_id,
            "latest_reported_running_daily_max_c": (
                round(float(source_reported_max), 4)
                if source_reported_max is not None else None
            ),
            "latest_observation_utc": aviation.get("observation_utc"),
            "latest_capture_generation_id": capture_generation_id or None,
            "latest_snapshot_consistency_status": (
                "NO_EVIDENCE" if regression else "PROVEN"
            ),
            "latest_source_regression_detected": regression,
            "latest_source_regression_delta_c": round(
                current_regression_delta, 4
            ),
            "source_regression_detected": regression_ever,
            "source_regression_count": (
                prior_regression_count + (1 if new_regression_evidence else 0)
            ),
            "first_source_regression_observation_utc": (
                retained.get("first_source_regression_observation_utc")
                or (aviation.get("observation_utc") if regression else None)
            ),
            "latest_source_regression_observation_utc": (
                aviation.get("observation_utc")
                if regression else retained.get(
                    "latest_source_regression_observation_utc"
                )
            ),
            "latest_source_regression_signature": (
                current_regression_signature
                if regression else retained.get(
                    "latest_source_regression_signature"
                ) or prior_regression_signature
            ),
            "maximum_source_regression_delta_c": round(
                max(prior_max_regression_delta, current_regression_delta), 4
            ),
            "source_regression_recovery_contract": {
                "version": "two_distinct_causal_observations_v2",
                "status": "PROVEN" if monetary_recovery_proven else "NO_EVIDENCE",
                "reason": (
                    "two_distinct_post_regression_observations_match_retained_high_water"
                    if monetary_recovery_proven
                    else "waiting_for_two_distinct_post_regression_consistent_observations"
                ),
                "required_observations": 2,
                "observed_streak": recovery_streak,
                "observations": deepcopy(recovery_observations),
                "decision_influence": False,
                "all_observations_retained": True,
            },
            "source_regression_recovery_streak": recovery_streak,
            "source_regression_recovery_observations": deepcopy(
                recovery_observations
            ),
            "latest_source_recovery_signature": latest_recovery_signature,
            "date_alignment_basis": "aviation_observation_local_date",
            "decision_influence": False,
            "usage": "paper_shadow_physical_pass_guard_only",
            "physical_pass_guard_influence": True,
            "positive_selection_influence": False,
            "capture_high_water_evidence": deepcopy(
                capture_high_water_evidence
            ),
            "all_observations_retained": True,
        }
        coverage_row["same_station_aviation_high_water"] = retained

    if (
        retained.get("status") == "PROVEN"
        and str(retained.get("station") or "").upper() == station
        and str(retained.get("local_date") or "") == local_date
    ):
        weather["same_station_aviation_high_water"] = deepcopy(retained)


def update_capture_coverage(
    state: dict[str, Any], raw_events: list[dict[str, Any]],
    timing_index: Mapping[tuple[str, str], Mapping[str, Any]],
    *, capture_at: datetime | None, capture_generation_id: Any,
) -> None:
    """Persist proof coverage without influencing shadow decisions."""

    coverage = state.setdefault("capture_coverage", {})
    generation = str(capture_generation_id or "")
    for raw in raw_events:
        key = _station_date_key(raw)
        station, _, local_date = key.partition("|")
        timing_row = timing_index.get((station, local_date))
        row = coverage.setdefault(key, {
            "schema_version": "airport_transition_capture_coverage_v3",
            "station": station,
            "local_date": local_date,
            "capture_count": 0,
            "complete_four_book_capture_count": 0,
            "source_complete_capture_count": 0,
            "source_incomplete_capture_count": 0,
            "max_gap_seconds": None,
            "max_complete_gap_p10_p90_seconds": None,
        })
        row["schema_version"] = "airport_transition_capture_coverage_v3"
        row["timezone"] = (
            timing_row.get("timezone") if isinstance(timing_row, Mapping) else None
        )
        _retain_same_station_aviation_high_water(
            row,
            raw,
            timing_row,
            capture_at=capture_at,
            capture_generation_id=generation,
        )
        p10 = _timing_deadline_utc(timing_row, local_date, "p10")
        p90 = _timing_deadline_utc(timing_row, local_date, "p90")
        row["p10_utc"] = p10.isoformat() if p10 else None
        row["p90_utc"] = p90.isoformat() if p90 else None
        complete, complete_reason = _complete_four_book_capture(raw, generation)
        row["latest_four_book_status"] = "complete" if complete else "incomplete"
        row["latest_four_book_reason"] = complete_reason
        freshness_failures: list[str] = []
        for role in REQUIRED_LADDER_ROLES:
            quote = (raw.get("ladder_roles") or {}).get(role)
            if not isinstance(quote, Mapping) or quote.get("present") is not True:
                continue
            freshness = quote_freshness(quote, capture_at=capture_at)
            if freshness.get("status") != "fresh":
                freshness_failures.append(f"{role}:{freshness.get('status')}")
        source_complete = raw.get("source_status") == "complete"
        unified_complete = complete and source_complete and not freshness_failures
        row["latest_unified_capture_status"] = (
            "complete" if unified_complete else "NO_EVIDENCE"
        )
        row["latest_unified_capture_reason"] = (
            "source and available books are fresh in one atomic generation"
            if unified_complete else
            f"books={complete}; source_complete={source_complete}; "
            f"freshness_failures={freshness_failures}"
        )
        if capture_at is None or (generation and row.get("last_generation_id") == generation):
            continue
        previous_capture = _time(row.get("latest_capture_utc"))
        if previous_capture is not None:
            gap = max(0.0, (capture_at - previous_capture).total_seconds())
            prior_max = float(row.get("max_gap_seconds") or 0.0)
            row["max_gap_seconds"] = round(max(prior_max, gap), 3)
        row["first_capture_utc"] = row.get("first_capture_utc") or capture_at.isoformat()
        row["latest_capture_utc"] = capture_at.isoformat()
        row["capture_count"] = int(row.get("capture_count") or 0) + 1
        row["last_generation_id"] = generation or None
        if raw.get("source_status") == "complete":
            row["source_complete_capture_count"] = int(
                row.get("source_complete_capture_count") or 0
            ) + 1
        else:
            row["source_incomplete_capture_count"] = int(
                row.get("source_incomplete_capture_count") or 0
            ) + 1
        if unified_complete:
            previous_complete = _time(row.get("latest_complete_four_book_capture_utc"))
            if (
                previous_complete is not None and p10 is not None and p90 is not None
                and previous_complete <= p90 and capture_at >= p10
            ):
                complete_gap = max(0.0, (capture_at - previous_complete).total_seconds())
                prior_complete_gap = float(
                    row.get("max_complete_gap_p10_p90_seconds") or 0.0
                )
                row["max_complete_gap_p10_p90_seconds"] = round(
                    max(prior_complete_gap, complete_gap), 3
                )
            row["complete_four_book_capture_count"] = int(
                row.get("complete_four_book_capture_count") or 0
            ) + 1
            row["first_complete_four_book_capture_utc"] = (
                row.get("first_complete_four_book_capture_utc") or capture_at.isoformat()
            )
            row["latest_complete_four_book_capture_utc"] = capture_at.isoformat()

        first_complete = _time(row.get("first_complete_four_book_capture_utc"))
        if p10 is None:
            row["capture_before_p10"] = {
                "status": "NO_EVIDENCE", "reason": "p10 timing contract missing",
            }
        elif first_complete is not None and first_complete <= p10:
            row["capture_before_p10"] = {
                "status": "PROVEN", "reason": "fresh source and book capture at or before p10",
            }
        else:
            row["capture_before_p10"] = {
                "status": "NO_EVIDENCE",
                "reason": "p10 not reached" if capture_at < p10 else "no complete four-book capture at or before p10",
            }

        latest_complete = _time(row.get("latest_complete_four_book_capture_utc"))
        max_gap = row.get("max_complete_gap_p10_p90_seconds")
        if p10 is None or p90 is None:
            continuity = ("NO_EVIDENCE", "p10/p90 timing contract missing")
        elif capture_at < p90:
            continuity = ("NO_EVIDENCE", "p10-p90 window still accumulating")
        elif row["capture_before_p10"]["status"] != "PROVEN":
            continuity = ("NO_EVIDENCE", "capture did not start with complete books by p10")
        elif latest_complete is None or (p90 - latest_complete).total_seconds() > CAPTURE_GAP_TOLERANCE_SECONDS:
            continuity = ("NO_EVIDENCE", "no complete four-book capture through p90")
        elif max_gap is not None and float(max_gap) > CAPTURE_GAP_TOLERANCE_SECONDS:
            continuity = ("NO_EVIDENCE", f"capture gap exceeded {CAPTURE_GAP_TOLERANCE_SECONDS}s")
        else:
            continuity = ("PROVEN", "complete four-book captures continued from p10 through p90")
        row["p10_to_p90_continuity"] = {
            "status": continuity[0], "reason": continuity[1],
            "gap_tolerance_seconds": CAPTURE_GAP_TOLERANCE_SECONDS,
        }


def _last_complete_jsonl_offset(path: Path) -> int:
    """Return the byte just after the last newline-terminated JSONL row."""

    try:
        stream = path.open("rb")
    except OSError:
        return 0
    with stream:
        stream.seek(0, os.SEEK_END)
        end = stream.tell()
        if end == 0:
            return 0
        stream.seek(end - 1)
        if stream.read(1) == b"\n":
            return end
        cursor = end
        while cursor > 0:
            chunk_size = min(8192, cursor)
            cursor -= chunk_size
            stream.seek(cursor)
            chunk = stream.read(chunk_size)
            newline = chunk.rfind(b"\n")
            if newline >= 0:
                return cursor + newline + 1
        return 0


def backfill_same_station_aviation_high_water_from_journal(
    state: dict[str, Any],
    journal_dir: Path,
    raw_events: list[dict[str, Any]],
    timing_index: Mapping[tuple[str, str], Mapping[str, Any]],
    *,
    reference_utc: datetime | None = None,
) -> dict[str, Any]:
    """Bounded migration of current station-day aviation evidence.

    Persisting a high-water only protects generations observed after deploy.
    Existing active positions also need the causal facts already present in
    the append-only journal.  The first attempt reads at most the three UTC
    journal days intersecting a local day.  Persisted byte offsets then limit
    later attempts to newly appended complete lines, so fresh evidence remains
    recoverable without repeatedly loading historical records.  The journal
    itself is never rewritten.
    """

    migration = state.get("same_station_aviation_high_water_migration")
    migration_preexisting = bool(
        isinstance(migration, dict)
        and migration.get("schema_version")
        == "same_station_aviation_high_water_migration_v1"
    )
    if not migration_preexisting:
        migration = {
            "schema_version": "same_station_aviation_high_water_migration_v1",
            "attempted_station_dates": [],
        }
    attempted = {
        str(key) for key in migration.get("attempted_station_dates") or []
    }
    initial_historical_backfill_completed = bool(
        migration.get("initial_historical_backfill_completed") is True
        or (migration_preexisting and attempted)
    )
    stored_offsets = migration.get("journal_offsets_by_station_date")
    if not isinstance(stored_offsets, dict):
        stored_offsets = {}
    coverage = state.setdefault("capture_coverage", {})
    candidate_keys: set[str] = set()
    skipped_future_keys: set[str] = set()
    skipped_capture_proven_keys: set[str] = set()
    for event in raw_events:
        if not isinstance(event, Mapping):
            continue
        key = _station_date_key(event)
        station, _, local_date = key.partition("|")
        weather = (
            event.get("weather")
            if isinstance(event.get("weather"), Mapping) else {}
        )
        aviation = (
            weather.get("aviation_context")
            if isinstance(weather.get("aviation_context"), Mapping) else {}
        )
        capture_evidence = (
            aviation.get("station_day_high_water_evidence")
            if isinstance(
                aviation.get("station_day_high_water_evidence"), Mapping
            ) else {}
        )
        capture_retained = _finite_number(
            aviation.get("retained_station_day_high_water_c")
        )
        capture_already_proven = bool(
            capture_retained is not None
            and capture_evidence.get("physical_pass_guard_influence") is True
            and capture_evidence.get("positive_selection_influence") is False
            and str(capture_evidence.get("station") or "").upper()
            == station
            and str(capture_evidence.get("local_date") or "") == local_date
        )
        if capture_already_proven:
            skipped_capture_proven_keys.add(key)
            continue
        capture_local_date = str(event.get("capture_local_date") or "")
        explicitly_future = bool(
            str(event.get("source_status") or "")
            == "future_event_pending"
            or (
                capture_local_date
                and local_date
                and local_date > capture_local_date
            )
        )
        if explicitly_future:
            skipped_future_keys.add(key)
            continue
        timing_row = timing_index.get((station, local_date))
        zone_name = str(
            timing_row.get("timezone")
            if isinstance(timing_row, Mapping) else ""
        )
        reference_local_date = None
        if reference_utc is not None and zone_name:
            try:
                reference_local_date = reference_utc.astimezone(
                    ZoneInfo(zone_name)
                ).date().isoformat()
            except ZoneInfoNotFoundError:
                reference_local_date = None
        if (
            reference_local_date is not None
            and local_date
            and local_date > reference_local_date
        ):
            skipped_future_keys.add(key)
            continue
        candidate_keys.add(key)
    active_position_keys = {
        str(key) for key in (state.get("active_positions") or {})
    }
    candidate_keys.update(active_position_keys)
    target_keys: list[str] = []
    baseline_initialized_keys: set[str] = set()
    key_paths: dict[str, list[Path]] = {}
    for key in sorted(candidate_keys):
        if isinstance(
            (coverage.get(key) or {}).get(
                "same_station_aviation_high_water"
            ),
            Mapping,
        ):
            continue
        _, _, local_date = key.partition("|")
        try:
            local_day = date.fromisoformat(local_date)
        except ValueError:
            continue
        paths = [
            journal_dir / (
                "airport_degree_transition_"
                f"{(local_day + timedelta(days=offset)).isoformat()}.jsonl"
            )
            for offset in (-1, 0, 1)
        ]
        key_paths[key] = paths
        key_offsets = stored_offsets.get(key)
        if key in attempted and not isinstance(key_offsets, dict):
            # Upgrade an already completed v1 attempt without replaying the
            # large historical journal again.  New bytes appended after this
            # baseline remain discoverable on the next cycle.
            stored_offsets[key] = {
                str(path): _last_complete_jsonl_offset(path)
                for path in paths
            }
            baseline_initialized_keys.add(key)
            continue
        if key not in attempted:
            if (
                initial_historical_backfill_completed
                and key not in active_position_keys
            ):
                stored_offsets[key] = {
                    str(path): _last_complete_jsonl_offset(path)
                    for path in paths
                }
                attempted.add(key)
                baseline_initialized_keys.add(key)
                continue
            stored_offsets[key] = {
                str(path): 0 for path in paths
            }
            target_keys.append(key)
            continue
        if any(
            path.exists()
            and path.stat().st_size
            > int((key_offsets or {}).get(str(path)) or 0)
            for path in paths
        ):
            target_keys.append(key)
    paths_to_keys: dict[Path, set[str]] = defaultdict(set)
    for key in target_keys:
        for path in key_paths.get(key, []):
            paths_to_keys[path].add(key)

    scanned_paths: list[str] = []
    rows_scanned = 0
    for path, path_keys in sorted(paths_to_keys.items(), key=lambda item: str(item[0])):
        if not path.exists():
            continue
        scanned_paths.append(str(path))
        start_offsets = {
            key: int(
                (stored_offsets.get(key) or {}).get(str(path)) or 0
            )
            for key in path_keys
        }
        minimum_offset = min(start_offsets.values(), default=0)
        try:
            stream = path.open("r", encoding="utf-8")
        except OSError:
            continue
        with stream:
            stream.seek(minimum_offset)
            committed_offset = minimum_offset
            while True:
                line_offset = stream.tell()
                line = stream.readline()
                if not line:
                    break
                # A concurrently appended partial JSON line must be retried,
                # not permanently skipped by advancing the cursor past it.
                if not line.endswith("\n"):
                    break
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    committed_offset = stream.tell()
                    continue
                rows_scanned += 1
                generation = str(record.get("capture_generation_id") or "")
                for event in record.get("events") or []:
                    if not isinstance(event, dict):
                        continue
                    key = _station_date_key(event)
                    if (
                        key not in path_keys
                        or line_offset < start_offsets.get(key, 0)
                    ):
                        continue
                    station, _, local_date = key.partition("|")
                    row = coverage.setdefault(key, {
                        "schema_version": "airport_transition_capture_coverage_v3",
                        "station": station,
                        "local_date": local_date,
                        "capture_count": 0,
                        "complete_four_book_capture_count": 0,
                        "source_complete_capture_count": 0,
                        "source_incomplete_capture_count": 0,
                        "max_gap_seconds": None,
                        "max_complete_gap_p10_p90_seconds": None,
                    })
                    event_capture_at = _time(
                        event.get("decision_at_utc")
                        or event.get("captured_at_utc")
                        or record.get("decision_at_utc")
                        or record.get("captured_at_utc")
                        or record.get("generated_at_utc")
                    )
                    _retain_same_station_aviation_high_water(
                        row,
                        event,
                        timing_index.get((station, local_date)),
                        capture_at=event_capture_at,
                        capture_generation_id=generation,
                    )
                committed_offset = stream.tell()
        for key in path_keys:
            key_offsets = stored_offsets.setdefault(key, {})
            key_offsets[str(path)] = max(
                int(key_offsets.get(str(path)) or 0), committed_offset,
            )

    attempted.update(target_keys)
    recovered = sorted(
        key for key in target_keys
        if isinstance(
            (coverage.get(key) or {}).get(
                "same_station_aviation_high_water"
            ),
            Mapping,
        )
    )
    migration.update({
        "initial_historical_backfill_completed": True,
        "attempted_station_dates": sorted(attempted),
        "last_attempted_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "last_target_station_dates": target_keys,
        "last_recovered_station_dates": recovered,
        "last_scanned_paths": scanned_paths,
        "last_rows_scanned": rows_scanned,
        "last_skipped_future_station_dates": sorted(skipped_future_keys),
        "last_skipped_capture_proven_station_dates": sorted(
            skipped_capture_proven_keys
        ),
        "last_baseline_initialized_station_dates": sorted(
            baseline_initialized_keys
        ),
        "journal_offsets_by_station_date": stored_offsets,
        "read_only_journal": True,
    })
    state["same_station_aviation_high_water_migration"] = migration
    return {
        "status": (
            "PROVEN" if recovered else
            "NO_EVIDENCE" if target_keys else "not_needed"
        ),
        "target_station_dates": target_keys,
        "recovered_station_dates": recovered,
        "scanned_paths": scanned_paths,
        "rows_scanned": rows_scanned,
        "skipped_future_station_dates": sorted(skipped_future_keys),
        "skipped_capture_proven_station_dates": sorted(
            skipped_capture_proven_keys
        ),
        "baseline_initialized_station_dates": sorted(
            baseline_initialized_keys
        ),
        "journal_mutated": False,
    }


def _official_settlement_source(event: Mapping[str, Any]) -> str | None:
    station = str(event.get("icao") or "").upper()
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    source = str(weather.get("source") or "").lower()
    if station == "HKO":
        return "hko_daily_extract_absolute_daily_max"
    if station in {"LLBG", "LTFM", "UUWW"}:
        return "noaa_wrh_timeseries"
    if source.startswith("wu_") or "weather_underground" in source:
        return "weather_underground_daily_history_summary"
    if source:
        return "market_station_contract"
    return None


def _position_contract(event: Mapping[str, Any]) -> dict[str, Any]:
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    station = str(
        weather.get("settlement_station") or event.get("icao") or ""
    ).upper()
    contract = {
        "settlement_station": station,
        "market_station": str(weather.get("market_station") or station).upper(),
        "market_temperature_unit": event.get("market_unit"),
        "bucket_rule": event.get("bucket_rule"),
        "source_roles": {"official_settlement": _official_settlement_source(event)},
    }
    contract["contract_sha256"] = hashlib.sha256(
        _canonical(contract).encode()
    ).hexdigest()
    return contract


def _position_identity(
    event: Mapping[str, Any], *, provenance: str = "entry_atomic_event",
) -> dict[str, Any]:
    contract = _position_contract(event)
    required = (
        contract.get("settlement_station"), contract.get("market_station"),
        contract.get("market_temperature_unit"), contract.get("bucket_rule"),
        (contract.get("source_roles") or {}).get("official_settlement"),
        event.get("local_date"),
    )
    status = "PROVEN" if all(value not in {None, ""} for value in required) else "NO_EVIDENCE"
    passport = {
        "version": POSITION_PASSPORT_VERSION,
        "status": status,
        "reason": "complete_atomic_station_contract" if status == "PROVEN" else "position_contract_incomplete",
        "provenance": provenance,
        "captured_at_utc": event.get("captured_at_utc"),
        "capture_generation_id": event.get("capture_generation_id"),
        "station_contract": contract,
    }
    passport["passport_sha256"] = hashlib.sha256(
        _canonical(passport).encode()
    ).hexdigest()
    return {
        "event_slug": event.get("event_slug"),
        "city": event.get("city"),
        "icao": str(event.get("icao") or "").upper() or None,
        "settlement_station": contract["settlement_station"],
        "market_date": event.get("local_date"),
        "market_temperature_unit": contract["market_temperature_unit"],
        "bucket_rule": contract["bucket_rule"],
        "entry_passport": passport,
    }


def _entry_quote(event: Mapping[str, Any], token_id: str) -> Mapping[str, Any] | None:
    selection = event.get("single_monetary_shadow_selection")
    if isinstance(selection, Mapping):
        quote = selection.get("quote")
        if isinstance(quote, Mapping) and str(quote.get("token_id") or "") == token_id:
            return quote
    observations = event.get("strategy_observations")
    if isinstance(observations, Mapping):
        for observation in observations.values():
            candidate = (
                observation.get("candidate")
                if isinstance(observation, Mapping) else None
            )
            quote = candidate.get("quote") if isinstance(candidate, Mapping) else None
            if isinstance(quote, Mapping) and str(quote.get("token_id") or "") == token_id:
                return quote
    ladder_roles = event.get("ladder_roles")
    if isinstance(ladder_roles, Mapping):
        for row in ladder_roles.values():
            if isinstance(row, Mapping) and str(row.get("token_id") or "") == token_id:
                return row
    for field in ("market_ladder", "full_ladder"):
        for row in event.get(field) or []:
            if isinstance(row, Mapping) and str(row.get("token_id") or "") == token_id:
                return row
    return None


def _entry_fill_from_asks(quote: Mapping[str, Any], budget_usd: float) -> dict[str, Any]:
    remaining = max(float(budget_usd), 0.0)
    cost = shares = 0.0
    levels: list[dict[str, float]] = []
    for level in quote.get("asks_top") or []:
        try:
            price = float(level.get("price"))
            size = float(level.get("size"))
        except (AttributeError, TypeError, ValueError):
            continue
        if 0.0 < price <= 1.0 and size > 0.0:
            levels.append({"price": price, "size": size})
    levels.sort(key=lambda row: row["price"])
    if not levels:
        try:
            best_ask = float(quote.get("best_ask"))
            ask_depth = float(quote.get("ask_depth_usd"))
        except (TypeError, ValueError):
            best_ask = ask_depth = 0.0
        if 0.0 < best_ask <= 1.0 and ask_depth > 0.0:
            levels = [{"price": best_ask, "size": ask_depth / best_ask}]
    for level in levels:
        price = level["price"]
        size = level["size"]
        level_cost = price * size
        used_cost = min(remaining, level_cost)
        shares += used_cost / price
        cost += used_cost
        remaining -= used_cost
        if remaining <= 1e-9:
            break
    return {
        "fully_filled": remaining <= 1e-9,
        "cost_usd": round(cost, 8),
        "shares": round(shares, 8),
        "average_ask": round(cost / shares, 8) if shares > 0 else None,
    }


def entry_execution_receipt(
    event: Mapping[str, Any], position: Mapping[str, Any],
) -> dict[str, Any]:
    """Freeze the exact entry book proof inside the position itself."""

    token_id = str(position.get("token_id") or "")
    quote = _entry_quote(event, token_id)
    generation = str(position.get("capture_generation_id") or "")
    event_generation = str(event.get("capture_generation_id") or "")
    stake = float(position.get("stake_usd") or 0.0)
    decision_at = _time(
        position.get("decision_at_utc")
        or event.get("decision_at_utc")
        or event.get("captured_at_utc")
    )
    reasons: list[str] = []
    fill: dict[str, Any] = {
        "fully_filled": False, "cost_usd": 0.0,
        "shares": 0.0, "average_ask": None,
    }
    freshness = {"status": "quote_missing", "age_seconds": None}
    if not token_id:
        reasons.append("entry_token_missing")
    if not generation or generation != event_generation:
        reasons.append("entry_generation_mismatch")
    if quote is None:
        reasons.append("entry_quote_missing_from_atomic_generation")
    else:
        fill = _entry_fill_from_asks(quote, stake)
        freshness = quote_freshness(quote, capture_at=decision_at)
        if freshness.get("status") != "fresh":
            reasons.append(str(freshness.get("status") or "entry_quote_not_fresh"))
        if not fill.get("fully_filled"):
            reasons.append("entry_ask_depth_insufficient")
        try:
            ask_depth = float(quote.get("ask_depth_usd"))
        except (TypeError, ValueError):
            ask_depth = None
        if ask_depth is None:
            reasons.append("entry_ask_depth_missing")
        elif ask_depth + 1e-8 < stake:
            reasons.append("entry_ask_depth_below_stake")
        expected_ask = position.get("entry_average_ask")
        if (
            expected_ask is None or fill.get("average_ask") is None
            or abs(float(expected_ask) - float(fill["average_ask"])) > 1e-7
        ):
            reasons.append("entry_average_ask_mismatch")
        expected_shares = position.get("shares")
        if (
            expected_shares is None
            or abs(float(expected_shares) - float(fill.get("shares") or 0.0)) > 1e-7
        ):
            reasons.append("entry_shares_mismatch")
    receipt = {
        "version": ENTRY_EXECUTION_RECEIPT_VERSION,
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reasons": reasons,
        "capture_generation_id": generation or None,
        "captured_at_utc": event.get("captured_at_utc"),
        "decision_at_utc": (
            decision_at.isoformat() if decision_at is not None else None
        ),
        "token_id": token_id or None,
        "side": position.get("side"),
        "bucket_label": position.get("bucket_label"),
        "role": position.get("role"),
        "quote": ({
            field: quote.get(field)
            for field in (
                "fetch_status", "status", "best_bid", "best_ask",
                "bid_depth_usd", "ask_depth_usd", "spread",
                "book_timestamp", "captured_at_utc", "capture_generation_id",
            )
        } if quote is not None else None),
        "fill": fill,
        "freshness": freshness,
        "stake_usd": stake,
        "entry_fee_usd": position.get("entry_fee_usd"),
        "missing_bid": bool(quote is not None and quote.get("best_bid") is None),
        "decision_influence": False,
    }
    receipt["receipt_sha256"] = hashlib.sha256(
        _canonical(receipt).encode()
    ).hexdigest()
    return receipt


def backfill_position_entry_receipts(
    state: dict[str, Any], archived_events: Mapping[str, Mapping[str, Any]],
) -> dict[str, int]:
    changed = proven = no_evidence = 0
    for lifecycle in ("active_positions", "closed_positions"):
        for key, position in (state.get(lifecycle) or {}).items():
            if not isinstance(position, dict):
                continue
            existing = position.get("entry_execution_receipt") or {}
            material = {k: v for k, v in existing.items() if k != "receipt_sha256"}
            valid = bool(
                existing.get("version") == ENTRY_EXECUTION_RECEIPT_VERSION
                and existing.get("receipt_sha256") == hashlib.sha256(
                    _canonical(material).encode()
                ).hexdigest()
            )
            if valid:
                if existing.get("status") == "PROVEN":
                    proven += 1
                else:
                    no_evidence += 1
                continue
            event = archived_events.get(str(key))
            if not isinstance(event, Mapping):
                no_evidence += 1
                continue
            receipt = entry_execution_receipt(event, position)
            position["entry_execution_receipt"] = receipt
            changed += 1
            if receipt["status"] == "PROVEN":
                proven += 1
            else:
                no_evidence += 1
    return {"changed": changed, "proven": proven, "no_evidence": no_evidence}


def backfill_position_identities(
    state: dict[str, Any], events_by_key: Mapping[str, Mapping[str, Any]],
) -> dict[str, int]:
    """Migrate pre-passport shadow rows without changing monetary state."""

    changed = proven = no_evidence = 0
    for lifecycle in ("active_positions", "closed_positions"):
        for key, position in (state.get(lifecycle) or {}).items():
            if not isinstance(position, dict):
                continue
            station, _, market_date = str(key).partition("|")
            event = events_by_key.get(str(key))
            market_identity_before = _canonical(position)
            if isinstance(event, Mapping):
                for field, value in (
                    ("event_slug", event.get("event_slug")),
                    ("city", event.get("city")),
                    ("icao", str(event.get("icao") or "").upper() or None),
                ):
                    if not position.get(field) and value not in {None, ""}:
                        position[field] = value
            existing = position.get("entry_passport") or {}
            existing_contract = existing.get("station_contract") or {}
            existing_contract_material = {
                k: v for k, v in existing_contract.items() if k != "contract_sha256"
            }
            existing_passport_material = {
                k: v for k, v in existing.items() if k != "passport_sha256"
            }
            existing_valid = (
                existing.get("version") == POSITION_PASSPORT_VERSION
                and existing_contract.get("contract_sha256") == hashlib.sha256(
                    _canonical(existing_contract_material).encode()
                ).hexdigest()
                and existing.get("passport_sha256") == hashlib.sha256(
                    _canonical(existing_passport_material).encode()
                ).hexdigest()
            )
            if existing_valid and (
                existing.get("status") == "PROVEN" or not isinstance(event, Mapping)
            ):
                changed += _canonical(position) != market_identity_before
                if existing.get("status") == "PROVEN":
                    proven += 1
                else:
                    no_evidence += 1
                continue
            if isinstance(event, Mapping):
                identity = _position_identity(
                    event,
                    provenance=str(
                        event.get("_passport_provenance")
                        or "state_migration_from_current_atomic_event"
                    ),
                )
            else:
                identity = _position_identity(
                    {"icao": station, "local_date": market_date},
                    provenance="state_migration_without_atomic_event",
                )
            before = market_identity_before
            for field, value in identity.items():
                position[field] = value
            changed += _canonical(position) != before
            if identity["entry_passport"]["status"] == "PROVEN":
                proven += 1
            else:
                no_evidence += 1
    return {"changed": changed, "proven": proven, "no_evidence": no_evidence}


def load_archived_position_events(
    state: Mapping[str, Any], archive_dir: Path,
) -> dict[str, dict[str, Any]]:
    """Recover original entry evidence; never infer missing market metadata."""

    recovered: dict[str, dict[str, Any]] = {}
    cache: dict[str, dict[str, Any]] = {}
    for lifecycle in ("active_positions", "closed_positions"):
        for key, position in (state.get(lifecycle) or {}).items():
            if not isinstance(position, Mapping):
                continue
            passport = position.get("entry_passport") or {}
            receipt = position.get("entry_execution_receipt") or {}
            if (
                passport.get("version") == POSITION_PASSPORT_VERSION
                and passport.get("status") == "PROVEN"
                and receipt.get("version") == ENTRY_EXECUTION_RECEIPT_VERSION
                and receipt.get("status") == "PROVEN"
            ):
                continue
            generation = str(position.get("capture_generation_id") or "")
            if not generation:
                continue
            board = cache.setdefault(
                generation, read_atomic_archive_generation(archive_dir, generation)
            )
            candidates = [
                raw for raw in board.get("events") or []
                if isinstance(raw, Mapping) and _station_date_key(raw) == str(key)
            ]
            token_id = str(position.get("token_id") or "")
            matching = [
                raw for raw in candidates if token_id in _quote_index(raw)
            ]
            for raw in matching or candidates[:1]:
                event = dict(raw)
                event["captured_at_utc"] = (
                    board.get("captured_at_utc") or board.get("generated_at_utc")
                )
                event["capture_generation_id"] = generation
                event["_passport_provenance"] = (
                    "state_migration_from_entry_atomic_archive"
                )
                recovered[str(key)] = event
                break
    return recovered


def _position_scenarios(
    position: Mapping[str, Any], quote: Mapping[str, Any], *,
    fee_rate: float, decision_at: datetime | None,
) -> dict[str, Any]:
    freshness = quote_freshness(quote, capture_at=decision_at)
    if freshness["status"] != "fresh":
        return {
            "status": "NO_EVIDENCE",
            "reason": str(freshness.get("status") or "quote_not_fresh"),
            "quote_freshness": freshness,
            "quick_exit": {
                "status": "NO_EVIDENCE",
                "reason": "quote_not_fresh_at_decision",
            },
            "stake_recovery": {
                "status": "NO_EVIDENCE",
                "reason": "quote_not_fresh_at_decision",
            },
            "partial_25_percent": {
                "status": "NO_EVIDENCE",
                "reason": "quote_not_fresh_at_decision",
            },
            "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
        }
    shares = float(position.get("shares") or 0.0)
    sold = sell_to_bids(quote, shares)
    if not sold["fully_filled"]:
        return {
            "status": "NO_EVIDENCE",
            "reason": "missing_or_insufficient_bid",
            "quote_freshness": freshness,
            "quick_exit": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "stake_recovery": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "partial_25_percent": {"status": "NO_EVIDENCE", "reason": "missing_or_insufficient_bid"},
            "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
        }
    bid = float(sold["average_bid"])
    fee = taker_fee(shares, bid, fee_rate)
    entry_cost = float(position.get("stake_usd") or 0.0) + float(position.get("entry_fee_usd") or 0.0)
    net = float(sold["proceeds_usd"]) - fee
    recover_shares = min(shares, entry_cost / bid) if bid > 0 else shares
    recover_fee = taker_fee(recover_shares, bid, fee_rate)
    partial_shares = shares * 0.25
    partial_fee = taker_fee(partial_shares, bid, fee_rate)
    return {
        "status": "PROVEN",
        "reason": "fresh_real_bid_depth_available",
        "quote_freshness": freshness,
        "quick_exit": {
            "status": "executable", "net_proceeds_usd": round(net, 8),
            "realized_pnl_usd": round(net - entry_cost, 8),
        },
        "stake_recovery": {
            "status": "executable", "shares_sold": round(recover_shares, 8),
            "net_proceeds_usd": round(recover_shares * bid - recover_fee, 8),
            "shares_retained": round(shares - recover_shares, 8),
        },
        "partial_25_percent": {
            "status": "executable", "shares_sold": round(partial_shares, 8),
            "net_proceeds_usd": round(partial_shares * bid - partial_fee, 8),
            "shares_retained": round(shares - partial_shares, 8),
        },
        "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
    }


def _replacement_observation(
    event: Mapping[str, Any],
    position: Mapping[str, Any],
    old_quote: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Compact proof of why an active paper position was not replaced.

    The full event and ladder remain in the append-only journal.  This
    passport puts the incumbent exit book, the evaluated alternatives, and
    the exact rejection reasons directly on the portfolio action without
    changing the decision or granting monetary permission.
    """

    scenarios = (
        event.get("lifecycle_scenarios")
        if isinstance(event.get("lifecycle_scenarios"), Mapping)
        else {
            "status": "NO_EVIDENCE",
            "reason": "active_token_book_missing",
        }
    )
    quote = old_quote if isinstance(old_quote, Mapping) else {}
    candidates: list[dict[str, Any]] = []
    for candidate in event.get("strategy_candidates") or []:
        if not isinstance(candidate, Mapping):
            continue
        economics = (
            candidate.get("economics")
            if isinstance(candidate.get("economics"), Mapping)
            else {}
        )
        candidate_quote = (
            candidate.get("quote")
            if isinstance(candidate.get("quote"), Mapping)
            else {}
        )
        contract = (
            candidate.get("monetary_shadow_contract")
            if isinstance(candidate.get("monetary_shadow_contract"), Mapping)
            else {}
        )
        candidates.append({
            "strategy": candidate.get("strategy"),
            "role": candidate.get("role"),
            "bucket_label": candidate.get("bucket_label"),
            "side": candidate.get("side"),
            "weather_probability": candidate.get("weather_probability"),
            "observer_status": candidate.get("observer_status"),
            "contract_status": contract.get("status"),
            "contract_reasons": contract.get("reasons") or [],
            "entry_status": economics.get("entry_status"),
            "entry_rejection": economics.get("entry_rejection"),
            "expected_settlement_pnl_usd": economics.get(
                "expected_settlement_pnl_usd"
            ),
            "quote": {
                "token_id": candidate_quote.get("token_id"),
                "capture_generation_id": candidate_quote.get(
                    "capture_generation_id"
                ),
                "captured_at_utc": candidate_quote.get("captured_at_utc"),
                "best_ask": candidate_quote.get("best_ask"),
                "best_bid": candidate_quote.get("best_bid"),
                "ask_depth_usd": candidate_quote.get("ask_depth_usd"),
                "bid_depth_usd": candidate_quote.get("bid_depth_usd"),
                "spread": candidate_quote.get("spread"),
                "status": candidate_quote.get("status"),
            },
            "decision_influence": False,
        })
    passport = {
        "schema_version": "airport_replacement_observation_v1",
        "capture_generation_id": event.get("capture_generation_id"),
        "decision_at_utc": event.get("decision_at_utc"),
        "position": {
            "token_id": position.get("token_id"),
            "role": position.get("role"),
            "bucket_label": position.get("bucket_label"),
            "side": position.get("side"),
            "shares": position.get("shares"),
        },
        "incumbent_exit": {
            "book_present": bool(old_quote),
            "token_id": quote.get("token_id"),
            "capture_generation_id": quote.get("capture_generation_id"),
            "captured_at_utc": quote.get("captured_at_utc"),
            "best_bid": quote.get("best_bid"),
            "bid_depth_usd": quote.get("bid_depth_usd"),
            "best_ask": quote.get("best_ask"),
            "spread": quote.get("spread"),
            "scenario_status": scenarios.get("status"),
            "scenario_reason": scenarios.get("reason"),
            "quote_freshness": scenarios.get("quote_freshness"),
            "quick_exit": scenarios.get("quick_exit"),
            "partial_25_percent": scenarios.get("partial_25_percent"),
            "stake_recovery": scenarios.get("stake_recovery"),
        },
        "candidate_count": len(candidates),
        "candidates": candidates,
        "all_observations_retained": True,
        "decision_influence": False,
    }
    passport["passport_sha256"] = hashlib.sha256(
        _canonical(passport).encode("utf-8")
    ).hexdigest()
    return passport


def _replacement_observation_valid(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    expected = str(value.get("passport_sha256") or "")
    material = dict(value)
    material.pop("passport_sha256", None)
    return bool(expected) and expected == hashlib.sha256(
        _canonical(material).encode("utf-8")
    ).hexdigest()


def _fresh_executable_exit_evidence(
    observation: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Retain a causal executable exit as history, never as current permission."""

    if not _replacement_observation_valid(observation):
        return None
    incumbent = observation.get("incumbent_exit")
    if not isinstance(incumbent, Mapping):
        return None
    freshness = incumbent.get("quote_freshness")
    quick_exit = incumbent.get("quick_exit")
    if (
        incumbent.get("scenario_status") != "PROVEN"
        or not isinstance(freshness, Mapping)
        or freshness.get("status") != "fresh"
        or not isinstance(quick_exit, Mapping)
        or quick_exit.get("status") != "executable"
    ):
        return None
    evidence = {
        "schema_version": "airport_fresh_executable_exit_evidence_v1",
        "status": "PROVEN",
        "capture_generation_id": observation.get("capture_generation_id"),
        "decision_at_utc": observation.get("decision_at_utc"),
        "replacement_observation_sha256": observation.get("passport_sha256"),
        "incumbent_exit": deepcopy(dict(incumbent)),
        "historical_observation_only": True,
        "all_observations_retained": True,
        "decision_influence": False,
    }
    evidence["evidence_sha256"] = hashlib.sha256(
        _canonical(evidence).encode("utf-8")
    ).hexdigest()
    return evidence


def _fresh_executable_exit_evidence_valid(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    expected = str(value.get("evidence_sha256") or "")
    material = dict(value)
    material.pop("evidence_sha256", None)
    incumbent = value.get("incumbent_exit")
    freshness = (
        incumbent.get("quote_freshness")
        if isinstance(incumbent, Mapping)
        and isinstance(incumbent.get("quote_freshness"), Mapping)
        else {}
    )
    quick_exit = (
        incumbent.get("quick_exit")
        if isinstance(incumbent, Mapping)
        and isinstance(incumbent.get("quick_exit"), Mapping)
        else {}
    )
    return bool(
        expected
        and value.get("schema_version")
        == "airport_fresh_executable_exit_evidence_v1"
        and value.get("status") == "PROVEN"
        and value.get("historical_observation_only") is True
        and value.get("decision_influence") is False
        and isinstance(incumbent, Mapping)
        and incumbent.get("scenario_status") == "PROVEN"
        and freshness.get("status") == "fresh"
        and quick_exit.get("status") == "executable"
        and expected == hashlib.sha256(
            _canonical(material).encode("utf-8")
        ).hexdigest()
    )


def apply_official_settlements(
    state: dict[str, Any],
    settlements: Mapping[str, tuple[float, str | None]],
    official_weather: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Close shadow positions only from proven resolved-token payouts."""

    state.setdefault("initial_cash_usd", 100.0)
    state.setdefault("cash_usd", float(state["initial_cash_usd"]))
    active = state.setdefault("active_positions", {})
    closed = state.setdefault("closed_positions", {})
    state.setdefault("realized_pnl_usd", 0.0)
    actions: dict[str, dict[str, Any]] = {}
    weather_by_key = official_weather or {}
    for key, position in list(active.items()):
        token = str(position.get("token_id") or "")
        settlement = settlements.get(token)
        if settlement is None:
            continue
        payout_per_share, closed_at = settlement
        if payout_per_share not in {0.0, 1.0} or not closed_at:
            continue
        shares = float(position.get("shares") or 0.0)
        payout = shares * float(payout_per_share)
        current_leg_cost = (
            float(position.get("stake_usd") or 0.0)
            + float(position.get("entry_fee_usd") or 0.0)
        )
        current_leg_pnl = payout - current_leg_cost
        prior_realized = float(position.get("prior_realized_pnl_usd") or 0.0)
        total_position_pnl = prior_realized + current_leg_pnl
        weather = weather_by_key.get(key) or {}
        official_final = weather.get("official_final_c")
        state["cash_usd"] = float(state.get("cash_usd") or 0.0) + payout
        state["realized_pnl_usd"] = (
            float(state.get("realized_pnl_usd") or 0.0) + current_leg_pnl
        )
        result = {
            **position,
            "status": "officially_settled",
            "closed_at_utc": str(closed_at),
            "official_result_confirmed": True,
            "final_value_per_share": float(payout_per_share),
            "official_payout_usd": round(payout, 8),
            "current_leg_pnl_after_costs_usd": round(current_leg_pnl, 8),
            "position_pnl_after_costs_usd": round(total_position_pnl, 8),
            "settlement_evidence": "polymarket_resolved_token_outcomes",
            "official_weather_final_c": official_final,
            "official_weather_result_confirmed": official_final is not None,
            "official_weather_source_status": weather.get("source_status"),
            "official_market_settlement_pending": False,
        }
        closed[key] = result
        del active[key]
        actions[key] = {
            "exposure_key": key,
            "action": "SETTLE_OFFICIAL",
            "token_id": token,
            "final_value_per_share": float(payout_per_share),
            "pnl_after_costs_usd": round(total_position_pnl, 8),
            "official_weather_final_c": official_final,
            "official_weather_result_confirmed": official_final is not None,
        }
    state["cash_usd"] = round(float(state.get("cash_usd") or 0.0), 10)
    state["realized_pnl_usd"] = round(
        float(state.get("realized_pnl_usd") or 0.0), 10
    )
    return actions


def attach_official_weather_to_closed_positions(
    state: dict[str, Any], official_weather: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    attached: list[str] = []
    for key, position in (state.get("closed_positions") or {}).items():
        weather = official_weather.get(key) or {}
        official_final = weather.get("official_final_c")
        if official_final is None or position.get("official_weather_result_confirmed") is True:
            continue
        position["official_weather_final_c"] = official_final
        position["official_weather_result_confirmed"] = True
        position["official_weather_source_status"] = weather.get("source_status")
        position["official_weather_passport_sha256"] = weather.get("passport_sha256")
        position["official_weather_attached_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        attached.append(key)
    return attached


def attach_official_weather_to_active_positions(
    state: dict[str, Any], official_weather: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    """Retain a finalized station result while exchange settlement is pending."""

    attached: list[str] = []
    for key, position in (state.get("active_positions") or {}).items():
        weather = official_weather.get(key) or {}
        official_final = weather.get("official_final_c")
        if official_final is None:
            continue
        if (
            position.get("official_weather_result_confirmed") is True
            and position.get("official_weather_final_c") == official_final
        ):
            continue
        position["official_weather_final_c"] = official_final
        position["official_weather_result_confirmed"] = True
        position["official_weather_source_status"] = weather.get("source_status")
        position["official_weather_passport_sha256"] = weather.get(
            "passport_sha256"
        )
        position["official_weather_attached_at_utc"] = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")
        position["official_market_settlement_pending"] = True
        attached.append(key)
    return attached


def update_quarantined_accounting_epochs(
    state: dict[str, Any],
    settlements: Mapping[str, tuple[float, str | None]],
    official_weather: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Finish archived shadow positions without changing current-epoch PnL.

    A money-contract upgrade intentionally quarantines the old accounting
    epoch. Its evidence must still receive later market settlement and the
    official weather final, otherwise versioning would silently orphan active
    paper cases.
    """

    actions: list[dict[str, Any]] = []
    for epoch in state.get("quarantined_accounting_epochs") or []:
        active = epoch.setdefault("active_positions", {})
        closed = epoch.setdefault("closed_positions", {})
        for key, position in list(active.items()):
            settlement = settlements.get(str(position.get("token_id") or ""))
            if settlement is None:
                continue
            payout_per_share, closed_at = settlement
            if payout_per_share not in {0.0, 1.0} or not closed_at:
                continue
            shares = float(position.get("shares") or 0.0)
            payout = shares * float(payout_per_share)
            leg_cost = (
                float(position.get("stake_usd") or 0.0)
                + float(position.get("entry_fee_usd") or 0.0)
            )
            leg_pnl = payout - leg_cost
            total_pnl = (
                float(position.get("prior_realized_pnl_usd") or 0.0)
                + leg_pnl
            )
            weather = official_weather.get(key) or {}
            official_final = weather.get("official_final_c")
            closed[key] = {
                **position,
                "status": "officially_settled",
                "closed_at_utc": str(closed_at),
                "official_result_confirmed": True,
                "final_value_per_share": float(payout_per_share),
                "official_payout_usd": round(payout, 8),
                "current_leg_pnl_after_costs_usd": round(leg_pnl, 8),
                "position_pnl_after_costs_usd": round(total_pnl, 8),
                "settlement_evidence": "polymarket_resolved_token_outcomes",
                "official_weather_final_c": official_final,
                "official_weather_result_confirmed": official_final is not None,
                "official_weather_source_status": weather.get("source_status"),
                "accounting_scope": "quarantined_research_epoch",
            }
            del active[key]
            epoch["post_quarantine_realized_pnl_usd"] = round(
                float(epoch.get("post_quarantine_realized_pnl_usd") or 0.0)
                + leg_pnl,
                10,
            )
            actions.append({
                "quarantine_id": epoch.get("quarantine_id"),
                "exposure_key": key,
                "action": "SETTLE_QUARANTINED_OFFICIAL",
                "pnl_after_costs_usd": round(total_pnl, 8),
            })
        for key, position in closed.items():
            weather = official_weather.get(key) or {}
            official_final = weather.get("official_final_c")
            if (
                official_final is None
                or position.get("official_weather_result_confirmed") is True
            ):
                continue
            position["official_weather_final_c"] = official_final
            position["official_weather_result_confirmed"] = True
            position["official_weather_source_status"] = weather.get("source_status")
            position["official_weather_passport_sha256"] = weather.get(
                "passport_sha256"
            )
    return actions


def quarantine_unproven_accounting_epoch(
    state: dict[str, Any],
    *,
    quarantined_at_utc: str,
) -> dict[str, Any]:
    """Isolate legacy paper money without deleting its evidence.

    Cash and PnL are shared across positions, so one unproven leg makes the
    old aggregate impossible to split causally.  The complete epoch is moved
    aside and a clean forward-only accounting epoch starts at the configured
    initial cash.  This affects only this shadow state.
    """

    state.setdefault("initial_cash_usd", 100.0)
    active = state.get("active_positions") or {}
    closed = state.get("closed_positions") or {}
    positions = {**closed, **active}
    invalid: list[dict[str, str]] = []
    for lifecycle, values in (("active", active), ("closed", closed)):
        for key, position in values.items():
            contract = position.get("entry_monetary_shadow_contract") or {}
            reasons = []
            if contract.get("status") != "ELIGIBLE":
                reasons.append("entry_contract_not_eligible")
            if contract.get("contract_version") != MONEY_CONTRACT_VERSION:
                reasons.append("entry_contract_version_not_current")
            if reasons:
                invalid.append(
                    {
                        "lifecycle": lifecycle,
                        "exposure_key": str(key),
                        "reasons": ",".join(reasons),
                    }
                )

    prior_accounting_contract_version = state.get("accounting_contract_version")
    state["accounting_contract_version"] = MONEY_CONTRACT_VERSION
    state["accounting_state_version"] = ACCOUNTING_STATE_VERSION
    if not positions or not invalid:
        state.setdefault(
            "accounting_epoch_id",
            hashlib.sha256(
                f"{MONEY_CONTRACT_VERSION}|{quarantined_at_utc}".encode("utf-8")
            ).hexdigest(),
        )
        state.setdefault("accounting_epoch_started_at_utc", quarantined_at_utc)
        return {
            "status": "NO_EVIDENCE" if not positions else "PROVEN",
            "quarantined": False,
            "invalid_positions": len(invalid),
        }

    legacy_snapshot = {
        "prior_schema_version": state.get("schema_version"),
        "prior_accounting_contract_version": prior_accounting_contract_version,
        "initial_cash_usd": state.get("initial_cash_usd"),
        "cash_usd": state.get("cash_usd"),
        "realized_pnl_usd": state.get("realized_pnl_usd"),
        "active_positions": deepcopy(active),
        "closed_positions": deepcopy(closed),
        "invalid_positions": invalid,
    }
    quarantine_id = hashlib.sha256(
        _canonical(legacy_snapshot).encode("utf-8")
    ).hexdigest()
    epochs = state.setdefault("quarantined_accounting_epochs", [])
    if not any(row.get("quarantine_id") == quarantine_id for row in epochs):
        epochs.append(
            {
                "quarantine_id": quarantine_id,
                "quarantined_at_utc": quarantined_at_utc,
                "reason": "legacy_money_not_proven_under_current_causal_contract",
                "settlement_status": "archived_for_research_not_current_pnl",
                "all_observations_retained": True,
                **legacy_snapshot,
            }
        )
    state["active_positions"] = {}
    state["closed_positions"] = {}
    state["cash_usd"] = float(state["initial_cash_usd"])
    state["realized_pnl_usd"] = 0.0
    state["accounting_epoch_id"] = hashlib.sha256(
        f"{quarantine_id}|{MONEY_CONTRACT_VERSION}".encode("utf-8")
    ).hexdigest()
    state["accounting_epoch_started_at_utc"] = quarantined_at_utc
    state["last_accounting_quarantine_id"] = quarantine_id
    return {
        "status": "PROVEN",
        "quarantined": True,
        "quarantine_id": quarantine_id,
        "invalid_positions": len(invalid),
        "active_positions_quarantined": len(active),
        "closed_positions_quarantined": len(closed),
        "legacy_cash_usd": legacy_snapshot.get("cash_usd"),
        "legacy_realized_pnl_usd": legacy_snapshot.get("realized_pnl_usd"),
    }


def apply_combined_portfolio(
    built_events: list[dict[str, Any]],
    raw_events: list[dict[str, Any]],
    state: dict[str, Any],
    *,
    fee_rate: float,
    settlement_actions: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    state.setdefault("initial_cash_usd", 100.0)
    state.setdefault("cash_usd", float(state["initial_cash_usd"]))
    state.setdefault("realized_pnl_usd", 0.0)
    active = state.setdefault("active_positions", {})
    closed = state.setdefault("closed_positions", {})
    actions: list[dict[str, Any]] = []
    settled_now = dict(settlement_actions or {})
    grouped: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = defaultdict(list)
    for event, raw in zip(built_events, raw_events):
        key = f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
        grouped[key].append((event, raw))

    for key, pairs in grouped.items():
        quotes: dict[str, dict[str, Any]] = {}
        for _, raw in pairs:
            quotes.update(_quote_index(raw))
        selected_pairs = [
            pair for pair in pairs
            if pair[0].get("single_monetary_shadow_selection") is not None
        ]
        chosen_event, chosen_raw = max(
            selected_pairs or [pairs[0]],
            key=lambda pair: (
                float(
                    (pair[0].get("single_monetary_shadow_selection") or {}).get(
                        "probability"
                    )
                    if (pair[0].get("single_monetary_shadow_selection") or {}).get(
                        "probability"
                    ) is not None else -float("inf")
                ),
                float(
                    ((pair[0].get("single_monetary_shadow_selection") or {}).get("economics") or {}).get(
                        "expected_settlement_pnl_usd"
                    )
                    if ((pair[0].get("single_monetary_shadow_selection") or {}).get("economics") or {}).get(
                        "expected_settlement_pnl_usd"
                    ) is not None else -float("inf")
                ),
            ),
        )
        chosen_event.setdefault("market_unit", chosen_raw.get("market_unit"))
        chosen_event.setdefault("bucket_rule", chosen_raw.get("bucket_rule"))
        chosen_event.setdefault("weather", chosen_raw.get("weather"))
        for event, _ in pairs:
            event["monetary_group"] = {
                "exposure_key": key,
                "input_event_count": len(pairs),
                "chosen_event_slug": chosen_event.get("event_slug"),
                "chosen_for_money": event is chosen_event,
                "conflict_status": "BROKEN" if len(pairs) > 1 else "PROVEN",
            }
        current = active.get(key)
        if current is not None:
            for field, value in _position_identity(chosen_event).items():
                current.setdefault(field, value)
        for event, _ in pairs:
            event["lifecycle_scenarios"] = None
            if current:
                old_quote = quotes.get(str(current.get("token_id") or ""))
                if old_quote:
                    event["lifecycle_scenarios"] = _position_scenarios(
                        current, old_quote, fee_rate=fee_rate,
                        decision_at=_time(
                            event.get("decision_at_utc")
                            or event.get("captured_at_utc")
                        ),
                    )
                else:
                    event["lifecycle_scenarios"] = {
                        "status": "NO_EVIDENCE", "reason": "active_token_book_missing",
                        "hold": {"status": "observed", "official_result": "NO_EVIDENCE"},
                    }
        if current is not None:
            latest_observation = _replacement_observation(
                chosen_event,
                current,
                quotes.get(str(current.get("token_id") or "")),
            )
            current["latest_replacement_evidence"] = latest_observation
            current["latest_exit_evidence"] = deepcopy(
                latest_observation.get("incumbent_exit") or {}
            )
            fresh_exit = _fresh_executable_exit_evidence(latest_observation)
            if fresh_exit is not None:
                current["latest_fresh_executable_exit_evidence"] = fresh_exit
            current["latest_market_observation_at_utc"] = (
                chosen_event.get("decision_at_utc")
                or chosen_event.get("captured_at_utc")
            )
            current["latest_market_observation_generation_id"] = (
                chosen_event.get("capture_generation_id")
            )
        if key in settled_now:
            actions.append(dict(settled_now[key]))
            continue
        if key in closed:
            actions.append({
                "exposure_key": key,
                "action": "OBSERVE_SETTLED",
                "reason": "station_date_already_officially_settled",
            })
            continue
        event = chosen_event
        selection = event.get("single_monetary_shadow_selection")
        if current is not None and (
            (current.get("entry_monetary_shadow_contract") or {}).get("status")
            != "ELIGIBLE"
        ):
            actions.append({
                "exposure_key": key,
                "action": "HOLD_QUARANTINED",
                "reason": "legacy_entry_contract_not_proven",
                "token_id": current.get("token_id"),
                "observations_retained": True,
            })
            continue
        if not selection:
            action = {
                "exposure_key": key,
                "action": "HOLD" if current is not None else "OBSERVE",
                "reason": (
                    "no_positive_executable_replacement"
                    if current is not None
                    else "no_positive_executable_selection"
                ),
                "token_id": current.get("token_id") if current is not None else None,
                "observations_retained": True,
            }
            if current is not None:
                action["replacement_observation"] = _replacement_observation(
                    event,
                    current,
                    quotes.get(str(current.get("token_id") or "")),
                )
            actions.append(action)
            continue
        selection_contract = selection.get("monetary_shadow_contract") or {}
        if selection_contract.get("status") != "ELIGIBLE":
            # Defense in depth: never trust a producer-side selection alone.
            # This also makes old/replayed payloads fail closed.
            actions.append({
                "exposure_key": key,
                "action": "HOLD" if current is not None else "OBSERVE",
                "reason": "monetary_shadow_contract_not_eligible",
                "contract_reasons": selection_contract.get("reasons") or [
                    "monetary_shadow_contract_missing"
                ],
            })
            continue
        token = str(selection.get("token_id") or "")
        economics = selection.get("economics") or {}
        if not token:
            actions.append({"exposure_key": key, "action": "NO_EVIDENCE", "reason": "selected_token_missing"})
            continue
        if current is None:
            principal = float(economics.get("allocated_stake_usd") or 0.0)
            total = principal + float(economics.get("entry_fee_usd") or 0.0)
            if float(state["cash_usd"]) < total:
                actions.append({"exposure_key": key, "action": "NO_EVIDENCE", "reason": "paper_cash_insufficient"})
                continue
            state["cash_usd"] = float(state["cash_usd"]) - total
            new_position = {
                **_position_identity(event),
                "token_id": token,
                "strategy": selection.get("strategy"),
                "strategy_horizon": selection.get("strategy_horizon"),
                "role": selection.get("role"),
                "bucket_label": selection.get("bucket_label"),
                "side": selection.get("side"),
                "shares": economics.get("shares"),
                "stake_usd": principal,
                "entry_fee_usd": economics.get("entry_fee_usd"),
                "entry_average_ask": (economics.get("fill") or {}).get("average_ask"),
                "opened_at_utc": event.get("captured_at_utc"),
                "decision_at_utc": event.get("decision_at_utc"),
                "capture_generation_id": event.get("capture_generation_id"),
                "entry_monetary_shadow_contract": deepcopy(selection_contract),
                "entry_timing_evidence": deepcopy(event.get("timing_evidence") or {}),
                "entry_weather": deepcopy(event.get("weather") or {}),
                "prior_realized_pnl_usd": 0.0,
            }
            new_position["entry_execution_receipt"] = entry_execution_receipt(
                event, new_position,
            )
            active[key] = new_position
            actions.append({"exposure_key": key, "action": "OPEN", "token_id": token, "strategy": selection.get("strategy")})
            continue
        if str(current.get("token_id")) == token:
            actions.append({
                "exposure_key": key,
                "action": "HOLD",
                "token_id": token,
                "replacement_observation": deepcopy(
                    current.get("latest_replacement_evidence") or {}
                ),
            })
            continue
        old_probability = None
        for row in event.get("joint_probability_surface", {}).get("rows", []):
            if str(row.get("bucket_label")) == str(current.get("bucket_label")):
                old_probability = float(row.get("probability") or 0.0)
                if str(current.get("side")) == "NO":
                    old_probability = 1.0 - old_probability
                break
        try:
            new_probability = float(selection.get("probability"))
        except (TypeError, ValueError):
            new_probability = None
        if old_probability is None or new_probability is None:
            actions.append({
                "exposure_key": key,
                "action": "REPLACEMENT_NO_EVIDENCE",
                "reason": "replacement_weather_probability_missing",
                "old_weather_probability": old_probability,
                "new_weather_probability": new_probability,
                "observations_retained": True,
            })
            continue
        # Degree choice is meteorological.  A cheap ask may improve the
        # economics of an already better-supported degree, but it must never
        # rotate money out of the more likely physical outcome merely because
        # the alternative buys many nominal shares.
        if new_probability <= old_probability:
            actions.append({
                "exposure_key": key,
                "action": "HOLD",
                "reason": "replacement_target_not_more_weather_supported",
                "old_weather_probability": round(old_probability, 8),
                "new_weather_probability": round(new_probability, 8),
                "observations_retained": True,
            })
            continue
        old_quote = quotes.get(str(current.get("token_id") or ""))
        if not old_quote:
            actions.append({
                "exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE",
                "reason": "active_token_book_missing",
                "replacement_economics": {"old_bid": None, "exit_status": "NO_EVIDENCE"},
            })
            continue
        # Entry, replacement and exit evidence share one freshness clock: the
        # actual decision time.  Using the board generation time here could
        # make an old quote look fresh merely because it was loaded recently.
        decision_at = _time(
            event.get("decision_at_utc") or event.get("captured_at_utc")
        )
        freshness = quote_freshness(old_quote, capture_at=decision_at)
        sold = sell_to_bids(old_quote, float(current.get("shares") or 0.0))
        if freshness["status"] != "fresh" or not sold["fully_filled"]:
            reason = freshness["status"] if freshness["status"] != "fresh" else "missing_or_insufficient_exit_bid"
            actions.append({
                "exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE", "reason": reason,
                "replacement_economics": {
                    "old_best_bid": old_quote.get("best_bid"),
                    "old_bid_depth_usd": old_quote.get("bid_depth_usd"),
                    "old_spread": old_quote.get("spread"),
                    "old_quote_freshness": freshness,
                    "exit_status": "NO_EVIDENCE",
                },
            })
            continue
        hold_expected = old_probability * float(current.get("shares") or 0.0)
        exit_fee = taker_fee(float(current.get("shares") or 0.0), float(sold.get("average_bid") or 0.0), fee_rate)
        sale_net = float(sold["proceeds_usd"]) - exit_fee
        new_principal = float(economics.get("allocated_stake_usd") or 0.0)
        new_expected_payout = (
            float(selection.get("probability") or 0.0) * float(economics.get("shares") or 0.0)
        )
        switch_terminal = sale_net - new_principal - float(economics.get("entry_fee_usd") or 0.0) + new_expected_payout
        switch_increment = (
            switch_terminal - hold_expected
            if hold_expected is not None else None
        )
        if switch_terminal <= hold_expected:
            actions.append({
                "exposure_key": key, "action": "HOLD", "reason": "switch_does_not_cover_real_exit_and_entry_cost",
                "hold_expected_value_usd": hold_expected,
                "switch_expected_terminal_value_usd": round(switch_terminal, 8),
                "switch_expected_increment_usd": (
                    round(switch_increment, 8) if switch_increment is not None else None
                ),
            })
            continue
        total_needed = new_principal + float(economics.get("entry_fee_usd") or 0.0)
        if float(state["cash_usd"]) + sale_net < total_needed:
            actions.append({"exposure_key": key, "action": "REPLACEMENT_NO_EVIDENCE", "reason": "paper_cash_insufficient_after_sale"})
            continue
        old_entry_cost = (
            float(current.get("stake_usd") or 0.0)
            + float(current.get("entry_fee_usd") or 0.0)
        )
        replacement_realized = sale_net - old_entry_cost
        replacement_history = deepcopy(current.get("replacement_history") or [])
        replacement_payload = {
            "exposure_key": key,
            "sold_token_id": current.get("token_id"),
            "bought_token_id": token,
            "sold_bucket_label": current.get("bucket_label"),
            "bought_bucket_label": selection.get("bucket_label"),
            "side": current.get("side"),
            "closed_at_utc": event.get("decision_at_utc") or event.get("captured_at_utc"),
            "capture_generation_id": event.get("capture_generation_id"),
            "replacement_realized_pnl_usd": round(replacement_realized, 8),
            "replacement_economics": {
                "old_shares": current.get("shares"),
                "old_average_bid": sold.get("average_bid"),
                "old_bid_depth_usd": old_quote.get("bid_depth_usd"),
                "old_spread": old_quote.get("spread"),
                "old_quote_freshness": freshness,
                "exit_fee_usd": round(exit_fee, 8),
                "sale_net_usd": round(sale_net, 8),
                "old_entry_cost_usd": round(old_entry_cost, 8),
                "new_average_ask": (economics.get("fill") or {}).get("average_ask"),
                "new_ask_depth_usd": (selection.get("quote") or {}).get("ask_depth_usd"),
                "new_spread": (selection.get("quote") or {}).get("spread"),
                "new_entry_fee_usd": economics.get("entry_fee_usd"),
                "new_principal_usd": round(new_principal, 8),
                "old_weather_probability": round(old_probability, 8),
                "new_weather_probability": round(new_probability, 8),
                "hold_expected_value_usd": hold_expected,
                "switch_expected_terminal_value_usd": round(switch_terminal, 8),
            },
        }
        replacement_payload["replacement_id"] = hashlib.sha256(
            _canonical(replacement_payload).encode("utf-8")
        ).hexdigest()
        replacement_history.append(replacement_payload)
        state["cash_usd"] = float(state["cash_usd"]) + sale_net - total_needed
        state["realized_pnl_usd"] = (
            float(state.get("realized_pnl_usd") or 0.0) + replacement_realized
        )
        new_position = {
            **_position_identity(event),
            "token_id": token, "strategy": selection.get("strategy"),
            "strategy_horizon": selection.get("strategy_horizon"),
            "role": selection.get("role"), "bucket_label": selection.get("bucket_label"),
            "side": selection.get("side"), "shares": economics.get("shares"),
            "stake_usd": new_principal, "entry_fee_usd": economics.get("entry_fee_usd"),
            "entry_average_ask": (economics.get("fill") or {}).get("average_ask"),
            "opened_at_utc": event.get("captured_at_utc"),
            "decision_at_utc": event.get("decision_at_utc"),
            "capture_generation_id": event.get("capture_generation_id"),
            "entry_monetary_shadow_contract": deepcopy(selection_contract),
            "entry_timing_evidence": deepcopy(event.get("timing_evidence") or {}),
            "entry_weather": deepcopy(event.get("weather") or {}),
            "replaced_token_id": current.get("token_id"),
            "prior_realized_pnl_usd": round(
                float(current.get("prior_realized_pnl_usd") or 0.0)
                + replacement_realized,
                8,
            ),
            "replacement_history": replacement_history,
        }
        new_position["entry_execution_receipt"] = entry_execution_receipt(
            event, new_position,
        )
        active[key] = new_position
        actions.append({
            "exposure_key": key, "action": "REPLACE", "sold_token_id": current.get("token_id"),
            "bought_token_id": token, "sale_net_usd": round(sale_net, 8),
            "replacement_realized_pnl_usd": round(replacement_realized, 8),
            "old_weather_probability": round(old_probability, 8),
            "new_weather_probability": round(new_probability, 8),
            "switch_expected_terminal_value_usd": round(switch_terminal, 8),
            "switch_expected_increment_usd": round(float(switch_increment), 8),
            "replacement_id": replacement_payload["replacement_id"],
            "replacement_economics": replacement_payload["replacement_economics"],
        })
    for action in actions:
        if action.get("action") not in {
            "HOLD", "HOLD_QUARANTINED", "REPLACEMENT_NO_EVIDENCE",
        }:
            continue
        position = active.get(str(action.get("exposure_key") or ""))
        if not isinstance(position, Mapping):
            continue
        observation = position.get("latest_replacement_evidence")
        if isinstance(observation, Mapping):
            action.setdefault("replacement_observation", deepcopy(observation))
    action_keys = {str(action.get("exposure_key") or "") for action in actions}
    for key, action in settled_now.items():
        if key not in action_keys:
            actions.append(dict(action))
    state["cash_usd"] = round(float(state["cash_usd"]), 10)
    state["realized_pnl_usd"] = round(float(state["realized_pnl_usd"]), 10)
    return actions


def _active_position_weather_alignment(
    event: Mapping[str, Any] | None,
    position: Mapping[str, Any],
) -> dict[str, Any]:
    """Expose adverse post-entry weather facts without mutating the position.

    The monetary entry passport proves what was known at entry.  It must not
    make a currently active position look green after a newer station-day
    maximum reaches (NO) or passes (YES) the held exact bucket.  Open-day
    operational evidence remains provisional and therefore yields
    ``NO_EVIDENCE``; a finalized official contradiction is ``BROKEN`` because
    the position should already have been settled or quarantined.
    """

    key = f"{position.get('settlement_station') or position.get('icao') or ''}|{position.get('market_date') or ''}"
    if not isinstance(event, Mapping):
        return {
            "key": key, "status": "NO_EVIDENCE",
            "reason": "active_position_current_event_missing",
        }
    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    station = str(
        position.get("settlement_station")
        or position.get("icao")
        or event.get("icao")
        or ""
    ).upper()
    raw_operational_value = (
        weather.get("hko_running_daily_max_c")
        if station == "HKO"
        else weather.get("operational_running_daily_max_c")
    )
    if raw_operational_value is None:
        raw_operational_value = weather.get("running_daily_max_c")
    operational_value_c = _finite_number(raw_operational_value)
    official_history_value_c = _finite_number(
        weather.get("official_history_running_daily_max_c")
    )
    official_final_value_c = _finite_number(
        weather.get("hko_final_daily_max_c")
        if station == "HKO"
        else weather.get("official_final_c")
    )
    retained = (
        weather.get("same_station_aviation_high_water")
        if isinstance(
            weather.get("same_station_aviation_high_water"), Mapping
        ) else {}
    )
    retained_value_c = _finite_number(retained.get("running_daily_max_c"))
    retained_same_station = bool(
        station != "HKO"
        and retained.get("status") == "PROVEN"
        and str(retained.get("station") or "").upper() == station
        and str(retained.get("local_date") or "")
        == str(position.get("market_date") or event.get("local_date") or "")
        and retained_value_c is not None
    )
    finalized = weather.get("official_history_finalized") is True
    provisional_sources = [
        ("operational_station_day_running_max", operational_value_c),
        (
            "settlement_station_official_history_running_max",
            official_history_value_c,
        ),
        (
            "same_station_aviation_high_water",
            retained_value_c if retained_same_station else None,
        ),
    ]
    available_provisional_sources = [
        (name, value) for name, value in provisional_sources
        if value is not None
    ]
    finalized_value_c = (
        official_final_value_c
        if official_final_value_c is not None
        else official_history_value_c
        if finalized else None
    )
    if finalized_value_c is not None:
        value_c = finalized_value_c
        value_source = "settlement_station_official_final"
    elif available_provisional_sources:
        # A station-day maximum cannot decrease.  Until the official final is
        # published, the strongest causally available same-station maximum is
        # the honest adverse fact for an open position.
        value_source, value_c = max(
            available_provisional_sources,
            key=lambda item: float(item[1]),
        )
    else:
        return {
            "key": key, "status": "NO_EVIDENCE",
            "reason": "active_position_operational_running_max_missing",
        }
    source_values = [
        float(value) for _, value in available_provisional_sources
    ]
    source_conflict = bool(
        len(source_values) >= 2
        and max(source_values) - min(source_values) >= 0.5
    )

    unit = str(position.get("market_temperature_unit") or event.get("market_unit") or "C").upper()
    value_market = value_c * 9.0 / 5.0 + 32.0 if unit == "F" else value_c
    label = (
        str(position.get("bucket_label") or "").strip()
        .replace("°F", "").replace("°C", "")
    )
    rule = str(position.get("bucket_rule") or event.get("bucket_rule") or "")
    relation: str | None = None
    try:
        if unit == "F" and "-" in label:
            low_text, high_text = label.split("-", 1)
            low, high = float(low_text), float(high_text)
            rounded = math.floor(value_market + 0.5)
            relation = "below" if rounded < low else "above" if rounded > high else "contains"
        else:
            bucket = float(label)
            if rule == "one_decimal_floor":
                observed = math.floor(value_market)
                target = math.floor(bucket)
            else:
                observed = math.floor(value_market + 0.5)
                target = math.floor(bucket + 0.5)
            relation = "below" if observed < target else "above" if observed > target else "contains"
    except (TypeError, ValueError):
        return {
            "key": key, "status": "NO_EVIDENCE",
            "reason": "active_position_bucket_not_numeric",
            "bucket_label": position.get("bucket_label"),
        }

    side = str(position.get("side") or "").upper()
    if side not in {"YES", "NO"}:
        return {
            "key": key, "status": "NO_EVIDENCE",
            "reason": "active_position_side_unknown",
            "side": side or None,
        }
    adverse = (side == "NO" and relation == "contains") or (
        side == "YES" and (
            relation == "above"
            or (finalized_value_c is not None and relation == "below")
        )
    )
    if adverse:
        finalized_contradiction = bool(finalized and finalized_value_c is not None)
        exchange_settlement_pending = bool(
            weather.get("official_market_settlement_pending") is True
        )
        return {
            "key": key,
            "status": (
                "NO_EVIDENCE"
                if finalized_contradiction and exchange_settlement_pending
                else "BROKEN" if finalized_contradiction else "NO_EVIDENCE"
            ),
            "reason": (
                "finalized_station_day_adverse_exchange_settlement_pending"
                if finalized_contradiction and exchange_settlement_pending else
                "finalized_station_day_contradicts_active_position"
                if finalized_contradiction else
                "same_station_aviation_high_water_adverse_to_active_position"
                if value_source == "same_station_aviation_high_water" else
                "settlement_station_official_history_adverse_to_active_position"
                if value_source
                == "settlement_station_official_history_running_max" else
                "operational_station_day_adverse_to_active_position"
            ),
            "side": side,
            "bucket_label": position.get("bucket_label"),
            "operational_running_daily_max_c": value_c,
            "raw_operational_running_daily_max_c": operational_value_c,
            "official_history_running_daily_max_c": (
                official_history_value_c
            ),
            "official_final_c": official_final_value_c,
            "same_station_aviation_high_water_c": (
                retained_value_c if retained_same_station else None
            ),
            "effective_running_daily_max_source": value_source,
            "same_station_source_conflict": source_conflict,
            "aviation_source_regression_detected": bool(
                retained_same_station
                and retained.get("latest_source_regression_detected") is True
            ),
            "aviation_historical_source_regression_detected": bool(
                retained_same_station
                and retained.get("source_regression_detected") is True
            ),
            "operational_bucket_relation": relation,
            "official_history_finalized": finalized,
            "official_market_settlement_pending": exchange_settlement_pending,
            "source_status": weather.get("source_status"),
        }
    if source_conflict or (
        retained_same_station
        and retained.get("latest_source_regression_detected") is True
    ):
        return {
            "key": key,
            "status": "NO_EVIDENCE",
            "reason": (
                "same_station_aviation_running_max_regression_retained"
                if retained.get("latest_source_regression_detected") is True else
                "same_station_running_max_sources_disagree"
            ),
            "side": side,
            "bucket_label": position.get("bucket_label"),
            "operational_running_daily_max_c": value_c,
            "raw_operational_running_daily_max_c": operational_value_c,
            "official_history_running_daily_max_c": (
                official_history_value_c
            ),
            "official_final_c": official_final_value_c,
            "same_station_aviation_high_water_c": retained_value_c,
            "effective_running_daily_max_source": value_source,
            "same_station_source_conflict": source_conflict,
            "aviation_source_regression_detected": bool(
                retained.get("latest_source_regression_detected") is True
            ),
            "aviation_historical_source_regression_detected": bool(
                retained.get("source_regression_detected") is True
            ),
            "operational_bucket_relation": relation,
            "official_history_finalized": finalized,
            "source_status": weather.get("source_status"),
        }
    return {
        "key": key,
        "status": "PROVEN",
        "reason": "current_operational_max_does_not_contradict_active_position",
        "side": side,
        "bucket_label": position.get("bucket_label"),
        "operational_running_daily_max_c": value_c,
        "raw_operational_running_daily_max_c": operational_value_c,
        "official_history_running_daily_max_c": official_history_value_c,
        "official_final_c": official_final_value_c,
        "same_station_aviation_high_water_c": (
            retained_value_c if retained_same_station else None
        ),
        "effective_running_daily_max_source": value_source,
        "same_station_source_conflict": source_conflict,
        "operational_bucket_relation": relation,
        "official_history_finalized": finalized,
        "source_status": weather.get("source_status"),
    }


def build_health(payload: Mapping[str, Any], state: Mapping[str, Any]) -> dict[str, Any]:
    events = payload.get("events") or []
    invariants: list[dict[str, Any]] = []
    def add(name: str, status: str, reason: str) -> None:
        invariants.append({"invariant": name, "status": status, "reason": reason})
    generation = payload.get("capture_generation_id")
    add("atomic_capture_generation", "PROVEN" if generation else "BROKEN", "one board generation present" if generation else "capture_generation_id missing")
    broken_mass = [
        e.get("icao") for e in events
        if (e.get("joint_probability_surface") or {}).get("status") == "available"
        and abs(float((e.get("joint_probability_surface") or {}).get("total_probability_mass") or 0.0) - 1.0) > 1e-6
    ]
    missing_surface = [
        e.get("icao") for e in events
        if (e.get("joint_probability_surface") or {}).get("status") != "available"
    ]
    if broken_mass:
        add("mutually_exclusive_probability_mass", "BROKEN", f"bad mass: {broken_mass}")
    elif missing_surface:
        add(
            "mutually_exclusive_probability_mass", "NO_EVIDENCE",
            f"surface unavailable: {missing_surface}",
        )
    else:
        add("mutually_exclusive_probability_mass", "PROVEN", "all surfaces sum to one")
    probability_formula_version = str(
        payload.get("source_probability_formula_version") or ""
    )
    def safely_unapplied_calibration_fallback(event: Mapping[str, Any]) -> bool:
        model = event.get("model") or {}
        compatibility = model.get("calibration_compatibility") or {}
        forecast_mean = model.get("forecast_mean_c")
        applied_mean = model.get("mean_true_tmax_c")
        return (
            probability_formula_version in {
                "market_interval_run_aligned_normal_v2",
                "market_interval_exact_run_calibrated_normal_v3",
            }
            and compatibility.get("status") == "BROKEN"
            and model.get("calibration_method") == "fallback"
            and int(model.get("calibration_sample_size") or 0) == 0
            and isinstance(forecast_mean, (int, float))
            and isinstance(applied_mean, (int, float))
            # The atomic passport stores the ensemble mean at four decimals
            # and the applied true-Tmax center at three.  This tolerance only
            # accepts that serialization rounding; it cannot hide a degree
            # bias or any material calibration adjustment.
            and abs(float(applied_mean) - float(forecast_mean)) <= 0.001
        )

    safely_unapplied_calibration = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in events
        if safely_unapplied_calibration_fallback(event)
    ]
    safely_unapplied_calibration_set = set(safely_unapplied_calibration)
    incompatible_calibration = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in events
        if ((event.get("model") or {}).get("calibration_compatibility") or {}).get(
            "status"
        ) == "BROKEN"
        and f"{event.get('icao')}|{event.get('local_date')}"
        not in safely_unapplied_calibration_set
    ]
    unproven_calibration = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in events
        if ((event.get("model") or {}).get("calibration_compatibility") or {}).get(
            "status"
        ) != "PROVEN"
        and f"{event.get('icao')}|{event.get('local_date')}"
        not in safely_unapplied_calibration_set
    ]
    add(
        "station_specific_calibration_compatibility",
        "BROKEN" if incompatible_calibration else
        "NO_EVIDENCE" if unproven_calibration else "PROVEN",
        f"incompatible calibration provenance: {incompatible_calibration}"
        if incompatible_calibration else
        f"calibration provenance missing: {unproven_calibration}"
        if unproven_calibration else
        (
            "every applied calibration matches the forecast ensemble/run horizon; "
            f"incompatible calibration safely unapplied via v2 fallback: "
            f"{safely_unapplied_calibration}"
        )
        if safely_unapplied_calibration else
        "every applied calibration matches a model in the forecast ensemble",
    )
    missing_strategies = [e.get("icao") for e in events if set((e.get("strategy_observations") or {}).keys()) != set(STRATEGIES)]
    add("six_strategy_observers", "PROVEN" if not missing_strategies else "BROKEN", "all observers retained" if not missing_strategies else f"missing observers: {missing_strategies}")
    invalid_money = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in events
        if event.get("single_monetary_shadow_selection") is not None
        and (
            ((event.get("single_monetary_shadow_selection") or {}).get(
                "monetary_shadow_contract"
            ) or {}).get("status") != "ELIGIBLE"
        )
    ]
    add(
        "advisory_observation_cannot_move_shadow_money",
        "BROKEN" if invalid_money else "PROVEN",
        f"ineligible monetary selections: {invalid_money}"
        if invalid_money else "every monetary selection passed the causal money contract",
    )
    unproven_transition_money = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in events
        if (
            (event.get("single_monetary_shadow_selection") or {}).get("strategy")
            in TRANSITION_STRATEGIES
            and not transition_exit_policy_proven(
                ((event.get("single_monetary_shadow_selection") or {}).get(
                    "monetary_shadow_contract"
                ) or {}).get("transition_exit_policy")
            )
        )
    ]
    unproven_transition_positions = [
        str(key)
        for key, position in (state.get("active_positions") or {}).items()
        if (
            position.get("strategy") in TRANSITION_STRATEGIES
            and not transition_exit_policy_proven(
                (position.get("entry_monetary_shadow_contract") or {}).get(
                    "transition_exit_policy"
                )
            )
        )
    ]
    transition_horizon_violations = sorted(set([
        *unproven_transition_money, *unproven_transition_positions,
    ]))
    add(
        "transition_signal_not_used_as_terminal_settlement_edge",
        "BROKEN" if transition_horizon_violations else "PROVEN",
        f"transition money lacks causal exit policy={transition_horizon_violations}"
        if transition_horizon_violations else
        "transition observations retained; money requires a proven causal exit policy",
    )
    input_counts = Counter(
        f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"
        for event in events
    )
    duplicate_inputs = {
        key: count for key, count in input_counts.items() if count > 1
    }
    add(
        "duplicate_station_date_input",
        "BROKEN" if duplicate_inputs else "PROVEN",
        f"conflicting inputs: {duplicate_inputs}" if duplicate_inputs else "one input event per station/date",
    )
    action_counts = Counter(
        str(action.get("exposure_key") or "")
        for action in payload.get("portfolio_actions") or []
    )
    duplicate_actions = {
        key: count for key, count in action_counts.items() if key and count > 1
    }
    missing_action_keys = sorted(set(input_counts) - set(action_counts))
    settlement_only_keys = {
        str(action.get("exposure_key") or "")
        for action in payload.get("portfolio_actions") or []
        if action.get("action") == "SETTLE_OFFICIAL"
    }
    unknown_action_keys = sorted(set(action_counts) - set(input_counts) - settlement_only_keys)
    active_keys = list((state.get("active_positions") or {}).keys())
    malformed_active = [key for key in active_keys if str(key).count("|") != 1]
    one_position_ok = (
        not duplicate_actions and not malformed_active
        and not missing_action_keys and not unknown_action_keys
    )
    add(
        "one_monetary_action_per_station_date_generation",
        "PROVEN" if one_position_ok else "BROKEN",
        "one grouped action and one active slot per station/date"
        if one_position_ok else
        f"duplicate_actions={duplicate_actions}; malformed_active={malformed_active}; "
        f"missing_actions={missing_action_keys}; unknown_actions={unknown_action_keys}",
    )
    input_key_set = set(input_counts)
    active_without_current_board = sorted(set(active_keys) - input_key_set)
    active_with_current_board = sorted(set(active_keys) & input_key_set)
    add(
        "active_position_current_board_evidence",
        "NO_EVIDENCE" if active_without_current_board else
        "PROVEN" if active_keys else "NO_EVIDENCE",
        f"active positions without a current atomic board={active_without_current_board}; "
        "positions remain open for official settlement and no bid is inferred"
        if active_without_current_board else
        f"current atomic board present for active positions={active_with_current_board}"
        if active_keys else "no active positions",
    )
    lifecycle_by_key = {
        f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}":
        event.get("lifecycle_scenarios")
        for event in payload.get("events") or []
        if isinstance(event.get("lifecycle_scenarios"), Mapping)
    }
    active_without_executable_exit = sorted(
        key for key in active_keys
        if (
            not isinstance(lifecycle_by_key.get(str(key)), Mapping)
            or (lifecycle_by_key[str(key)].get("quick_exit") or {}).get("status")
            != "executable"
        )
    )
    add(
        "active_position_executable_exit_evidence",
        "NO_EVIDENCE" if active_without_executable_exit else
        "PROVEN" if active_keys else "NO_EVIDENCE",
        f"active positions without a fresh fully executable exit="
        f"{active_without_executable_exit}; no bid or freshness is inferred"
        if active_without_executable_exit else
        f"fresh fully executable exit present for active positions={active_keys}"
        if active_keys else "no active positions",
    )
    invalid_historical_fresh_exit = sorted(
        str(key) for key, position in (state.get("active_positions") or {}).items()
        if position.get("latest_fresh_executable_exit_evidence") is not None
        and not _fresh_executable_exit_evidence_valid(
            position.get("latest_fresh_executable_exit_evidence")
        )
    )
    active_without_historical_fresh_exit = sorted(
        str(key) for key, position in (state.get("active_positions") or {}).items()
        if position.get("latest_fresh_executable_exit_evidence") is None
    )
    add(
        "active_position_historical_fresh_exit_evidence",
        "BROKEN" if invalid_historical_fresh_exit else
        "NO_EVIDENCE" if active_without_historical_fresh_exit else
        "PROVEN" if active_keys else "NO_EVIDENCE",
        f"invalid retained fresh exit evidence={invalid_historical_fresh_exit}"
        if invalid_historical_fresh_exit else
        f"active positions without a historical fresh executable exit="
        f"{active_without_historical_fresh_exit}; current execution is not inferred"
        if active_without_historical_fresh_exit else
        "historical fresh executable exits retained observation-only for all active "
        f"positions={active_keys}; decision_influence=false"
        if active_keys else "no active positions",
    )
    current_events: dict[str, Mapping[str, Any]] = {}
    for event in events:
        if not isinstance(event, Mapping):
            continue
        weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
        local_date = str(event.get("local_date") or "")
        stations = {
            str(event.get("icao") or "").upper(),
            str(weather.get("settlement_station") or "").upper(),
            str(weather.get("market_station") or "").upper(),
        }
        for station in stations - {""}:
            current_events[f"{station}|{local_date}"] = event
    active_weather_alignment: list[dict[str, Any]] = []
    active_official_weather = (
        payload.get("active_position_official_weather")
        if isinstance(payload.get("active_position_official_weather"), Mapping)
        else {}
    )
    for key, position in (state.get("active_positions") or {}).items():
        if not isinstance(position, Mapping):
            continue
        station = str(
            position.get("settlement_station") or position.get("icao") or ""
        ).upper()
        market_date = str(position.get("market_date") or "")
        current_event = current_events.get(str(key)) or current_events.get(
            f"{station}|{market_date}"
        )
        observation = active_official_weather.get(str(key))
        if (
            isinstance(observation, Mapping)
            and observation.get("official_final_c") is not None
        ):
            # An active-token exit-only row can remain on the current board
            # after its station day rolls over.  Preserve every operational
            # observation from that row, but let the exact station/date
            # official closeout passport supply the authoritative final.  The
            # atomic input is copied so health reporting cannot mutate the
            # decision or observation passport.
            current_event = deepcopy(current_event) if isinstance(
                current_event, Mapping
            ) else {
                "icao": station,
                "local_date": market_date,
                "market_unit": position.get("market_temperature_unit"),
                "bucket_rule": position.get("bucket_rule"),
            }
            merged_weather = (
                deepcopy(current_event.get("weather"))
                if isinstance(current_event.get("weather"), Mapping)
                else {}
            )
            merged_weather.update({
                "settlement_station": station,
                "official_final_c": observation.get("official_final_c"),
                "official_history_finalized": True,
                "official_market_settlement_pending": observation.get(
                    "official_market_settlement_pending"
                ) is True,
                "official_weather_source_status": observation.get(
                    "source_status"
                ),
            })
            if station == "HKO":
                merged_weather["hko_final_daily_max_c"] = observation.get(
                    "official_final_c"
                )
            current_event["weather"] = merged_weather
        active_weather_alignment.append(
            _active_position_weather_alignment(current_event, position)
        )
    broken_weather_alignment = [
        row for row in active_weather_alignment if row["status"] == "BROKEN"
    ]
    uncertain_weather_alignment = [
        row for row in active_weather_alignment if row["status"] == "NO_EVIDENCE"
    ]
    add(
        "active_position_current_weather_alignment",
        "BROKEN" if broken_weather_alignment else
        "NO_EVIDENCE" if uncertain_weather_alignment else
        "PROVEN",
        f"finalized contradictions={broken_weather_alignment}"
        if broken_weather_alignment else
        f"provisional adverse or missing current weather={uncertain_weather_alignment}"
        if uncertain_weather_alignment else
        f"current operational weather aligned={active_weather_alignment}"
        if active_weather_alignment else "no active positions",
    )
    invalid_weather_replacements = [
        str(action.get("exposure_key") or "unknown")
        for action in payload.get("portfolio_actions") or []
        if action.get("action") == "REPLACE"
        and (
            action.get("old_weather_probability") is None
            or action.get("new_weather_probability") is None
            or float(action["new_weather_probability"])
            <= float(action["old_weather_probability"])
        )
    ]
    add(
        "replacement_degree_weather_priority",
        "BROKEN" if invalid_weather_replacements else "PROVEN",
        f"replacement violated weather-first degree choice: {invalid_weather_replacements}"
        if invalid_weather_replacements else
        "replacement target must be more weather-supported before economics",
    )
    replacement_actions = [
        action for action in payload.get("portfolio_actions") or []
        if action.get("action") == "REPLACE"
    ]
    replacement_freshness_violations = [
        str(action.get("exposure_key") or "unknown")
        for action in replacement_actions
        if (
            (action.get("replacement_economics") or {})
            .get("old_quote_freshness", {})
            .get("status") != "fresh"
        )
    ]
    add(
        "replacement_exit_quote_freshness",
        "BROKEN" if replacement_freshness_violations else
        "PROVEN" if replacement_actions else "NO_EVIDENCE",
        f"replacement used non-fresh incumbent bid={replacement_freshness_violations}"
        if replacement_freshness_violations else
        f"fresh incumbent exit bid proven for replacements={len(replacement_actions)}"
        if replacement_actions else "no replacement occurred in this generation",
    )
    held_without_replacement = [
        action for action in payload.get("portfolio_actions") or []
        if action.get("action") == "HOLD"
        and action.get("reason") == "no_positive_executable_replacement"
    ]
    missing_replacement_observation = [
        str(action.get("exposure_key") or "unknown")
        for action in held_without_replacement
        if not isinstance(action.get("replacement_observation"), Mapping)
    ]
    invalid_replacement_observation = [
        str(action.get("exposure_key") or "unknown")
        for action in held_without_replacement
        if isinstance(action.get("replacement_observation"), Mapping)
        and not _replacement_observation_valid(
            action.get("replacement_observation")
        )
    ]
    add(
        "active_replacement_observation_passport",
        "BROKEN" if invalid_replacement_observation else
        "NO_EVIDENCE" if missing_replacement_observation else
        "PROVEN" if held_without_replacement else "NO_EVIDENCE",
        f"invalid replacement passport={invalid_replacement_observation}"
        if invalid_replacement_observation else
        f"missing replacement passport={missing_replacement_observation}"
        if missing_replacement_observation else
        f"incumbent bid and candidate reasons retained for holds={len(held_without_replacement)}"
        if held_without_replacement else
        "no active hold required a replacement assessment",
    )
    lifecycle_with_freshness = [
        event for event in payload.get("events") or []
        if isinstance(event.get("lifecycle_scenarios"), Mapping)
        and isinstance(
            (event.get("lifecycle_scenarios") or {}).get("quote_freshness"),
            Mapping,
        )
    ]
    stale_lifecycle_violations: list[str] = []
    for event in lifecycle_with_freshness:
        scenarios = event.get("lifecycle_scenarios") or {}
        if (scenarios.get("quote_freshness") or {}).get("status") == "fresh":
            continue
        if any(
            (scenarios.get(name) or {}).get("status") == "executable"
            for name in ("quick_exit", "stake_recovery", "partial_25_percent")
        ):
            stale_lifecycle_violations.append(
                f"{event.get('icao')}|{event.get('local_date')}"
            )
    add(
        "position_exit_quote_freshness",
        "BROKEN" if stale_lifecycle_violations else
        "PROVEN" if lifecycle_with_freshness else "NO_EVIDENCE",
        f"non-fresh bid marked executable={stale_lifecycle_violations}"
        if stale_lifecycle_violations else
        f"exit scenarios respect decision-time freshness={len(lifecycle_with_freshness)}"
        if lifecycle_with_freshness else
        "no active position has a current quote in this generation",
    )
    active_contract_missing = [
        str(key) for key, position in (state.get("active_positions") or {}).items()
        if (
            (position.get("entry_monetary_shadow_contract") or {}).get("status")
            != "ELIGIBLE"
            or (position.get("entry_monetary_shadow_contract") or {}).get(
                "contract_version"
            ) != MONEY_CONTRACT_VERSION
        )
    ]
    add(
        "active_position_entry_contract",
        "NO_EVIDENCE" if active_contract_missing else
        "PROVEN" if state.get("active_positions") else "NO_EVIDENCE",
        f"legacy positions quarantined={active_contract_missing}"
        if active_contract_missing else
        "all active entries carry an eligible causal money contract"
        if state.get("active_positions") else "no active positions",
    )
    current_positions = {
        **(state.get("closed_positions") or {}),
        **(state.get("active_positions") or {}),
    }
    invalid_entry_receipts: list[str] = []
    no_evidence_entry_receipts: list[str] = []
    for key, position in current_positions.items():
        receipt = position.get("entry_execution_receipt") or {}
        if not receipt:
            no_evidence_entry_receipts.append(str(key))
            continue
        material = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
        valid_hash = receipt.get("receipt_sha256") == hashlib.sha256(
            _canonical(material).encode()
        ).hexdigest()
        quote = receipt.get("quote") or {}
        fill = receipt.get("fill") or {}
        structurally_valid = bool(
            receipt.get("version") == ENTRY_EXECUTION_RECEIPT_VERSION
            and valid_hash
            and receipt.get("token_id") == position.get("token_id")
            and receipt.get("capture_generation_id")
            == position.get("capture_generation_id")
            and quote.get("best_ask") is not None
            and quote.get("ask_depth_usd") is not None
            and "best_bid" in quote
            and "spread" in quote
            and fill.get("fully_filled") is True
            and fill.get("average_ask") is not None
            and (receipt.get("freshness") or {}).get("status") == "fresh"
            and receipt.get("entry_fee_usd") is not None
        )
        if not structurally_valid:
            invalid_entry_receipts.append(str(key))
        elif receipt.get("status") != "PROVEN":
            no_evidence_entry_receipts.append(str(key))
    add(
        "position_entry_execution_receipts",
        "BROKEN" if invalid_entry_receipts else
        "NO_EVIDENCE" if no_evidence_entry_receipts else
        "PROVEN" if current_positions else "NO_EVIDENCE",
        f"invalid entry receipts={invalid_entry_receipts}"
        if invalid_entry_receipts else
        f"entry execution not proven={no_evidence_entry_receipts}"
        if no_evidence_entry_receipts else
        "each position retains fresh ask, depth, spread, fill and fee evidence"
        if current_positions else "no current monetary positions",
    )
    premature_entries = [
        str(key) for key, position in current_positions.items()
        if str((position.get("entry_timing_evidence") or {}).get("phase") or "")
        == "BEFORE_EXPECTED_WINDOW"
    ]
    early_events = [
        event for event in payload.get("events") or []
        if str((event.get("timing_evidence") or {}).get("phase") or "")
        == "BEFORE_EXPECTED_WINDOW"
    ]
    premature_event_selections = [
        f"{event.get('icao')}|{event.get('local_date')}"
        for event in early_events
        if event.get("single_monetary_shadow_selection") is not None
    ]
    premature_violations = sorted(set([
        *premature_entries, *premature_event_selections,
    ]))
    add(
        "no_money_before_expected_peak_window",
        "BROKEN" if premature_violations else
        "PROVEN" if early_events or current_positions else "NO_EVIDENCE",
        f"premature monetary entries={premature_violations}"
        if premature_violations else
        f"early observations retained without money={len(early_events)}"
        if early_events else
        "all current monetary entries started at or after the expected window"
        if current_positions else "no current monetary positions",
    )
    quarantine_epochs = state.get("quarantined_accounting_epochs") or []
    current_invalid = active_contract_missing + [
        str(key) for key, position in (state.get("closed_positions") or {}).items()
        if (
            (position.get("entry_monetary_shadow_contract") or {}).get("status")
            != "ELIGIBLE"
            or (position.get("entry_monetary_shadow_contract") or {}).get(
                "contract_version"
            ) != MONEY_CONTRACT_VERSION
        )
    ]
    if current_invalid:
        add(
            "legacy_accounting_isolated",
            "BROKEN",
            f"unproven positions remain in current accounting: {current_invalid}",
        )
    elif quarantine_epochs:
        add(
            "legacy_accounting_isolated",
            "PROVEN",
            f"{len(quarantine_epochs)} legacy epoch(s) retained outside current PnL",
        )
    else:
        add(
            "legacy_accounting_isolated",
            "NO_EVIDENCE",
            "no legacy accounting epoch encountered",
        )
    positions = {
        **(state.get("closed_positions") or {}),
        **(state.get("active_positions") or {}),
    }
    event_by_key = {_station_date_key(event): event for event in events}
    invalid_passports: list[str] = []
    no_evidence_passports: list[str] = []
    mismatched_passports: list[str] = []
    for key, position in positions.items():
        passport = position.get("entry_passport") or {}
        contract = passport.get("station_contract") or {}
        contract_material = {k: v for k, v in contract.items() if k != "contract_sha256"}
        passport_material = {k: v for k, v in passport.items() if k != "passport_sha256"}
        valid_hashes = (
            contract.get("contract_sha256") == hashlib.sha256(
                _canonical(contract_material).encode()
            ).hexdigest()
            and passport.get("passport_sha256") == hashlib.sha256(
                _canonical(passport_material).encode()
            ).hexdigest()
        )
        if passport.get("version") != POSITION_PASSPORT_VERSION or not valid_hashes:
            invalid_passports.append(str(key))
        if passport.get("status") != "PROVEN":
            no_evidence_passports.append(str(key))
        event = event_by_key.get(str(key))
        if event is not None and (
            position.get("market_temperature_unit") != event.get("market_unit")
            or position.get("bucket_rule") != event.get("bucket_rule")
            or position.get("settlement_station")
            != ((event.get("weather") or {}).get("settlement_station") or event.get("icao"))
        ):
            mismatched_passports.append(str(key))
    if invalid_passports or mismatched_passports:
        add(
            "versioned_station_market_position_passports", "BROKEN",
            f"invalid={invalid_passports}; event_mismatch={mismatched_passports}",
        )
    elif no_evidence_passports:
        add(
            "versioned_station_market_position_passports", "NO_EVIDENCE",
            f"current event unavailable for positions={no_evidence_passports}",
        )
    else:
        add(
            "versioned_station_market_position_passports",
            "PROVEN" if positions else "NO_EVIDENCE",
            f"versioned hashed passports={len(positions)}" if positions else "no positions yet",
        )
    stale_executable = []
    nonfresh_executable = []
    fabricated_bids = []
    for event in events:
        for candidate in event.get("strategy_candidates") or []:
            econ = candidate.get("economics") or {}
            if (econ.get("freshness") or {}).get("status") == "stale_quote" and econ.get("entry_status") == "executable":
                stale_executable.append(event.get("icao"))
            if (econ.get("freshness") or {}).get("status") != "fresh" and econ.get("entry_status") == "executable":
                nonfresh_executable.append(event.get("icao"))
            if candidate.get("quote", {}).get("best_bid") is None and econ.get("exit_status") == "executable":
                fabricated_bids.append(event.get("icao"))
    add("stale_over_5m_not_executable", "PROVEN" if not stale_executable else "BROKEN", "stale quotes retained but not executable" if not stale_executable else f"violations: {stale_executable}")
    add("nonfresh_quote_not_executable", "PROVEN" if not nonfresh_executable else "BROKEN", "future, missing-time and stale quotes are not executable" if not nonfresh_executable else f"violations: {nonfresh_executable}")
    add("missing_bid_not_fabricated", "PROVEN" if not fabricated_bids else "BROKEN", "missing bids remain explicit" if not fabricated_bids else f"violations: {fabricated_bids}")
    coverage = state.get("capture_coverage") or {}
    active_coverage = [
        row for row in coverage.values()
        if isinstance(row, Mapping) and _time(row.get("p10_utc")) is not None
    ]
    before_p10_proven = sum(
        (row.get("capture_before_p10") or {}).get("status") == "PROVEN"
        for row in active_coverage
    )
    add(
        "capture_started_before_p10",
        "PROVEN" if active_coverage and before_p10_proven == len(active_coverage) else "NO_EVIDENCE",
        f"proven={before_p10_proven}/{len(active_coverage)}; observations retained",
    )
    completed_windows = [
        row for row in active_coverage
        if (_time(row.get("latest_capture_utc")) and _time(row.get("p90_utc"))
            and _time(row.get("latest_capture_utc")) >= _time(row.get("p90_utc")))
    ]
    continuous = sum(
        (row.get("p10_to_p90_continuity") or {}).get("status") == "PROVEN"
        for row in completed_windows
    )
    add(
        "p10_to_p90_capture_continuity",
        "PROVEN" if completed_windows and continuous == len(completed_windows) else "NO_EVIDENCE",
        f"proven_completed_windows={continuous}/{len(completed_windows)}; max_gap={CAPTURE_GAP_TOLERANCE_SECONDS}s",
    )
    source_statuses = Counter(str(event.get("source_status") or "unknown") for event in events)
    non_active_source_statuses = {
        "future_event_pending",
        "past_event_pending_closeout",
    }
    future_pending = source_statuses.get("future_event_pending", 0)
    past_pending_closeout = source_statuses.get(
        "past_event_pending_closeout", 0
    )
    active_events = len(events) - future_pending - past_pending_closeout
    active_incomplete = active_events - source_statuses.get("complete", 0)
    add(
        "source_aligned_weather",
        "PROVEN" if active_events and active_incomplete == 0 else "NO_EVIDENCE",
        f"active_complete={source_statuses.get('complete', 0)}/{active_events}; "
        f"future_event_pending={future_pending}; "
        f"past_event_pending_closeout={past_pending_closeout}; "
        f"statuses={dict(sorted(source_statuses.items()))}",
    )
    retained_aviation_rows = [
        (
            f"{event.get('icao')}|{event.get('local_date')}",
            (event.get("weather") or {}).get(
                "same_station_aviation_high_water"
            ) or {},
        )
        for event in events
        if isinstance(event.get("weather"), Mapping)
        and isinstance(
            (event.get("weather") or {}).get(
                "same_station_aviation_high_water"
            ),
            Mapping,
        )
    ]
    aviation_retention_broken = [
        key for key, evidence in retained_aviation_rows
        if (
            _finite_number(evidence.get("running_daily_max_c")) is None
            or (
                _finite_number(
                    evidence.get("latest_reported_running_daily_max_c")
                ) is not None
                and float(evidence["running_daily_max_c"])
                < float(evidence["latest_reported_running_daily_max_c"])
                - 1e-9
            )
        )
    ]
    aviation_source_regressions = [
        key for key, evidence in retained_aviation_rows
        if evidence.get("latest_source_regression_detected") is True
    ]
    aviation_historical_source_regressions = [
        key for key, evidence in retained_aviation_rows
        if evidence.get("source_regression_detected") is True
    ]
    add(
        "same_station_aviation_running_max_retention",
        "BROKEN" if aviation_retention_broken else
        "NO_EVIDENCE" if aviation_source_regressions else
        "PROVEN" if retained_aviation_rows else "NO_EVIDENCE",
        f"retained high-water below source value={aviation_retention_broken}"
        if aviation_retention_broken else
        f"source regressions retained and exposed={aviation_source_regressions}"
        if aviation_source_regressions else
        f"monotonic same-station high-water retained={len(retained_aviation_rows)}; "
        f"historical regressions retained={aviation_historical_source_regressions}"
        if retained_aviation_rows else
        "no causal same-station aviation observation available",
    )
    source_integrity_codes = Counter(
        str((event.get("source_integrity") or {}).get("code") or "missing")
        for event in events
    )
    incomplete_integrity = [
        f"{event.get('icao')}:{(event.get('source_integrity') or {}).get('code')}"
        for event in events
        if (event.get("source_integrity") or {}).get("status") != "PROVEN"
        and event.get("source_status") not in non_active_source_statuses
    ]
    add(
        "source_integrity_no_silent_green",
        "PROVEN" if events and not incomplete_integrity else "NO_EVIDENCE",
        f"all active source layers are aligned; codes={dict(sorted(source_integrity_codes.items()))}"
        if events and not incomplete_integrity else
        f"incomplete_or_conflicting={incomplete_integrity}; codes={dict(sorted(source_integrity_codes.items()))}",
    )
    intraday_positive_chains: list[str] = []
    broken_intraday_positive_chains: list[str] = []
    intraday_observer_statuses: Counter[str] = Counter()
    for event in events:
        key = f"{event.get('icao')}|{event.get('local_date')}"
        event_weather = (
            event.get("weather") if isinstance(event.get("weather"), Mapping)
            else {}
        )
        raw_intraday = (
            event_weather.get("wu_intraday_settlement_station_observation")
            if isinstance(
                event_weather.get(
                    "wu_intraday_settlement_station_observation"
                ), Mapping,
            )
            else {}
        )
        if raw_intraday:
            intraday_observer_statuses[str(
                raw_intraday.get("status") or "missing"
            )] += 1
        candidate = (
            ((event.get("strategy_observations") or {}).get(
                "CONFIRMED_FACT_LAG_YES"
            ) or {}).get("candidate")
        )
        if not isinstance(candidate, Mapping):
            continue
        confirmation = (
            ((candidate.get("monetary_shadow_contract") or {}).get(
                "settlement_source_candidate_confirmation"
            ))
        )
        if not isinstance(confirmation, Mapping) or confirmation.get(
            "positive_yes_confirmation_basis"
        ) != "wu_intraday_settlement_station_observations":
            continue
        intraday_positive_chains.append(key)
        proof = confirmation.get("intraday_settlement_station_observation")
        proof = proof if isinstance(proof, Mapping) else {}
        row_consistency = (
            event.get("intraday_source_row_consistency")
            if isinstance(event.get("intraday_source_row_consistency"), Mapping)
            else {}
        )
        generation = str(event.get("capture_generation_id") or "")
        four_book_complete, _ = _complete_four_book_capture(event, generation)
        chain_valid = bool(
            proof.get("status") == "PROVEN"
            and proof.get("decision_influence") is False
            and str(proof.get("station") or "").upper()
            == str(event.get("icao") or "").upper()
            and str(proof.get("local_date") or "")
            == str(event.get("local_date") or "")
            and str(proof.get("capture_generation_id") or "") == generation
            and generation
            and four_book_complete
            and row_consistency.get("status") == "PROVEN"
            and int(row_consistency.get("distinct_proof_fingerprint_count") or 0)
            == 1
            and int(row_consistency.get("decision_row_count") or 0) >= 4
        )
        if not chain_valid:
            broken_intraday_positive_chains.append(key)
    add(
        "intraday_settlement_station_positive_yes_chain",
        "BROKEN" if broken_intraday_positive_chains else
        "PROVEN" if intraday_positive_chains else "NO_EVIDENCE",
        f"invalid source→atomic→four-book chains={broken_intraday_positive_chains}"
        if broken_intraday_positive_chains else
        f"causal exact-station positive YES chains={intraday_positive_chains}; "
        f"observer_statuses={dict(sorted(intraday_observer_statuses.items()))}"
        if intraday_positive_chains else
        "no causal intraday settlement-station positive YES confirmation yet; "
        f"observer_statuses={dict(sorted(intraday_observer_statuses.items()))}",
    )
    intraday_coverage_rows = []
    for event in events:
        weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
        proof = weather.get("wu_intraday_settlement_station_observation")
        proof = proof if isinstance(proof, Mapping) else {}
        coverage = proof.get("collector_coverage")
        if isinstance(coverage, Mapping) and coverage:
            intraday_coverage_rows.append(coverage)
    coverage_overflow = max(
        (int(row.get("priority_overflow_count") or 0) for row in intraday_coverage_rows),
        default=0,
    )
    coverage_proven = bool(
        intraday_coverage_rows
        and coverage_overflow == 0
        and all(
            row.get("decision_relevant_coverage_status") == "PROVEN"
            and row.get("priority_source_status") == "PROVEN"
            for row in intraday_coverage_rows
        )
    )
    add(
        "intraday_settlement_station_priority_coverage",
        "PROVEN" if coverage_proven else "NO_EVIDENCE",
        (
            "all decision-relevant station-days fit the bounded request budget; "
            f"evidence_rows={len(intraday_coverage_rows)}"
            if coverage_proven else
            "bounded collector coverage is not yet proven; "
            f"priority_overflow={coverage_overflow}; "
            f"evidence_rows={len(intraday_coverage_rows)}"
        ),
    )
    official = sum((event.get("weather") or {}).get("official_final_c") is not None for event in events)
    add("official_outcome_join", "PROVEN" if events and official == len(events) else "NO_EVIDENCE", f"official_final={official}/{len(events)}")
    closed = list((state.get("closed_positions") or {}).values())
    invalid_closed = [
        row.get("token_id") for row in closed
        if row.get("official_result_confirmed") is not True
        or row.get("final_value_per_share") not in {0.0, 1.0}
        or row.get("position_pnl_after_costs_usd") is None
    ]
    add(
        "official_token_settlement_accounting",
        "BROKEN" if invalid_closed else "PROVEN" if closed else "NO_EVIDENCE",
        f"invalid closed positions: {invalid_closed}" if invalid_closed else
        f"officially settled positions={len(closed)}" if closed else
        "no proven resolved-token payout observed yet",
    )
    missing_closed_weather = [
        row.get("token_id") for row in closed
        if row.get("official_weather_result_confirmed") is not True
    ]
    add(
        "official_weather_final_at_close",
        "PROVEN" if closed and not missing_closed_weather else "NO_EVIDENCE",
        f"official weather final attached={len(closed)}" if closed and not missing_closed_weather else
        f"closed positions without official weather final: {missing_closed_weather}"
        if closed else "no officially closed position yet",
    )
    statuses = {row["status"] for row in invariants}
    overall = "BROKEN" if "BROKEN" in statuses else "NO_EVIDENCE" if "NO_EVIDENCE" in statuses else "PROVEN"
    return {
        "schema_version": "airport_degree_transition_shadow_health_v2",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall,
        "invariants": invariants,
        "active_position_weather_alignment": active_weather_alignment,
        "no_silent_green": True,
        "safety": payload.get("safety"),
    }


def _journal_transition_keys(payload: Mapping[str, Any], base_key: str) -> list[str]:
    keys: list[str] = []
    for action in payload.get("portfolio_actions") or []:
        kind = str(action.get("action") or "")
        if kind not in {"OPEN", "REPLACE", "SETTLE_OFFICIAL"}:
            continue
        identity = "|".join(
            str(action.get(name) or "")
            for name in (
                "exposure_key", "action", "token_id", "sold_token_id",
                "bought_token_id", "final_value_per_share",
            )
        )
        keys.append(f"{base_key}|transition|{identity}")
    return keys


def _compact_journal_candidate(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, Mapping):
        return None
    quote = value.get("quote") if isinstance(value.get("quote"), Mapping) else {}
    return {
        key: value.get(key)
        for key in (
            "strategy", "role", "token_id", "bucket_label", "side",
            "probability", "observer_status", "decision_influence",
        )
    } | {
        "quote": {
            key: quote.get(key)
            for key in (
                "status", "present", "token_id", "condition_id",
                "bucket_label", "bucket_market_unit", "side", "best_ask",
                "best_bid", "ask_depth_usd", "bid_depth_usd", "spread",
                "fetch_status", "book_timestamp", "received_at_utc",
                "captured_at_utc", "capture_generation_id", "role",
            )
        },
        "economics": value.get("economics"),
        # Retained for downstream research only.  The missed-opportunity layer
        # must know the contemporaneous contract reasons; reconstructing them
        # after the outcome would introduce look-ahead bias.
        "monetary_shadow_contract": value.get("monetary_shadow_contract"),
    }


def _compact_journal_event(event: Mapping[str, Any]) -> dict[str, Any]:
    observations: dict[str, Any] = {}
    for strategy, raw in (event.get("strategy_observations") or {}).items():
        if not isinstance(raw, Mapping):
            continue
        observations[str(strategy)] = {
            key: raw.get(key)
            for key in (
                "strategy", "status", "candidate_role", "evidence",
                "reasons", "decision_influence",
            )
        } | {"candidate": _compact_journal_candidate(raw.get("candidate"))}
    return {
        key: event.get(key)
        for key in (
            "schema_version", "icao", "city", "local_date", "event_slug",
            "capture_generation_id", "captured_at_utc", "decision_at_utc",
            "capture_age_at_decision_seconds", "source_status", "weather",
            "source_integrity", "model",
            "timing_evidence", "current_bucket_label",
            "joint_probability_surface", "selection_status",
            "selection_formula", "all_observations_retained", "paper_only",
            "shadow_only", "decision_influence", "safety",
            "lifecycle_scenarios", "monetary_group",
            "capture_coverage",
        )
    } | {
        "strategy_observations": observations,
        "single_monetary_shadow_selection": _compact_journal_candidate(
            event.get("single_monetary_shadow_selection")
        ),
    }


def _load_journal_index(index_path: Path, journal_dir: Path) -> dict[str, Any]:
    index = read_json(index_path)
    has_offsets = isinstance(index.get("journal_offsets"), dict)
    rebuilt = (
        dict(index.get("generation_records"))
        if has_offsets and isinstance(index.get("generation_records"), dict) else {}
    )
    dedupe = (
        dict(index.get("dedupe_records"))
        if has_offsets and isinstance(index.get("dedupe_records"), dict) else dict(rebuilt)
    )
    offsets = (
        dict(index.get("journal_offsets"))
        if isinstance(index.get("journal_offsets"), dict) else {}
    )
    rows = int(index.get("journal_rows") or 0) if has_offsets else 0
    rebuilt_from_jsonl = not has_offsets
    changed = not has_offsets
    for path in sorted(journal_dir.glob("airport_degree_transition_*.jsonl")):
        path_key = str(path)
        try:
            size = path.stat().st_size
        except OSError:
            continue
        start = int(offsets.get(path_key) or 0)
        if start < 0 or start > size:
            start = 0
        if size != start:
            changed = True
        try:
            stream = path.open("rb")
        except OSError:
            continue
        with stream:
            stream.seek(start)
            for raw_line in stream:
                try:
                    record = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                generation = str(record.get("capture_generation_id") or "")
                record_id = str(record.get("record_id") or "")
                if generation and record_id:
                    rebuilt[generation] = record_id
                    dedupe[generation] = record_id
                    for key in _journal_transition_keys(record, generation):
                        dedupe[key] = record_id
                    rows += 1
            offsets[path_key] = stream.tell()
    result = {
        "schema_version": "airport_degree_transition_journal_index_v1",
        "generation_records": rebuilt,
        "dedupe_records": dedupe,
        "journal_offsets": offsets,
        "journal_rows": rows,
        "rebuilt_from_jsonl": rebuilt_from_jsonl,
    }
    if changed:
        atomic_json(index_path, result)
    return result


def append_journal(
    payload: Mapping[str, Any],
    journal_dir: Path,
    index_path: Path | None = None,
) -> dict[str, Any]:
    material = {
        "capture_generation_id": payload.get("capture_generation_id"),
        "atomic_archive_path": (
            "outputs/atomic_probability_passport/archive/"
            f"{payload.get('capture_generation_id')}.json.gz"
            if payload.get("capture_generation_id") else None
        ),
        "events": [
            _compact_journal_event(event)
            for event in payload.get("events") or []
            if isinstance(event, Mapping)
        ],
        "portfolio_actions": payload.get("portfolio_actions"),
    }
    record_id = hashlib.sha256(_canonical(material).encode()).hexdigest()
    day = str(payload.get("generated_at_utc") or "")[:10] or datetime.now(timezone.utc).date().isoformat()
    path = journal_dir / f"airport_degree_transition_{day}.jsonl"
    journal_dir.mkdir(parents=True, exist_ok=True)
    index_path = index_path or journal_dir / "index.json"
    index = _load_journal_index(index_path, journal_dir)
    generation = str(payload.get("capture_generation_id") or "")
    generation_records = index.setdefault("generation_records", {})
    dedupe_records = index.setdefault("dedupe_records", dict(generation_records))
    base_key = generation or record_id
    transition_keys = _journal_transition_keys(payload, base_key)
    unseen_transitions = [key for key in transition_keys if key not in dedupe_records]
    if base_key in dedupe_records and not unseen_transitions:
        return {
            "status": "already_recorded",
            "record_id": dedupe_records[base_key],
            "path": str(path),
            "index_path": str(index_path),
            "dedupe_key": base_key,
        }
    record = {"record_id": record_id, **material, "safety": payload.get("safety")}
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
        stream.write(_canonical(record) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    if generation:
        generation_records[generation] = record_id
    dedupe_records[base_key] = record_id
    for key in transition_keys:
        dedupe_records[key] = record_id
    index.setdefault("journal_offsets", {})[str(path)] = path.stat().st_size
    index.update({
        "schema_version": "airport_degree_transition_journal_index_v1",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "journal_rows": int(index.get("journal_rows") or 0) + 1,
        "last_generation_id": generation or None,
        "rebuilt_from_jsonl": bool(index.get("rebuilt_from_jsonl")),
    })
    atomic_json(index_path, index)
    return {
        "status": "appended", "record_id": record_id, "path": str(path),
        "index_path": str(index_path), "dedupe_key": base_key,
    }


def build_payload(
    atomic: dict[str, Any], timing: dict[str, Any], state: dict[str, Any],
    *, stake_usd: float, fee_rate: float,
    decision_at: datetime | None = None,
    settlements: Mapping[str, tuple[float, str | None]] | None = None,
    official_weather_closeouts: Mapping[str, Any] | None = None,
    passport_event_history: Mapping[str, Mapping[str, Any]] | None = None,
    transition_exit_policy: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    decision_time = decision_at or _atomic_decision_time(atomic)
    timing_rows = timing.get("rows") if isinstance(timing.get("rows"), list) else []
    timing_index = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or "")): row
        for row in timing_rows if isinstance(row, dict)
    }
    previous = state.get("previous_events") if isinstance(state.get("previous_events"), dict) else {}
    # Attach retained shadow evidence to a private copy.  The canonical atomic
    # passport remains immutable and can still be hashed/replayed verbatim.
    raw_events = [
        deepcopy(row)
        for row in atomic.get("events") or [] if isinstance(row, dict)
    ]
    update_capture_coverage(
        state, raw_events, timing_index,
        capture_at=_atomic_decision_time(atomic),
        capture_generation_id=atomic.get("capture_generation_id"),
    )
    events = []
    for raw in raw_events:
        key = f"{str(raw.get('icao') or '').upper()}|{raw.get('local_date') or ''}"
        built = build_airport_transition_event(
            raw,
            peak_timing=timing_index.get((str(raw.get("icao") or "").upper(), str(raw.get("local_date") or ""))),
            previous_event=previous.get(key), stake_usd=stake_usd, fee_rate=fee_rate,
            decision_at=decision_time,
            transition_exit_policy=transition_exit_policy,
        )
        built["market_unit"] = raw.get("market_unit")
        built["bucket_rule"] = raw.get("bucket_rule")
        built["capture_coverage"] = (state.get("capture_coverage") or {}).get(key)
        events.append(built)
    events_by_key = {
        **dict(passport_event_history or {}),
        **{_station_date_key(event): event for event in events},
    }
    migrated_positions = backfill_position_identities(state, events_by_key)
    migrated_entry_receipts = backfill_position_entry_receipts(
        state, passport_event_history or {},
    )
    board_passports = (
        official_weather_closeouts.get("passports")
        if isinstance(official_weather_closeouts, Mapping)
        and isinstance(official_weather_closeouts.get("passports"), Mapping)
        else {}
    )
    official_weather = {
        str(key): {
            "official_final_c": passport.get("official_daily_max_c"),
            "source_status": passport.get("status"),
            "passport_sha256": passport.get("passport_sha256"),
        }
        for key, passport in board_passports.items()
        if (
            isinstance(passport, Mapping)
            and passport.get("status") == "PROVEN"
            and passport.get("source_finalized") is True
            and (
                passport.get("station_day_collection_due_evidence") or {}
            ).get("collection_due") is True
        )
    }
    for event in events:
        key = _station_date_key(event)
        event_weather = event.get("weather") or {}
        official_weather.setdefault(key, {
            "official_final_c": (
                event_weather.get("official_final_c")
                if event_weather.get("official_history_finalized") is True
                else None
            ),
            "source_status": event.get("source_status"),
            "passport_sha256": None,
        })
        joined = official_weather.get(key) or {}
        if joined.get("official_final_c") is not None:
            event.setdefault("weather", {})["official_final_c"] = joined["official_final_c"]
            event["official_weather_closeout"] = {
                "status": joined.get("source_status"),
                "passport_sha256": joined.get("passport_sha256"),
                "decision_influence": False,
            }
    active_weather_attached = attach_official_weather_to_active_positions(
        state, official_weather,
    )
    closed_weather_attached = attach_official_weather_to_closed_positions(
        state, official_weather,
    )
    weather_attached = [*active_weather_attached, *closed_weather_attached]
    settlement_actions = apply_official_settlements(
        state, settlements or {}, official_weather,
    )
    accounting_quarantine = quarantine_unproven_accounting_epoch(
        state,
        quarantined_at_utc=(
            decision_time or datetime.now(timezone.utc)
        ).isoformat(timespec="seconds"),
    )
    quarantined_settlement_actions = update_quarantined_accounting_epochs(
        state, settlements or {}, official_weather,
    )
    actions = apply_combined_portfolio(
        events, raw_events, state, fee_rate=fee_rate,
        settlement_actions=settlement_actions,
    )
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload = {
        "schema_version": "airport_degree_transition_shadow_board_v2",
        "generated_at_utc": generated,
        "capture_generation_id": atomic.get("capture_generation_id"),
        "decision_at_utc": decision_time.isoformat() if decision_time else None,
        "source_probability_formula_version": atomic.get("probability_formula_version"),
        "events": events,
        "strategy_ledgers": {
            strategy: [
                event["strategy_observations"][strategy]
                for event in events
            ] for strategy in STRATEGIES
        },
        "portfolio_actions": actions,
        "active_position_official_weather": {
            str(key): {
                **dict(official_weather[str(key)]),
                "official_market_settlement_pending": True,
            }
            for key in (state.get("active_positions") or {})
            if str(key) in official_weather
            and official_weather[str(key)].get("official_final_c") is not None
        },
        "accounting_quarantine": accounting_quarantine,
        "quarantined_settlement_actions": quarantined_settlement_actions,
        "official_weather_updates": weather_attached,
        "combined_portfolio": {
            "initial_cash_usd": state.get("initial_cash_usd"),
            "cash_usd": state.get("cash_usd"),
            "realized_pnl_usd": state.get("realized_pnl_usd"),
            "official_weather_updates": len(weather_attached),
            "position_passports_migrated": migrated_positions["changed"],
            "position_passports_proven": migrated_positions["proven"],
            "position_passports_no_evidence": migrated_positions["no_evidence"],
            "entry_receipts_migrated": migrated_entry_receipts["changed"],
            "entry_receipts_proven": migrated_entry_receipts["proven"],
            "entry_receipts_no_evidence": migrated_entry_receipts["no_evidence"],
            "active_positions": state.get("active_positions"),
            "closed_positions": state.get("closed_positions"),
            "one_position_per_station_date": True,
            "accounting_contract_version": state.get(
                "accounting_contract_version"
            ),
            "accounting_epoch_id": state.get("accounting_epoch_id"),
            "quarantined_accounting_epochs": len(
                state.get("quarantined_accounting_epochs") or []
            ),
            "quarantined_positions_settled_this_cycle": len(
                quarantined_settlement_actions
            ),
        },
        "summary": {
            "events": len(events),
            "strategy_observations": len(events) * len(STRATEGIES),
            "observed_strategy_signals": sum(
                row["status"] == "OBSERVED"
                for event in events for row in event["strategy_observations"].values()
            ),
            "monetary_selections": sum(event.get("single_monetary_shadow_selection") is not None for event in events),
            "active_positions": len(state.get("active_positions") or {}),
            "position_passports_migrated": migrated_positions["changed"],
            "position_passports_proven": migrated_positions["proven"],
            "position_passports_no_evidence": migrated_positions["no_evidence"],
            "entry_receipts_migrated": migrated_entry_receipts["changed"],
            "entry_receipts_proven": migrated_entry_receipts["proven"],
            "entry_receipts_no_evidence": migrated_entry_receipts["no_evidence"],
            "officially_settled_positions": len(state.get("closed_positions") or {}),
            "wins": sum(
                float(row.get("position_pnl_after_costs_usd") or 0.0) > 0.0
                for row in (state.get("closed_positions") or {}).values()
            ),
            "losses": sum(
                float(row.get("position_pnl_after_costs_usd") or 0.0) < 0.0
                for row in (state.get("closed_positions") or {}).values()
            ),
            "realized_pnl_usd": state.get("realized_pnl_usd"),
            "accounting_quarantined_this_cycle": accounting_quarantine.get(
                "quarantined"
            ),
            "quarantined_accounting_epochs": len(
                state.get("quarantined_accounting_epochs") or []
            ),
            "quarantined_positions_settled_this_cycle": len(
                quarantined_settlement_actions
            ),
            "quarantined_legacy_realized_pnl_usd": round(
                sum(
                    float(row.get("realized_pnl_usd") or 0.0)
                    for row in state.get("quarantined_accounting_epochs") or []
                ),
                10,
            ),
            "quarantined_post_settlement_pnl_usd": round(
                sum(
                    float(row.get("post_quarantine_realized_pnl_usd") or 0.0)
                    for row in state.get("quarantined_accounting_epochs") or []
                ),
                10,
            ),
        },
        "change_gate": {
            "status": "SHADOW_ONLY",
            "requires_causal_replay": True,
            "requires_negative_set": True,
            "requires_new_official_closures": 20,
            "requires_independent_days": 3,
            "paper_version_promotion_allowed": False,
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True, "shadow_only": True, "orders_sent": False,
            "telegram_sent": False, "live_changed": False, "risk_changed": False,
        },
    }
    state.update({
        "schema_version": "airport_degree_transition_shadow_state_v3",
        "updated_at_utc": generated,
        "last_capture_generation_id": atomic.get("capture_generation_id"),
        "last_decision_at_utc": decision_time.isoformat() if decision_time else None,
        "previous_events": {
            f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}": {
                # Preserve the exact station-day identity alongside the
                # dictionary key.  Downstream city diagnostics revalidate the
                # payload itself and must not trust a mutable state key alone.
                "icao": str(event.get("icao") or "").upper(),
                "local_date": event.get("local_date"),
                "current_bucket_label": event.get("current_bucket_label"),
                "captured_at_utc": event.get("captured_at_utc"),
                "capture_generation_id": event.get("capture_generation_id"),
                "weather": {
                    "current_temp_c": (event.get("weather") or {}).get("current_temp_c"),
                    "running_daily_max_c": (event.get("weather") or {}).get("running_daily_max_c"),
                },
                "timing_evidence": {
                    "fifth_layer_verdict": (event.get("timing_evidence") or {}).get("fifth_layer_verdict"),
                    "watch_status": (event.get("timing_evidence") or {}).get("watch_status"),
                    "uncertainty_reasons": (event.get("timing_evidence") or {}).get("uncertainty_reasons") or [],
                },
            } for event in events
        },
        "safety": payload["safety"],
    })
    return payload, state


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--atomic", type=Path, default=DEFAULT_ATOMIC)
    parser.add_argument("--atomic-archive-dir", type=Path, default=DEFAULT_ATOMIC_ARCHIVE)
    parser.add_argument("--timing", type=Path, default=DEFAULT_TIMING)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--health", type=Path, default=DEFAULT_HEALTH)
    parser.add_argument(
        "--active-entry-audit", type=Path, default=DEFAULT_ACTIVE_ENTRY_AUDIT,
    )
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--journal-dir", type=Path, default=DEFAULT_JOURNAL)
    parser.add_argument("--journal-index", type=Path)
    parser.add_argument("--settlement-cache", type=Path, default=DEFAULT_SETTLEMENT_CACHE)
    parser.add_argument(
        "--official-weather-closeouts", type=Path,
        default=DEFAULT_OFFICIAL_WEATHER_CLOSEOUTS,
    )
    parser.add_argument("--decision-at-utc")
    parser.add_argument("--stake-usd", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.05)
    args = parser.parse_args()
    atomic, timing, state = read_json(args.atomic), read_json(args.timing), read_json(args.state)
    timing_rows = (
        timing.get("rows") if isinstance(timing.get("rows"), list) else []
    )
    timing_index = {
        (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
        ): row
        for row in timing_rows if isinstance(row, dict)
    }
    aviation_high_water_migration = (
        backfill_same_station_aviation_high_water_from_journal(
            state,
            args.journal_dir,
            [
                row for row in atomic.get("events") or []
                if isinstance(row, dict)
            ],
            timing_index,
            reference_utc=(
                _time(atomic.get("captured_at_utc"))
                or _time(atomic.get("generated_at_utc"))
            ),
        )
    )
    payouts = (
        token_settlements(args.settlement_cache.parent)
        if args.settlement_cache.exists() else {}
    )
    archived_position_events = load_archived_position_events(
        state, args.atomic_archive_dir,
    )
    payload, state = build_payload(
        atomic, timing, state, stake_usd=args.stake_usd, fee_rate=args.fee_rate,
        decision_at=_time(args.decision_at_utc) or datetime.now(timezone.utc),
        settlements=payouts,
        official_weather_closeouts=read_json(args.official_weather_closeouts),
        passport_event_history=archived_position_events,
    )
    payload["same_station_aviation_high_water_migration"] = (
        aviation_high_water_migration
    )
    payload["journal"] = append_journal(
        payload, args.journal_dir, args.journal_index,
    )
    health = build_health(payload, state)
    payload["health_status"] = health["overall_status"]
    atomic_json(args.state, state)
    atomic_json(args.health, health)
    atomic_json(args.output, payload)
    active_entry_audit = audit_active_entries(state, args.journal_dir)
    atomic_json(args.active_entry_audit, active_entry_audit)
    print(json.dumps({**payload["summary"], "health": health["overall_status"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
