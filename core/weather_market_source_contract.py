"""Source-aligned weather passport for paper temperature markets.

The contract is deliberately observation-only in its first version.  It
describes which source owns the market temperature, the physical pass and
settlement, while retaining METAR/aviation evidence as context.  Frozen v9
selection continues to read the legacy fields until a causal replay promotes
this contract.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any


SCHEMA_VERSION = "weather_market_source_contract_v2"
BUCKET_STATE_SCHEMA_VERSION = "physical_bucket_state_v1"


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_utc(value: Any) -> datetime | None:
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


def _c_to_market(value_c: Any, unit: Any) -> float | None:
    value = _number(value_c)
    if value is None:
        return None
    if str(unit or "C").upper() == "F":
        return round(value * 9.0 / 5.0 + 32.0, 4)
    return round(value, 4)


def classify_physical_bucket_state(
    value: Any,
    *,
    low: Any,
    high: Any,
    date_aligned: bool,
    source_status: str,
) -> dict[str, Any]:
    """Classify a running maximum without suppressing missing observations."""

    observed = _number(value)
    lower = _number(low)
    upper = _number(high)
    if not date_aligned:
        state = "date_mismatch"
    elif observed is None:
        state = "source_missing"
    elif lower is not None and observed < lower:
        state = "below_bucket"
    elif upper is not None and observed >= upper:
        state = "passed_above"
    else:
        state = "inside_bucket"
    return {
        "schema_version": BUCKET_STATE_SCHEMA_VERSION,
        "decision_influence": False,
        "state": state,
        "observed_max_market_unit": observed,
        "bucket_low": lower,
        "bucket_high": upper,
        "boundary_semantics": "low_inclusive_high_exclusive",
        "date_aligned": bool(date_aligned),
        "source_status": source_status,
    }


def _context_from_legacy(weather: dict[str, Any]) -> dict[str, Any]:
    return {
        "station": weather.get("observation_source_station"),
        "source": weather.get("source"),
        "current_temp_c": weather.get("current_temp_c"),
        "running_daily_max_c": weather.get("observed_max_c"),
        "observation_utc": weather.get("observation_utc"),
        "source_first_seen_at_utc": weather.get("source_first_seen_at_utc"),
        "source_observation_id": weather.get("source_observation_id"),
        "source_first_seen_status": weather.get("source_first_seen_status"),
        "high_water_source_identity_required": weather.get(
            "high_water_source_identity_required"
        ) is True,
        "phenomena": deepcopy(weather.get("phenomena") or []),
        "cloud_cover_category": weather.get("cloud_cover_category"),
        "dewpoint_c": weather.get("dewpoint_c"),
        "wind_speed_knots": weather.get("wind_speed_knots"),
        "wind_gust_knots": weather.get("wind_gust_knots"),
        "wind_direction_deg": weather.get("wind_direction_deg"),
        "decision_influence": False,
    }


def build_weather_market_source_contract(
    target: dict[str, Any],
    station_state: dict[str, Any],
    weather: dict[str, Any],
    *,
    interval_market_unit: dict[str, Any] | None,
    captured_at_utc: Any,
) -> dict[str, Any]:
    """Build an explicit WU/HKO/METAR role passport.

    The returned values are not copied into the frozen v9 fields.  Consumers
    can therefore replay the new truth contract beside v9 before promotion.
    """

    station = str(target.get("icao") or "").upper()
    market_date = str(target.get("local_date") or "")
    unit = str(target.get("market_unit") or "C").upper()
    interval = interval_market_unit or {}
    captured = _parse_utc(captured_at_utc)
    legacy_context = _context_from_legacy(weather)
    operational_running_c = None
    history_running_for_contract = None
    source_provenance: dict[str, Any] = {}
    hko_source_fields: dict[str, Any] = {}
    intraday_settlement_observation: dict[str, Any] = {}
    history_finalized = False
    history_confirm_status = "source_missing"
    event_contract = (
        target.get("event_source_contract")
        if isinstance(target.get("event_source_contract"), dict)
        else {}
    )
    event_contract_required = target.get("event_source_contract_required") is True
    event_provider = str(
        event_contract.get("polymarket_resolution_family") or ""
    ).upper()
    target_event_slug = str(target.get("event_slug") or "").strip()
    event_contract_proven = bool(
        event_contract_required
        and str(event_contract.get("icao") or "").upper() == station
        and str(event_contract.get("local_date") or "") == market_date
        and target_event_slug
        and str(event_contract.get("event_slug") or "").strip()
        == target_event_slug
        and event_contract.get("settlement_identity_ready") is True
        and event_contract.get("settlement_identity_status") == "MATCH"
        and event_provider in {"NOAA_WRH", "WU", "HKO"}
        and str(event_contract.get("contract_hash") or "")
    )
    event_contract_status = (
        "PROVEN" if event_contract_proven
        else "NOT_REQUIRED" if not event_contract_required
        else "EVENT_SOURCE_CONTRACT_UNPROVEN"
    )

    if station == "HKO" and (
        not event_contract_required or (event_contract_proven and event_provider == "HKO")
    ):
        aligned = bool(weather.get("date_aligned"))
        running_c = _number(weather.get("hko_running_daily_max_c"))
        final_c = _number(weather.get("hko_final_daily_max_c"))
        reference_c = final_c if final_c is not None else running_c
        current_c = _number(weather.get("hko_current_temp_c"))
        status = str(weather.get("hko_official_status") or "")
        if not aligned:
            status = status or "date_mismatch"
        elif reference_c is None:
            status = status or "source_missing"
        elif final_c is not None:
            status = status or "final_published"
        else:
            status = status or "live_provisional_available"
        context = deepcopy(weather.get("aviation_context") or {})
        context["decision_influence"] = False
        roles = {
            "operational_temperature": "hko_regional_weather",
            "running_daily_max": "hko_regional_weather",
            "official_settlement": "hko_daily_extract_absolute_daily_max",
            "aviation_context": "vhhh_metar",
        }
        market_station = physical_station = settlement_station = "HKO"
        nearby_station = "VHHH"
        bucket_rule = "one_decimal_floor"
        observed_at = weather.get("observation_utc")
        source_snapshot = weather.get("source_snapshot_utc")
        hko_day_epoch = {
            "reported_running_daily_max_c": _number(
                weather.get("hko_reported_running_daily_max_c")
            ),
            "observation_derived_daily_max_c": _number(
                weather.get("hko_observation_derived_daily_max_c")
            ),
            "decision_running_daily_max_c": running_c,
            "final_daily_max_c": final_c,
            "rollover_baseline_reported_max_c": _number(
                weather.get("hko_rollover_baseline_reported_max_c")
            ),
            "source_day_epoch_status": weather.get(
                "hko_source_day_epoch_status"
            ),
            "source_day_epoch_confirmed": weather.get(
                "hko_source_day_epoch_confirmed"
            ),
            "raw_observation_retained": True,
        }
        hko_source_fields = {
            "hko_current_temp_c": current_c,
            "hko_running_daily_max_c": running_c,
            "hko_final_daily_max_c": final_c,
            "vhhh_current_temp_c": _number(
                weather.get("vhhh_current_temp_c")
            ),
            "vhhh_running_daily_max_c": _number(
                weather.get("vhhh_running_daily_max_c")
            ),
            "vhhh_date_aligned": weather.get("vhhh_date_aligned"),
            "vhhh_observed_at_utc": weather.get("vhhh_observed_at_utc"),
            "vhhh_running_max_contract_version": weather.get(
                "vhhh_running_max_contract_version"
            ),
            "vhhh_legacy_contamination_evidence": deepcopy(
                weather.get("vhhh_legacy_contamination_evidence")
            ),
            "hko_vhhh_delta_c": _number(weather.get("hko_vhhh_delta_c")),
            "hko_vhhh_running_max_delta_c": _number(
                weather.get("hko_vhhh_running_max_delta_c")
            ),
            "vhhh_decision_influence": False,
        }
        operational_running_c = running_c
    elif event_contract_required and not event_contract_proven:
        aligned = False
        current_c = None
        running_c = None
        final_c = None
        reference_c = None
        reference_source = "event_source_contract_unproven"
        status = "event_source_contract_unproven"
        roles = {
            "operational_temperature": "diagnostic_only",
            "running_daily_max": "event_source_contract_unproven",
            "official_settlement": "event_source_contract_unproven",
            "aviation_context": "metar",
        }
        market_station = physical_station = settlement_station = station
        nearby_station = station
        bucket_rule = "nearest_integer"
        observed_at = None
        source_snapshot = captured_at_utc
        context = legacy_context
        operational_running_c = _number(weather.get("observed_max_c"))
        history_running_for_contract = None
        hko_day_epoch = None
        source_provenance = {
            "wu_fast_current": deepcopy(weather.get("wu_fast_current") or {}),
            "legacy_weather": deepcopy(legacy_context),
            "event_source_contract": deepcopy(event_contract),
            "decision_influence": False,
        }
    else:
        hko_day_epoch = None
        intraday_settlement_observation = (
            deepcopy(weather.get("wu_intraday_settlement_station_observation"))
            if isinstance(
                weather.get("wu_intraday_settlement_station_observation"), dict,
            )
            else {}
        )
        fast = (
            weather.get("wu_fast_current")
            if isinstance(weather.get("wu_fast_current"), dict)
            else {}
        )
        confirm = (
            station_state.get("last_wu_history_confirm")
            if isinstance(station_state.get("last_wu_history_confirm"), dict)
            else {}
        )
        fast_station = str(fast.get("station") or "").upper()
        fast_date = str(fast.get("local_date") or "")
        fast_status = str(fast.get("source_status") or "source_missing")
        raw_fast_running_c = _number(
            fast.get("effective_running_daily_max_c")
        )
        if raw_fast_running_c is None:
            raw_fast_running_c = _number(fast.get("running_daily_max_c"))
        fast_has_observation = bool(
            _number(fast.get("temp_c")) is not None
            or raw_fast_running_c is not None
            or fast.get("observed_at_utc")
        )
        fast_day_aligned = bool(
            fast_station == station
            and fast_date == market_date
            and fast_has_observation
            and fast_status not in {"source_missing", "date_mismatch"}
        )
        fast_wrong_date = bool(
            fast_station == station
            and fast_date
            and fast_date != market_date
            and fast_has_observation
        )
        fast_running_c = raw_fast_running_c if fast_day_aligned else None
        history_date = str(confirm.get("target_local_date") or "")
        history_aligned = bool(confirm) and history_date == market_date
        history_running_c = (
            _number(confirm.get("source_summary_max_c"))
            if history_aligned else None
        )
        history_finalized = bool(history_aligned and confirm.get("finalized") is True)
        history_confirm_status = str(confirm.get("confirm_status") or "source_missing")
        operational_running_c = fast_running_c
        history_running_for_contract = history_running_c
        source_provenance = {
            "wu_fast_current": deepcopy(fast),
            "wu_daily_history_confirm": deepcopy(confirm),
            "wu_intraday_settlement_station_observation": deepcopy(
                intraday_settlement_observation
            ),
            "metar_context_decision_influence": False,
        }
        # A missing fast snapshot still carries the requested station name for
        # diagnostics.  The name alone is not source evidence and must not
        # suppress a valid METAR fallback for stations outside WU coverage.
        wu_market = (fast_station == station and fast_has_observation) or bool(confirm) or any(
            station_state.get(key) is not None
            for key in ("wu_temp", "wu_time_utc", "last_wu_obs")
        )
        if event_contract_required:
            # Presence of WU observations never makes WU authoritative.  The
            # exact event-date rules own this choice; NOAA events retain WU as
            # diagnostic provenance only.
            wu_market = event_provider == "WU"
        if wu_market:
            aligned = fast_day_aligned or history_aligned
            current_c = (
                _number(fast.get("temp_c"))
                if fast_day_aligned else _number(station_state.get("wu_temp"))
            )
            # During the open local day, WU daily-summary can be preliminary
            # and can briefly disagree with the station-day observer.  Keep
            # that row as evidence, but do not promote it over a valid fast
            # station-day maximum until it is finalized.
            running_c = (
                fast_running_c
                if fast_running_c is not None
                else history_running_c
            )
            final_c = (
                history_running_c
                if history_finalized else None
            )
            reference_c = final_c if final_c is not None else running_c
            if final_c is not None:
                reference_source = "wu_daily_history_final"
            elif fast_running_c is not None:
                reference_source = "wu_fast_station_day_high_water"
            elif history_running_c is not None:
                reference_source = "wu_daily_history_running_max"
            else:
                reference_source = "source_missing"
            if final_c is not None:
                status = "final_published"
            elif fast_day_aligned and fast_running_c is not None:
                status = (
                    "operational_fast_available_history_conflict"
                    if history_running_c is not None
                    and abs(history_running_c - fast_running_c) >= 0.5
                    else
                    "operational_fast_available_history_confirmed"
                    if history_running_c is not None
                    else "operational_fast_available_history_pending"
                    if fast_status == "available"
                    else f"operational_fast_{fast_status}"
                )
            elif history_running_c is not None:
                status = history_confirm_status or "history_running_max_available"
            elif not aligned and (fast_wrong_date or (bool(confirm) and not history_aligned)):
                status = "date_mismatch"
            else:
                status = "source_missing"
            roles = {
                "operational_temperature": "weather_underground_station_current",
                "running_daily_max": "weather_underground_fast_station_day_high_water",
                "official_settlement": "weather_underground_daily_history_summary",
                "aviation_context": "metar",
            }
            market_station = physical_station = settlement_station = station
            nearby_station = station
            bucket_rule = "nearest_integer"
            observed_at = (
                fast.get("observed_at_utc")
                if fast_day_aligned else station_state.get("wu_time_utc")
            )
            source_snapshot = (
                confirm.get("fetched_at_utc")
                if reference_source in {
                    "wu_daily_history_final",
                    "wu_daily_history_running_max",
                }
                # The atomic capture time is the best available acquisition
                # timestamp for WU fast-current.  It must never replace the
                # station observation timestamp when measuring weather age.
                else captured_at_utc
            )
            context = legacy_context
        else:
            aligned = bool(weather.get("date_aligned"))
            current_c = _number(weather.get("current_temp_c"))
            running_c = _number(weather.get("observed_max_c"))
            operational_running_c = running_c
            final_c = None
            reference_c = running_c
            reference_source = "accumulated_metar"
            status = (
                "metar_running_max_available"
                if aligned and running_c is not None
                else "date_mismatch"
                if not aligned
                else "source_missing"
            )
            roles = {
                "operational_temperature": "metar",
                "running_daily_max": "accumulated_metar",
                "official_settlement": (
                    "noaa_wrh_timeseries_temp"
                    if event_contract_required and event_provider == "NOAA_WRH"
                    else "market_station_contract"
                ),
                "aviation_context": "metar",
            }
            market_station = physical_station = settlement_station = station
            nearby_station = station
            bucket_rule = "nearest_integer"
            observed_at = weather.get("observation_utc")
            source_snapshot = weather.get("source_snapshot_utc")
            context = legacy_context
            if event_contract_required and event_provider == "NOAA_WRH":
                reference_source = "accumulated_noaa_metar"
            source_provenance.update({
                "wu_fast_current": deepcopy(fast),
                "wu_daily_history_confirm": deepcopy(confirm),
                "event_source_contract": deepcopy(event_contract),
                "wu_decision_influence": False,
            })

    # The surrounding passport identifies the market and settlement station,
    # but the retained aviation observation must carry its own identity too.
    # Legacy rows often omitted ``observation_source_station`` even when the
    # row itself was station-bound.  Preserve the context and make that
    # binding explicit instead of leaving an apparently anonymous METAR.
    if not context.get("station"):
        context["station"] = nearby_station

    reference_market = _c_to_market(reference_c, unit)
    observation_age_minutes = None
    observed_time = _parse_utc(observed_at)
    if captured is not None and observed_time is not None:
        observation_age_minutes = round(
            (captured - observed_time).total_seconds() / 60.0, 3
        )
    fetch_age_minutes = None
    snapshot_time = _parse_utc(source_snapshot)
    if captured is not None and snapshot_time is not None:
        fetch_age_minutes = round(
            (captured - snapshot_time).total_seconds() / 60.0, 3
        )
    physical_state = classify_physical_bucket_state(
        reference_market,
        low=interval.get("low"),
        high=interval.get("high"),
        date_aligned=aligned,
        source_status=status,
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "decision_influence": False,
        "event_source_contract_required": event_contract_required,
        "event_source_contract_status": event_contract_status,
        "event_source_contract_provider": event_provider or None,
        "event_source_contract_hash": event_contract.get("contract_hash"),
        "event_source_contract_event_slug": event_contract.get("event_slug"),
        "event_source_contract_target_event_slug": target_event_slug or None,
        "event_source_contract_match_status": target.get(
            "event_source_contract_match_status"
        ),
        "market_date": market_date,
        "market_temperature_unit": unit,
        "market_station": market_station,
        "physical_pass_station": physical_station,
        "settlement_station": settlement_station,
        "nearby_aviation_reference": nearby_station,
        "bucket_rule": bucket_rule,
        "source_roles": roles,
        "source_status": status,
        "date_aligned": bool(aligned),
        "source_observed_at_utc": observed_at,
        "source_snapshot_utc": source_snapshot,
        # Backward-compatible alias: source age means age of the underlying
        # weather observation, never the age of a freshly downloaded file.
        "source_age_minutes": observation_age_minutes,
        "observation_age_minutes": observation_age_minutes,
        "fetch_age_minutes": fetch_age_minutes,
        "market_current_temp_c": current_c,
        "market_running_daily_max_c": running_c,
        "market_final_daily_max_c": final_c,
        "market_reference_max_c": reference_c,
        "market_reference_max_market_unit": reference_market,
        "market_reference_source": (
            "hko_daily_extract_final" if station == "HKO" and final_c is not None
            else "hko_regional_weather_running_max" if station == "HKO"
            else reference_source
        ),
        "operational_running_daily_max_c": operational_running_c,
        "official_history_running_daily_max_c": history_running_for_contract,
        "official_history_finalized": (
            history_finalized if station != "HKO" else final_c is not None
        ),
        "official_history_confirm_status": (
            history_confirm_status if station != "HKO" else status
        ),
        "source_provenance": source_provenance,
        "wu_intraday_settlement_station_observation": deepcopy(
            intraday_settlement_observation
        ),
        "hko_day_epoch": hko_day_epoch,
        **hko_source_fields,
        "aviation_context": context,
        "physical_bucket_state": physical_state,
        "legacy_v9_weather_reference": {
            "current_temp_c": weather.get("current_temp_c"),
            "observed_max_c": weather.get("observed_max_c"),
            "source": weather.get("source"),
            "decision_influence": True,
        },
    }
