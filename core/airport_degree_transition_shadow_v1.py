"""Airport Degree Transition Shadow v1.

The layer is observation-only.  It turns one source-aligned atomic airport
snapshot into a joint bucket surface, six independent strategy observations,
and at most one executable monetary shadow selection per station/local date.
It never sends orders, Telegram messages, or changes risk/live state.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Mapping

from core.city_weather_adaptation_shadow_v1 import (
    build_city_weather_adaptation_shadow,
)
from zoneinfo import ZoneInfo

from core.degree_transition_shadow_contract import taker_fee
from core.market_source_passports import market_source_passport
from core.peak_timing_advisory import ICAO_TIMEZONES


SCHEMA_VERSION = "airport_degree_transition_shadow_event_v1"
MONEY_CONTRACT_VERSION = "airport_transition_money_contract_v10"
STRATEGIES = (
    "PRE_HIT_NEXT_YES",
    "REHEAT_REVERSAL_YES",
    "CONFIRMED_FACT_LAG_YES",
    "OVERSHOOT_ROTATION",
    "POST_PEAK_UPPER_NO",
    "EARLY_FORECAST_VALUE",
)
TRANSITION_STRATEGIES = {
    "PRE_HIT_NEXT_YES",
    "REHEAT_REVERSAL_YES",
    "OVERSHOOT_ROTATION",
}
STRATEGY_HORIZONS = {
    "PRE_HIT_NEXT_YES": "TRANSITION_MARK_TO_MARKET",
    "REHEAT_REVERSAL_YES": "TRANSITION_MARK_TO_MARKET",
    "OVERSHOOT_ROTATION": "TRANSITION_MARK_TO_MARKET",
    "CONFIRMED_FACT_LAG_YES": "FINAL_DAILY_MAX_SETTLEMENT",
    "POST_PEAK_UPPER_NO": "FINAL_DAILY_MAX_SETTLEMENT",
    "EARLY_FORECAST_VALUE": "FINAL_DAILY_MAX_SETTLEMENT",
}
MAX_EXECUTABLE_QUOTE_AGE_SECONDS = 300.0
DEFAULT_MAX_SHARES_PER_POSITION = 20.0
REHEAT_MARKERS = {
    "active_precipitation_widens_peak_window",
    "cloud_clearing_can_extend_heating",
    "post_rain_reheating_possible",
    "fifth_layer_supports_continued_heating",
}


def transition_exit_policy_proven(value: Mapping[str, Any] | None) -> bool:
    policy = value if isinstance(value, Mapping) else {}
    replay_hash = str(policy.get("replay_report_sha256") or "").lower()
    return bool(
        policy.get("status") == "PROVEN"
        and str(policy.get("version") or "").strip()
        and len(replay_hash) == 64
        and all(character in "0123456789abcdef" for character in replay_hash)
    )


def source_integrity_observation(event: Mapping[str, Any]) -> dict[str, Any]:
    """Describe source gaps/conflicts without turning context into settlement truth.

    The observation is deliberately non-monetary.  It keeps same-station
    aviation evidence visible when the settlement source is absent, and it
    prevents a nominally complete source from looking green while two
    same-station daily maxima disagree.
    """

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    aviation = (
        weather.get("aviation_context")
        if isinstance(weather.get("aviation_context"), Mapping) else {}
    )
    retained_aviation = (
        weather.get("same_station_aviation_high_water")
        if isinstance(
            weather.get("same_station_aviation_high_water"), Mapping
        ) else {}
    )
    aviation_high_water_rejection = (
        weather.get("same_station_aviation_high_water_rejection")
        if isinstance(
            weather.get("same_station_aviation_high_water_rejection"),
            Mapping,
        ) else {}
    )
    icao = str(event.get("icao") or weather.get("market_station") or "").upper()
    source_status = str(event.get("source_status") or "source_missing")
    source_age_minutes = _num(weather.get("observation_age_minutes"))
    if source_age_minutes is None:
        source_age_minutes = _num(weather.get("source_age_minutes"))
    max_source_age_minutes = _num(weather.get("max_observation_age_minutes"))
    official_running = _num(weather.get("official_history_running_daily_max_c"))
    if official_running is None:
        official_running = _num(weather.get("official_final_c"))
    operational_running = _num(weather.get("operational_running_daily_max_c"))
    official_finalized_value = weather.get("official_history_finalized")
    official_finalized = official_finalized_value is True
    official_provisional = official_finalized_value is False
    decision_running = _num(weather.get("running_daily_max_c"))
    aviation_current_running = _num(aviation.get("running_daily_max_c"))
    retained_aviation_running = _num(
        retained_aviation.get("running_daily_max_c")
    )
    nearby_station = str(
        weather.get("nearby_aviation_reference")
        or event.get("nearby_aviation_reference")
        or ""
    ).upper()
    same_station_aviation = icao != "HKO" and nearby_station in {"", icao}
    retained_same_station_aviation = bool(
        icao != "HKO"
        and retained_aviation.get("status") == "PROVEN"
        and str(retained_aviation.get("station") or "").upper() == icao
        and str(retained_aviation.get("local_date") or "")
        == str(event.get("local_date") or "")
    )
    same_station_aviation = bool(
        same_station_aviation or retained_same_station_aviation
    )
    aviation_running = (
        retained_aviation_running
        if retained_same_station_aviation
        and retained_aviation_running is not None
        else aviation_current_running
    )

    conflicts: list[str] = []
    provisional_conflicts: list[str] = []
    if (
        official_running is not None
        and operational_running is not None
        and abs(official_running - operational_running) >= 0.5
    ):
        target = provisional_conflicts if official_provisional else conflicts
        target.append("official_history_vs_operational_running_max")
    if (
        official_running is not None
        and aviation_running is not None
        and same_station_aviation
        and abs(official_running - aviation_running) >= 0.5
    ):
        target = provisional_conflicts if official_provisional else conflicts
        target.append("official_history_vs_same_station_aviation_max")

    if aviation_high_water_rejection.get("status") == "NO_EVIDENCE":
        code = "AVIATION_HIGH_WATER_OBSERVATION_NOT_CAUSAL"
        status = "NO_EVIDENCE"
        reason = str(
            aviation_high_water_rejection.get("reason")
            or "aviation high-water observation was not causal at capture"
        )
    elif conflicts:
        code = "SETTLEMENT_SOURCE_CONFLICT"
        status = "NO_EVIDENCE"
        reason = "same-station daily maxima disagree"
    elif (
        retained_same_station_aviation
        and retained_aviation.get("latest_source_regression_detected") is True
    ):
        code = "AVIATION_RUNNING_MAX_REGRESSION_RETAINED"
        status = "NO_EVIDENCE"
        reason = (
            "latest aviation snapshot fell below a prior causal station-day "
            "maximum; retained high-water protects shadow decisions"
        )
    elif source_status != "complete" and aviation_running is not None:
        code = "SOURCE_MISSING_WITH_AVIATION_CONTEXT"
        status = "NO_EVIDENCE"
        reason = "settlement source is incomplete while aviation context remains available"
    elif source_status == "complete":
        cadence_aged = bool(
            source_age_minutes is not None
            and source_age_minutes > 30.0
            and max_source_age_minutes is not None
            and source_age_minutes <= max_source_age_minutes
        )
        code = (
            "SOURCE_ALIGNED_WITH_PROVISIONAL_DIVERGENCE"
            if provisional_conflicts else
            "SOURCE_ALIGNED_CADENCE_AGED" if cadence_aged else
            "SOURCE_ALIGNED"
        )
        status = "PROVEN"
        reason = (
            "operational station-day source owns the open-day decision; "
            "preliminary summary divergence is retained"
            if provisional_conflicts
            else "observation is inside the source cadence limit but older than 30 minutes"
            if cadence_aged
            else "no same-station source conflict observed"
        )
    else:
        code = "SOURCE_EVIDENCE_INCOMPLETE"
        status = "NO_EVIDENCE"
        reason = "neither complete settlement evidence nor same-station conflict proof is available"

    # Keep the current diagnostic state separate from the frozen monetary
    # integrity gate.  A source that recovered after a retained regression is
    # useful current evidence, but changing that display status must not
    # silently grant a monetary shadow permission that the previous contract
    # withheld.  A future paper version may relax this only through an
    # explicit versioned replay.
    monetary_status = status
    monetary_code = code
    monetary_reason = reason
    recovery_contract = (
        dict(retained_aviation.get("source_regression_recovery_contract"))
        if isinstance(
            retained_aviation.get("source_regression_recovery_contract"), Mapping
        )
        else {}
    )
    recovery_rows = [
        row
        for row in recovery_contract.get("observations") or []
        if isinstance(row, Mapping)
    ]
    recovery_times = [_time(row.get("observation_utc")) for row in recovery_rows]
    recovery_generations = [
        str(row.get("capture_generation_id") or "") for row in recovery_rows
    ]
    regression_time = _time(
        retained_aviation.get("latest_source_regression_observation_utc")
    )
    retained_max = _num(retained_aviation.get("running_daily_max_c"))
    recovery_station = str(event.get("icao") or "").upper()
    recovery_local_date = str(event.get("local_date") or "")
    recovery_cutoff = _time(event.get("captured_at_utc")) or _capture_time(event)
    recovery_zone_name = str(ICAO_TIMEZONES.get(recovery_station) or "")
    recovery_dates: list[str | None] = []
    for value in recovery_times:
        if value is None or not recovery_zone_name:
            recovery_dates.append(None)
            continue
        try:
            recovery_dates.append(
                value.astimezone(ZoneInfo(recovery_zone_name)).date().isoformat()
            )
        except (KeyError, ValueError):
            recovery_dates.append(None)
    recovery_contract_consumer_proven = bool(
        recovery_contract.get("status") == "PROVEN"
        and recovery_contract.get("version")
        == "two_distinct_causal_observations_v2"
        and int(recovery_contract.get("observed_streak") or 0) >= 2
        and len(recovery_rows) >= 2
        and all(value is not None for value in recovery_times)
        and len({value.isoformat() for value in recovery_times if value is not None}) >= 2
        and all(recovery_generations)
        and len(set(recovery_generations)) >= 2
        and recovery_cutoff is not None
        and all(
            value <= recovery_cutoff
            for value in recovery_times if value is not None
        )
        and all(
            str(row.get("station") or "").upper() == recovery_station
            and str(row.get("local_date") or "") == recovery_local_date
            for row in recovery_rows
        )
        and recovery_dates == [recovery_local_date] * len(recovery_rows)
        and regression_time is not None
        and all(value > regression_time for value in recovery_times if value is not None)
        and retained_max is not None
        and recovery_contract.get("decision_influence") is False
        and recovery_contract.get("all_observations_retained") is True
        and all(
            (_num(row.get("reported_running_daily_max_c")) or -math.inf)
            >= retained_max - 1e-9
            and row.get("decision_influence") is False
            for row in recovery_rows
        )
    )
    if recovery_contract:
        recovery_contract["consumer_validation_status"] = (
            "PROVEN" if recovery_contract_consumer_proven else "NO_EVIDENCE"
        )
    if (
        status == "PROVEN"
        and retained_same_station_aviation
        and retained_aviation.get("source_regression_detected") is True
    ):
        if (
            recovery_contract_consumer_proven
        ):
            monetary_status = "PROVEN"
            monetary_code = "AVIATION_SOURCE_REGRESSION_CAUSALLY_RECOVERED"
            monetary_reason = (
                "two distinct causal observations after the regression match "
                "the retained station-day high-water"
            )
        else:
            monetary_status = "NO_EVIDENCE"
            monetary_code = "AVIATION_HISTORICAL_RUNNING_MAX_REGRESSION_RETAINED"
            monetary_reason = (
                "historical aviation source regression remains quarantined "
                "until two distinct causal recovery observations"
            )

    return {
        "status": status,
        "code": code,
        "reason": reason,
        "monetary_status": monetary_status,
        "monetary_code": monetary_code,
        "monetary_reason": monetary_reason,
        "source_status": source_status,
        "source_age_minutes": source_age_minutes,
        "max_source_age_minutes": max_source_age_minutes,
        "official_history_running_daily_max_c": official_running,
        "official_history_finalized": official_finalized,
        "official_history_finalization_known": official_finalized_value in {True, False},
        "operational_running_daily_max_c": operational_running,
        "decision_running_daily_max_c": decision_running,
        "aviation_running_daily_max_c": aviation_running,
        "aviation_current_snapshot_running_daily_max_c": (
            aviation_current_running
        ),
        "aviation_retained_station_day_high_water_c": (
            retained_aviation_running
            if retained_same_station_aviation else None
        ),
        "aviation_source_regression_detected": bool(
            retained_same_station_aviation
            and retained_aviation.get("latest_source_regression_detected") is True
        ),
        "aviation_historical_source_regression_detected": bool(
            retained_same_station_aviation
            and retained_aviation.get("source_regression_detected") is True
        ),
        "aviation_source_regression_recovery": dict(recovery_contract),
        "aviation_high_water_rejection": dict(
            aviation_high_water_rejection
        ),
        "same_station_aviation": same_station_aviation,
        "conflicts": sorted(set(conflicts)),
        "provisional_conflicts": sorted(set(provisional_conflicts)),
        "all_observations_retained": True,
        "monetary_permission": False,
        "decision_influence": False,
    }


def _num(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _same_station_aviation_physical_bucket(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> dict[str, Any]:
    """Map same-airport aviation evidence to the candidate market bucket.

    This evidence never replaces the settlement source. It only prevents a
    POST_PEAK_UPPER_NO paper action from betting against an exact bucket that
    the same airport has already physically reported. Nearby references such
    as VHHH for HKO remain context-only.
    """

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    aviation = (
        weather.get("aviation_context")
        if isinstance(weather.get("aviation_context"), Mapping) else {}
    )
    retained_aviation = (
        weather.get("same_station_aviation_high_water")
        if isinstance(
            weather.get("same_station_aviation_high_water"), Mapping
        ) else {}
    )
    aviation_high_water_rejection = (
        weather.get("same_station_aviation_high_water_rejection")
        if isinstance(
            weather.get("same_station_aviation_high_water_rejection"),
            Mapping,
        ) else {}
    )
    event_icao = str(event.get("icao") or "").upper()
    settlement_station = str(
        weather.get("settlement_station")
        or weather.get("market_station")
        or event.get("icao")
        or ""
    ).upper()
    aviation_station = str(aviation.get("station") or "").upper()
    context_only = bool(
        event_icao == "HKO"
        or settlement_station == "HKO"
        or aviation.get("cannot_set_hko_maximum") is True
        or str(aviation.get("role") or "").lower() == "nearby_aviation_reference"
    )
    date_aligned = weather.get("date_aligned") is not False
    current_maximum_c = _num(aviation.get("running_daily_max_c"))
    current_observation_time = _time(aviation.get("observation_utc"))
    current_capture_time = _capture_time(event)
    current_observation_causal = bool(
        current_observation_time is not None
        and current_capture_time is not None
        and current_observation_time <= current_capture_time
        and aviation_high_water_rejection.get("status") != "NO_EVIDENCE"
    )
    retained_maximum_c = _num(retained_aviation.get("running_daily_max_c"))
    retained_same_station = bool(
        retained_aviation.get("status") == "PROVEN"
        and str(retained_aviation.get("station") or "").upper()
        == settlement_station
        and str(retained_aviation.get("local_date") or "")
        == str(event.get("local_date") or "")
        and not context_only
    )
    same_station = bool(
        settlement_station
        and not context_only
        and (
            retained_same_station
            or (
                aviation_station == settlement_station
                and date_aligned
                and current_observation_causal
            )
        )
    )
    maximum_c = (
        retained_maximum_c
        if retained_same_station and retained_maximum_c is not None
        else current_maximum_c
    )
    bucket_value = _num((candidate.get("quote") or {}).get("bucket_market_unit"))
    unit = str(event.get("market_unit") or "C").upper()
    maximum_market_unit = (
        maximum_c * 9.0 / 5.0 + 32.0
        if maximum_c is not None and unit == "F"
        else maximum_c
    )
    contains = False
    if same_station and maximum_market_unit is not None and bucket_value is not None:
        if unit == "F":
            rounded = math.floor(maximum_market_unit + 0.5)
            contains = bucket_value <= rounded <= bucket_value + 1.0
        elif str(event.get("bucket_rule") or "") == "one_decimal_floor":
            contains = math.floor(maximum_market_unit) == math.floor(bucket_value)
        else:
            contains = (
                math.floor(maximum_market_unit + 0.5)
                == math.floor(bucket_value + 0.5)
            )
    return {
        "status": "PROVEN" if same_station and maximum_c is not None else "NO_EVIDENCE",
        "settlement_station": settlement_station or None,
        "aviation_station": (
            str(retained_aviation.get("station") or "").upper() or None
            if retained_same_station else aviation_station or None
        ),
        "same_station": same_station,
        "context_only": context_only,
        "date_aligned": bool(retained_same_station or date_aligned),
        "running_daily_max_c": maximum_c,
        "current_snapshot_running_daily_max_c": current_maximum_c,
        "retained_station_day_high_water_c": (
            retained_maximum_c if retained_same_station else None
        ),
        "evidence_source": (
            "retained_causal_same_station_aviation_high_water"
            if retained_same_station else "current_aviation_context"
        ),
        "source_regression_detected": bool(
            retained_same_station
            and retained_aviation.get("latest_source_regression_detected") is True
        ),
        "historical_source_regression_detected": bool(
            retained_same_station
            and retained_aviation.get("source_regression_detected") is True
        ),
        "current_observation_utc": aviation.get("observation_utc"),
        "current_capture_utc": (
            current_capture_time.isoformat()
            if current_capture_time is not None else None
        ),
        "current_observation_causal": current_observation_causal,
        "current_observation_rejection": dict(
            aviation_high_water_rejection
        ),
        "running_daily_max_market_unit": (
            round(maximum_market_unit, 4)
            if maximum_market_unit is not None else None
        ),
        "candidate_bucket_market_unit": bucket_value,
        "candidate_bucket_physically_reached": contains,
        "decision_influence": False,
    }


def _settlement_source_candidate_confirmation(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> dict[str, Any]:
    """Separate an observed open-day bucket from positive YES proof.

    The WU daily-summary endpoint is valuable adverse evidence: if it reports
    that an upper bucket was already reached, a paper NO must not silently
    ignore it.  It is not, however, the station-observation backend used by
    the official closeout.  During an open day the summary can be revised by a
    full exact-degree bucket.  Therefore it may block an unsafe NO, but it may
    not positively authorize ``CONFIRMED_FACT_LAG_YES``.
    """

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    date_aligned = weather.get("date_aligned") is True
    station = str(
        weather.get("settlement_station")
        or weather.get("market_station")
        or event.get("icao")
        or ""
    ).upper()
    if station == "HKO":
        value_c = (
            _num(weather.get("hko_running_daily_max_c"))
            if date_aligned else None
        )
        if (
            value_c is None
            and date_aligned
            and str(weather.get("source") or "").lower().startswith("hko")
        ):
            value_c = _num(weather.get("operational_running_daily_max_c"))
        source_role = "hko_regional_weather_running_max"
    else:
        value_c = (
            _num(weather.get("official_history_running_daily_max_c"))
            if date_aligned else None
        )
        source_role = "settlement_station_official_history_running_max"
    bucket_value = _num((candidate.get("quote") or {}).get("bucket_market_unit"))
    unit = str(event.get("market_unit") or "C").upper()
    value_market_unit = (
        value_c * 9.0 / 5.0 + 32.0
        if value_c is not None and unit == "F"
        else value_c
    )
    confirmed = False
    if value_market_unit is not None and bucket_value is not None:
        if unit == "F":
            rounded = math.floor(value_market_unit + 0.5)
            confirmed = bucket_value <= rounded <= bucket_value + 1.0
        elif str(event.get("bucket_rule") or "") == "one_decimal_floor":
            confirmed = math.floor(value_market_unit) == math.floor(bucket_value)
        else:
            confirmed = (
                math.floor(value_market_unit + 0.5)
                == math.floor(bucket_value + 0.5)
            )
    source_finalized = weather.get("official_history_finalized") is True
    history_confirm_status = str(
        weather.get("official_history_confirm_status") or "source_missing"
    )
    confirmation_scope = (
        "finalized_daily_max"
        if source_finalized else "open_day_running_max"
    )
    # HKO has a dedicated regional-observation contract and is not backed by
    # the WU daily-summary path repaired here.  For ordinary WU markets,
    # positive exact-degree YES proof requires the finalized station-day
    # observation result.  A future intraday station-observation collector can
    # expose an explicit settlement-observation proof without reusing the
    # preliminary summary flag.
    intraday = _intraday_settlement_station_candidate_confirmation(
        event, candidate,
    )
    intraday_confirmed = bool(
        intraday.get("status") == "PROVEN"
        and intraday.get("candidate_bucket_confirmed") is True
    )
    positive_yes_confirmed = bool(
        confirmed and (station == "HKO" or source_finalized)
        or intraday_confirmed
    )
    open_summary_observation_only = bool(
        station != "HKO" and confirmed and not source_finalized
    )
    return {
        "status": "PROVEN" if confirmed or intraday_confirmed else "NO_EVIDENCE",
        "date_aligned": date_aligned,
        "reason": (
            "candidate_matches_date_aligned_settlement_source_running_max"
            if confirmed or intraday_confirmed else
            "settlement_source_date_mismatch"
            if not date_aligned else
            "candidate_not_confirmed_by_settlement_source_running_max"
        ),
        "station": station or None,
        "source_role": (
            "wu_intraday_settlement_station_observations"
            if intraday_confirmed else source_role
        ),
        "running_daily_max_c": value_c,
        "running_daily_max_market_unit": (
            round(value_market_unit, 4)
            if value_market_unit is not None else None
        ),
        "candidate_bucket_market_unit": bucket_value,
        # Generic adverse/NO consumers retain their existing finalized/daily
        # source semantics.  The new intraday proof is deliberately scoped to
        # positive current-YES confirmation and cannot silently change another
        # strategy before a separately versioned causal replay.
        "candidate_bucket_observed": bool(confirmed),
        "candidate_bucket_confirmed": bool(confirmed),
        "intraday_positive_yes_candidate_confirmed": intraday_confirmed,
        "positive_yes_confirmation_status": (
            "PROVEN" if positive_yes_confirmed else "NO_EVIDENCE"
        ),
        "positive_yes_candidate_bucket_confirmed": positive_yes_confirmed,
        "positive_yes_confirmation_reason": (
            "candidate_confirmed_by_finalized_settlement_station_observations"
            if positive_yes_confirmed and station != "HKO" and source_finalized else
            "candidate_confirmed_by_hko_regional_observation_contract"
            if positive_yes_confirmed and station == "HKO" else
            "candidate_confirmed_by_causal_intraday_settlement_station_observations"
            if intraday_confirmed else
            "open_day_daily_summary_is_observation_only_not_positive_yes_proof"
            if open_summary_observation_only else
            "candidate_not_confirmed_by_settlement_station_observations"
        ),
        "positive_yes_confirmation_basis": (
            "wu_station_observations_finalized"
            if positive_yes_confirmed and station != "HKO" and source_finalized else
            "hko_regional_observation_contract"
            if positive_yes_confirmed and station == "HKO" else
            "wu_intraday_settlement_station_observations"
            if intraday_confirmed else
            "wu_daily_summary_open_observation_only"
            if open_summary_observation_only else None
        ),
        "daily_summary_observation_only": open_summary_observation_only,
        # PROVEN means that the candidate matches the causally observed
        # settlement-source value.  It must not be confused with proof of the
        # terminal daily maximum while the provider still marks the day open.
        "confirmation_scope": (
            "provisional_intraday_station_observations"
            if intraday_confirmed and not source_finalized else confirmation_scope
        ),
        "source_finalized": source_finalized,
        "terminal_bucket_guaranteed": bool(confirmed and source_finalized),
        "open_day_revision_risk": bool(
            (confirmed or intraday_confirmed) and not source_finalized
        ),
        "official_history_confirm_status": history_confirm_status,
        "intraday_settlement_station_observation": intraday,
        "decision_influence": False,
    }


def _intraday_settlement_station_candidate_confirmation(
    event: Mapping[str, Any], candidate: Mapping[str, Any],
) -> dict[str, Any]:
    """Revalidate provisional WU station observations inside the money core.

    The collector and atomic passport are evidence carriers, not authorities.
    This boundary independently checks exact station/date/unit/generation,
    source identity, causal clocks and freshness.  The proof may confirm an
    already-selected exact-degree YES candidate, but it may not change the
    ladder surface, current bucket, NO logic or any live path.
    """

    weather = event.get("weather") if isinstance(event.get("weather"), Mapping) else {}
    proof = (
        weather.get("wu_intraday_settlement_station_observation")
        if isinstance(
            weather.get("wu_intraday_settlement_station_observation"), Mapping,
        )
        else {}
    )
    station = str(
        weather.get("settlement_station")
        or weather.get("market_station")
        or event.get("icao")
        or ""
    ).upper()
    market_date = str(event.get("local_date") or "")
    market_unit = str(event.get("market_unit") or "C").upper()
    generation = str(event.get("capture_generation_id") or "")
    captured_at = _time(event.get("captured_at_utc"))
    fetched_at = _time(proof.get("fetched_at_utc"))
    latest_observation_at = _time(proof.get("latest_observation_at_utc"))
    maximum_observed_at = _time(proof.get("station_day_max_observed_at_utc"))
    maximum_first_seen_at = _time(
        proof.get("station_day_max_first_seen_at_utc")
    )
    timezone_name = str(ICAO_TIMEZONES.get(station) or "")
    maximum_matches_local_date = False
    latest_matches_local_date = False
    if timezone_name:
        try:
            zone = ZoneInfo(timezone_name)
            maximum_matches_local_date = bool(
                maximum_observed_at is not None
                and maximum_observed_at.astimezone(zone).date().isoformat()
                == market_date
            )
            latest_matches_local_date = bool(
                latest_observation_at is not None
                and latest_observation_at.astimezone(zone).date().isoformat()
                == market_date
            )
        except (KeyError, ValueError):
            pass
    reasons: list[str] = []
    if not proof:
        reasons.append("intraday_settlement_station_observation_missing")
    if station == "HKO":
        reasons.append("hko_uses_dedicated_observation_contract")
    if proof.get("status") != "PROVEN":
        reasons.append("intraday_observer_status_not_proven")
    if str(proof.get("station") or "").upper() != station:
        reasons.append("intraday_station_mismatch")
    if str(proof.get("local_date") or "") != market_date:
        reasons.append("intraday_local_date_mismatch")
    if not maximum_matches_local_date:
        reasons.append("intraday_maximum_observation_local_date_mismatch")
    if not latest_matches_local_date:
        reasons.append("intraday_latest_observation_local_date_mismatch")
    if str(proof.get("native_unit") or "").upper() != market_unit:
        reasons.append("intraday_market_unit_mismatch")
    if proof.get("query_role") != "settlement":
        reasons.append("intraday_query_role_not_settlement")
    if proof.get("settlement_source_identity_status") != "PROVEN":
        reasons.append("intraday_settlement_identity_not_proven")
    if proof.get("settlement_query_matches_registry") is not True:
        reasons.append("intraday_settlement_registry_match_not_proven")
    if proof.get("collector_code_identity_status") != "PROVEN":
        reasons.append("intraday_collector_code_identity_not_proven")
    collector_hash = str(proof.get("collector_sha256") or "").lower()
    if len(collector_hash) != 64 or any(
        character not in "0123456789abcdef" for character in collector_hash
    ):
        reasons.append("intraday_collector_hash_invalid")
    expected_id = str(proof.get("expected_observation_id") or "").upper()
    observed_ids = {
        str(value or "").upper()
        for value in (proof.get("observation_ids") or [])
        if str(value or "").strip()
    }
    source_passport = market_source_passport(station)
    registry_expected_id = str(
        source_passport.settlement_backend_observation_id
        or source_passport.settlement_station
        or ""
    ).upper()
    registry_expected_name = str(
        source_passport.settlement_backend_observation_name or ""
    ).strip()
    if expected_id != registry_expected_id or not registry_expected_id:
        reasons.append("intraday_expected_identity_not_registry_canonical")
    if not expected_id or observed_ids != {expected_id}:
        reasons.append("intraday_observation_identity_set_not_exact")
    expected_name = str(proof.get("expected_observation_name") or "").strip()
    observed_names = {
        str(value or "").strip()
        for value in (proof.get("observation_names") or [])
        if str(value or "").strip()
    }
    if len(observed_names) != 1:
        reasons.append("intraday_observation_name_set_not_exact")
    if expected_name and observed_names != {expected_name}:
        reasons.append("intraday_observation_name_set_not_exact")
    if registry_expected_name and (
        expected_name != registry_expected_name
        or observed_names != {registry_expected_name}
    ):
        reasons.append("intraday_observation_name_not_registry_canonical")
    if proof.get("provisional_not_final") is not True:
        reasons.append("intraday_provisional_contract_missing")
    if proof.get("decision_influence") is not False:
        reasons.append("intraday_observer_decision_influence_invalid")
    if proof.get("paper_only") is not True:
        reasons.append("intraday_paper_only_contract_missing")
    if proof.get("new_money_authorized") is not False:
        reasons.append("intraday_collector_must_not_authorize_money")
    if proof.get("all_observations_retained") is not True:
        reasons.append("intraday_observation_retention_not_proven")
    coverage = (
        proof.get("collector_coverage")
        if isinstance(proof.get("collector_coverage"), Mapping) else {}
    )
    if coverage.get("schema_version") != "wu_intraday_priority_coverage_v1":
        reasons.append("intraday_priority_coverage_contract_missing")
    if coverage.get("decision_influence") is not False:
        reasons.append("intraday_priority_coverage_influence_invalid")
    if coverage.get("priority_source_status") != "PROVEN":
        reasons.append("intraday_priority_source_not_proven")
    priority_target_count = int(
        _num(coverage.get("priority_target_count")) or 0
    )
    priority_selected_count = int(
        _num(coverage.get("priority_selected_count")) or 0
    )
    priority_overflow_count = int(
        _num(coverage.get("priority_overflow_count")) or 0
    )
    if (
        coverage.get("decision_relevant_coverage_status") != "PROVEN"
        or priority_overflow_count != 0
        or priority_selected_count != priority_target_count
    ):
        reasons.append("intraday_priority_coverage_not_proven")
    if proof.get("captured_with_book") is not True:
        reasons.append("intraday_not_captured_with_book")
    if str(proof.get("capture_generation_id") or "") != generation or not generation:
        reasons.append("intraday_capture_generation_mismatch")
    payload_hash = str(proof.get("source_payload_sha256") or "").lower()
    if len(payload_hash) != 64 or any(
        character not in "0123456789abcdef" for character in payload_hash
    ):
        reasons.append("intraday_source_payload_hash_invalid")
    maximum_payload_hash = str(
        proof.get("station_day_max_source_payload_sha256") or ""
    ).lower()
    if len(maximum_payload_hash) != 64 or any(
        character not in "0123456789abcdef"
        for character in maximum_payload_hash
    ):
        reasons.append("intraday_maximum_source_payload_hash_invalid")
    if int(_num(proof.get("observation_count")) or 0) <= 0:
        reasons.append("intraday_observations_empty")
    if None in {
        captured_at, fetched_at, latest_observation_at,
        maximum_observed_at, maximum_first_seen_at,
    }:
        reasons.append("intraday_causal_time_missing")
    elif not (
        maximum_observed_at <= maximum_first_seen_at <= fetched_at <= captured_at
        and latest_observation_at <= fetched_at
    ):
        reasons.append("intraday_causal_time_order_invalid")
    if captured_at is not None and fetched_at is not None:
        receipt_age = (captured_at - fetched_at).total_seconds() / 60.0
        if receipt_age < -1.0 or receipt_age > 5.0:
            reasons.append("intraday_receipt_not_fresh_at_book_capture")
    else:
        receipt_age = None
    if captured_at is not None and latest_observation_at is not None:
        observation_age = (
            captured_at - latest_observation_at
        ).total_seconds() / 60.0
        if observation_age < -5.0 or observation_age > 90.0:
            reasons.append("intraday_latest_observation_outside_cadence")
    else:
        observation_age = None

    maximum_native = _num(proof.get("station_day_max_native"))
    bucket_value = _num((candidate.get("quote") or {}).get("bucket_market_unit"))
    if maximum_native is None:
        reasons.append("intraday_station_day_max_missing")
    if bucket_value is None:
        reasons.append("candidate_bucket_missing")
    bucket_confirmed = False
    if maximum_native is not None and bucket_value is not None:
        if market_unit == "F":
            rounded = math.floor(maximum_native + 0.5)
            bucket_confirmed = bucket_value <= rounded <= bucket_value + 1.0
        elif str(event.get("bucket_rule") or "") == "one_decimal_floor":
            bucket_confirmed = math.floor(maximum_native) == math.floor(bucket_value)
        else:
            bucket_confirmed = (
                math.floor(maximum_native + 0.5)
                == math.floor(bucket_value + 0.5)
            )
    if not bucket_confirmed:
        reasons.append("candidate_not_confirmed_by_intraday_station_max")

    # A preliminary daily summary remains adverse conflict evidence.  It is
    # never promoted to positive proof, but a different reported bucket must
    # quarantine the intraday candidate instead of being silently ignored.
    summary_c = (
        _num(weather.get("official_history_running_daily_max_c"))
        if weather.get("date_aligned") is True else None
    )
    if summary_c is not None and bucket_value is not None:
        summary_native = (
            summary_c * 9.0 / 5.0 + 32.0 if market_unit == "F" else summary_c
        )
        if market_unit == "F":
            rounded_summary = math.floor(summary_native + 0.5)
            summary_matches = bucket_value <= rounded_summary <= bucket_value + 1.0
        else:
            summary_matches = (
                math.floor(summary_native + 0.5)
                == math.floor(bucket_value + 0.5)
            )
        if not summary_matches:
            reasons.append("open_daily_summary_conflicts_with_intraday_station_max")

    return {
        "schema_version": "wu_intraday_candidate_confirmation_v1",
        "status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "reason": (
            "candidate_confirmed_by_causal_intraday_settlement_station_observations"
            if not reasons else "intraday_settlement_station_proof_not_usable"
        ),
        "rejection_reasons": sorted(set(reasons)),
        "station": station or None,
        "local_date": market_date or None,
        "native_unit": market_unit,
        "station_day_max_native": maximum_native,
        "candidate_bucket_market_unit": bucket_value,
        "candidate_bucket_confirmed": bool(not reasons and bucket_confirmed),
        "latest_observation_age_minutes": (
            round(observation_age, 3) if observation_age is not None else None
        ),
        "receipt_age_minutes_at_book_capture": (
            round(receipt_age, 3) if receipt_age is not None else None
        ),
        "source_payload_sha256": payload_hash or None,
        "collector_sha256": collector_hash or None,
        "station_day_max_source_payload_sha256": (
            maximum_payload_hash or None
        ),
        "capture_generation_id": generation or None,
        "priority_target_count": priority_target_count,
        "priority_selected_count": priority_selected_count,
        "priority_overflow_count": priority_overflow_count,
        "decision_relevant_coverage_status": coverage.get(
            "decision_relevant_coverage_status"
        ),
        "source_finalized": False,
        "terminal_bucket_guaranteed": False,
        "open_day_revision_risk": True,
        "decision_influence": False,
    }


def _time(value: Any) -> datetime | None:
    if isinstance(value, (int, float)) or str(value or "").strip().isdigit():
        try:
            epoch = float(value)
            if epoch > 10_000_000_000:
                epoch /= 1000.0
            return datetime.fromtimestamp(epoch, tz=timezone.utc)
        except (TypeError, ValueError, OSError, OverflowError):
            return None
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _capture_time(event: Mapping[str, Any]) -> datetime | None:
    for quote in _quotes_by_role(event).values():
        parsed = _time(quote.get("captured_at_utc"))
        if parsed is not None:
            return parsed
    return None


def _quotes_by_role(event: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for source in (event.get("ladder_roles"), event.get("strategy_roles")):
        if not isinstance(source, Mapping):
            continue
        for role, quote in source.items():
            if isinstance(quote, Mapping):
                result[str(role)] = dict(quote)
    return result


def _levels(value: Any, *, reverse: bool) -> list[dict[str, float]]:
    rows: list[dict[str, float]] = []
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, Mapping):
            continue
        price, size = _num(item.get("price")), _num(item.get("size"))
        if price is not None and size is not None and 0.0 < price <= 1.0 and size > 0.0:
            rows.append({"price": price, "size": size})
    return sorted(rows, key=lambda item: item["price"], reverse=reverse)


def _buy_from_asks(quote: Mapping[str, Any], budget_usd: float) -> dict[str, Any]:
    remaining = max(float(budget_usd), 0.0)
    spent = shares = 0.0
    levels = _levels(quote.get("asks_top"), reverse=False)
    if not levels:
        ask = _num(quote.get("best_ask"))
        depth = _num(quote.get("ask_depth_usd")) or 0.0
        if ask is not None and depth > 0.0:
            levels = [{"price": ask, "size": depth / ask}]
    for level in levels:
        cost = min(remaining, level["price"] * level["size"])
        spent += cost
        shares += cost / level["price"]
        remaining -= cost
        if remaining <= 1e-12:
            break
    return {
        "fully_filled": remaining <= 1e-12,
        "budget_requested_usd": round(budget_usd, 8),
        "cost_usd": round(spent, 8),
        "shares": round(shares, 8),
        "average_ask": round(spent / shares, 8) if shares else None,
    }


def sell_to_bids(quote: Mapping[str, Any], shares: float) -> dict[str, Any]:
    remaining = max(float(shares), 0.0)
    proceeds = sold = 0.0
    levels = _levels(quote.get("bids_top"), reverse=True)
    if not levels:
        bid = _num(quote.get("best_bid"))
        depth = _num(quote.get("bid_depth_usd")) or 0.0
        if bid is not None and depth > 0.0:
            levels = [{"price": bid, "size": depth / bid}]
    for level in levels:
        quantity = min(remaining, level["size"])
        sold += quantity
        proceeds += quantity * level["price"]
        remaining -= quantity
        if remaining <= 1e-12:
            break
    return {
        "fully_filled": remaining <= 1e-12,
        "shares_requested": round(shares, 8),
        "shares_filled": round(sold, 8),
        "proceeds_usd": round(proceeds, 8),
        "average_bid": round(proceeds / sold, 8) if sold else None,
        "missing_bid": not levels,
    }


def quote_freshness(
    quote: Mapping[str, Any],
    *,
    capture_at: datetime | None,
    max_age_seconds: float = MAX_EXECUTABLE_QUOTE_AGE_SECONDS,
) -> dict[str, Any]:
    observed = next(
        (
            parsed for parsed in (
                _time(quote.get("book_timestamp")),
                _time(quote.get("received_at_utc")),
                _time(quote.get("captured_at_utc")),
            ) if parsed is not None
        ),
        None,
    )
    if observed is None or capture_at is None:
        return {"status": "missing_quote_timestamp", "age_seconds": None}
    age = (capture_at - observed).total_seconds()
    if age < 0:
        return {"status": "future_quote", "age_seconds": round(age, 3)}
    if age > max_age_seconds:
        return {"status": "stale_quote", "age_seconds": round(age, 3)}
    return {"status": "fresh", "age_seconds": round(age, 3)}


def _weather_surface(event: Mapping[str, Any]) -> dict[str, float]:
    rows = ((event.get("probability_surface") or {}).get("rows") or [])
    values: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        label = str(row.get("bucket_label") or "")
        probability = _num(row.get("probability"))
        if label and probability is not None and probability >= 0.0:
            values[label] = probability
    mass = sum(values.values())
    return {label: value / mass for label, value in values.items()} if mass > 0.0 else {}


def build_joint_probability_surface(event: Mapping[str, Any]) -> dict[str, Any]:
    """Blend normalized weather evidence with a normalized executable market prior.

    Calibration sample size controls how much the source model may move away
    from the market prior.  Missing market buckets fall back to weather mass;
    the final surface is normalized exactly once across mutually exclusive
    outcomes.  The formula is shadow-only and explicitly versioned.
    """

    weather = _weather_surface(event)
    ladder = event.get("market_ladder") if isinstance(event.get("market_ladder"), list) else []
    market_raw: dict[str, float] = {}
    for quote in ladder:
        if not isinstance(quote, Mapping) or str(quote.get("side") or "").upper() != "YES":
            continue
        bid, ask = _num(quote.get("best_bid")), _num(quote.get("best_ask"))
        if bid is not None and ask is not None and 0.0 <= bid <= ask <= 1.0:
            market_raw[str(quote.get("bucket_label") or "")] = (bid + ask) / 2.0
    labels = list(weather)
    market_seed = {
        label: market_raw.get(label, weather[label])
        for label in labels
    }
    market_mass = sum(market_seed.values())
    market = {
        label: value / market_mass for label, value in market_seed.items()
    } if market_mass > 0.0 else dict(weather)
    sample_size = int(_num((event.get("model") or {}).get("calibration_sample_size")) or 0)
    weather_weight = min(max(sample_size / 20.0, 0.0), 1.0)
    combined = {
        label: weather_weight * weather[label] + (1.0 - weather_weight) * market.get(label, weather[label])
        for label in labels
    }
    total = sum(combined.values())
    if total > 0.0:
        combined = {label: value / total for label, value in combined.items()}
    return {
        "schema_version": "airport_degree_joint_probability_surface_v1",
        "status": "available" if combined else "NO_EVIDENCE",
        "formula": "normalized_source_surface_blended_with_normalized_market_prior_v1",
        "weather_weight": round(weather_weight, 6),
        "market_weight": round(1.0 - weather_weight, 6),
        "calibration_sample_size": sample_size,
        "rows": [
            {
                "bucket_label": label,
                "weather_probability": round(weather.get(label, 0.0), 8),
                "market_prior_probability": round(market.get(label, 0.0), 8),
                "probability": round(combined[label], 8),
            }
            for label in labels
        ],
        "total_probability_mass": round(sum(combined.values()), 10),
        "mutually_exclusive": True,
        "decision_influence": False,
    }


def _timing_evidence(event: Mapping[str, Any], timing: Mapping[str, Any] | None) -> dict[str, Any]:
    row = timing if isinstance(timing, Mapping) else {}
    capture = _capture_time(event)
    cutoff = _time(row.get("source_cutoff_utc"))
    reasons: list[str] = []
    if not row:
        reasons.append("timing_missing")
    if row and str(row.get("station") or "").upper() != str(event.get("icao") or "").upper():
        reasons.append("timing_station_mismatch")
    if row and str(row.get("local_date") or "") != str(event.get("local_date") or ""):
        reasons.append("timing_date_mismatch")
    if row and cutoff is None:
        reasons.append("timing_source_cutoff_missing")
    elif capture is not None and cutoff is not None and cutoff > capture:
        reasons.append("weather_future_leakage")
    return {
        "status": "causal_available" if not reasons else "NO_EVIDENCE",
        "reasons": sorted(set(reasons)),
        "phase": row.get("phase"),
        "watch_status": row.get("watch_status"),
        "minutes_to_peak": row.get("minutes_to_peak") or {},
        "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        "uncertainty_reasons": row.get("uncertainty_reasons") or [],
        "confidence": row.get("confidence"),
        "sample_count": row.get("sample_count"),
        "city_passport": row.get("city_passport") or {},
        "source_cutoff_utc": row.get("source_cutoff_utc"),
        "decision_influence": False,
    }


def _observer(
    name: str,
    role: str | None,
    observed: bool,
    reasons: list[str],
    evidence: list[str],
) -> dict[str, Any]:
    return {
        "strategy": name,
        "status": "OBSERVED" if observed else "NO_EVIDENCE",
        "candidate_role": role,
        "evidence": evidence,
        "reasons": sorted(set(reasons)),
        "decision_influence": False,
    }


def build_strategy_observations(
    event: Mapping[str, Any],
    timing: Mapping[str, Any] | None,
    *,
    previous_event: Mapping[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    t = _timing_evidence(event, timing)
    weather = event.get("weather") or {}
    current = _num(weather.get("current_temp_c"))
    running = _num(weather.get("running_daily_max_c"))
    phase = str(t.get("phase") or "")
    verdict = str(t.get("fifth_layer_verdict") or "")
    uncertainty = {str(value) for value in t.get("uncertainty_reasons") or []}
    minutes = _num((t.get("minutes_to_peak") or {}).get("p50"))
    source_integrity = source_integrity_observation(event)
    causal = (
        t["status"] == "causal_available"
        and event.get("source_status") == "complete"
        and source_integrity["monetary_status"] == "PROVEN"
    )
    # Remaining time before the climatological peak is context, not proof that
    # the station is warming.  In particular, COOLING_STARTED must never be
    # promoted to a heating signal merely because the clock is still early.
    heating = verdict == "HEATING_CONTINUES"
    before_or_inside = phase in {"BEFORE_EXPECTED_WINDOW", "EXPECTED_PEAK_WINDOW"}
    after = phase == "AFTER_EXPECTED_WINDOW"
    previous_weather = (
        previous_event.get("weather")
        if isinstance((previous_event or {}).get("weather"), Mapping) else {}
    )
    previous_timing = (
        previous_event.get("timing_evidence")
        if isinstance((previous_event or {}).get("timing_evidence"), Mapping) else {}
    )
    previous_current = _num(previous_weather.get("current_temp_c"))
    previous_running = _num(previous_weather.get("running_daily_max_c"))
    previous_verdict = str(previous_timing.get("fifth_layer_verdict") or "")
    previous_uncertainty = {
        str(value) for value in previous_timing.get("uncertainty_reasons") or []
    }
    prior_cooling_or_suppression = bool(
        previous_verdict == "COOLING_STARTED"
        or (
            previous_current is not None
            and previous_running is not None
            and previous_current <= previous_running - 0.5
        )
        or previous_uncertainty & REHEAT_MARKERS
    )
    renewed_warming = bool(
        current is not None
        and previous_current is not None
        and current >= previous_current + 0.2
    )
    reheat_marker = bool(uncertainty & REHEAT_MARKERS) or str(
        t.get("watch_status") or ""
    ) == "REHEATING_EXTENSION"
    # A label is causal only when a prior cooling/suppression observation and
    # a later renewed warming observation both exist.  A marker by itself is
    # retained as context but cannot mislabel continuous heating as reversal.
    reheating = reheat_marker and prior_cooling_or_suppression and renewed_warming
    current_label = str(((_quotes_by_role(event).get("current_yes") or {}).get("bucket_label")) or "")
    previous_label = str((((previous_event or {}).get("current_bucket_label")) or ""))
    roles = _quotes_by_role(event)

    observations: dict[str, dict[str, Any]] = {}
    observations["PRE_HIT_NEXT_YES"] = _observer(
        "PRE_HIT_NEXT_YES", "higher_step_1_yes",
        causal and before_or_inside and heating and roles.get("higher_step_1_yes", {}).get("present") is True,
        [] if causal and before_or_inside and heating else ["next_degree_trajectory_not_confirmed"],
        ["source_aligned_running_max", "peak_window", "heating_trajectory"],
    )
    observations["REHEAT_REVERSAL_YES"] = _observer(
        "REHEAT_REVERSAL_YES", "higher_step_1_yes",
        causal and reheating and heating and roles.get("higher_step_1_yes", {}).get("present") is True,
        [] if causal and reheating and heating else ["reheat_sequence_not_confirmed"],
        ["post_rain_or_cloud_clearing", "renewed_heating", "next_degree_book"],
    )
    observations["CONFIRMED_FACT_LAG_YES"] = _observer(
        "CONFIRMED_FACT_LAG_YES", "current_yes",
        causal and running is not None and roles.get("current_yes", {}).get("present") is True,
        [] if causal and running is not None else ["official_running_max_not_available"],
        ["settlement_source_running_max", "current_bucket_book"],
    )
    rotated = bool(previous_label and current_label and previous_label != current_label)
    observations["OVERSHOOT_ROTATION"] = _observer(
        "OVERSHOOT_ROTATION", "higher_step_1_yes",
        causal and rotated and heating and roles.get("higher_step_1_yes", {}).get("present") is True,
        [] if causal and rotated and heating else ["causal_bucket_rotation_not_observed"],
        ["previous_atomic_generation", "new_current_bucket", "heating_continues"],
    )
    cooling = verdict == "COOLING_STARTED"
    observations["POST_PEAK_UPPER_NO"] = _observer(
        "POST_PEAK_UPPER_NO", "higher_step_1_no",
        causal and after and cooling and not reheating and roles.get("higher_step_1_no", {}).get("present") is True,
        [] if causal and after and cooling and not reheating else ["post_peak_cooling_not_confirmed"],
        ["after_peak_window", "cooling_confirmation", "upper_bucket_no_book"],
    )
    observations["EARLY_FORECAST_VALUE"] = _observer(
        "EARLY_FORECAST_VALUE", None,
        causal and phase == "BEFORE_EXPECTED_WINDOW" and bool(_weather_surface(event)),
        [] if causal and phase == "BEFORE_EXPECTED_WINDOW" else ["early_forecast_window_not_observed"],
        ["source_aligned_forecast_surface", "pre_peak_timing"],
    )
    return observations


def monetary_shadow_contract(
    strategy: str,
    candidate: Mapping[str, Any],
    *,
    timing: Mapping[str, Any],
    source_integrity: Mapping[str, Any],
    surface: Mapping[str, Any],
    event: Mapping[str, Any],
    previous_event: Mapping[str, Any] | None,
    transition_exit_policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Separate retained strategy observations from monetary shadow actions.

    This is deliberately a shadow accounting contract, not a live/order gate.
    Every candidate remains in the event even when it is observation-only.
    """
    reasons: list[str] = []
    phase = str(timing.get("phase") or "")
    verdict = str(timing.get("fifth_layer_verdict") or "")
    economics = candidate.get("economics") or {}
    strategy_horizon = STRATEGY_HORIZONS[strategy]
    exit_policy = dict(transition_exit_policy or {})
    physical_bucket = _same_station_aviation_physical_bucket(event, candidate)
    settlement_confirmation = _settlement_source_candidate_confirmation(
        event, candidate,
    )
    minutes_to_peak = (
        timing.get("minutes_to_peak")
        if isinstance(timing.get("minutes_to_peak"), Mapping) else {}
    )
    p90_minutes = _num(minutes_to_peak.get("p90"))
    candidate_bucket = _num(
        (candidate.get("quote") or {}).get("bucket_market_unit")
    )
    physical_reference_proven = bool(
        physical_bucket.get("status") == "PROVEN"
        and physical_bucket.get("same_station") is True
        and physical_bucket.get("date_aligned") is True
        and physical_bucket.get("context_only") is not True
    )
    physical_max = (
        _num(physical_bucket.get("running_daily_max_market_unit"))
        if physical_reference_proven else None
    )
    risk_reference_source = (
        "same_station_physical_high_water"
        if physical_reference_proven else "no_date_aligned_running_max_reference"
    )
    if physical_max is None:
        weather = (
            event.get("weather")
            if isinstance(event.get("weather"), Mapping) else {}
        )
        date_aligned_reference = weather.get("date_aligned") is True
        is_hko = str(event.get("icao") or "").upper() == "HKO"
        fallback_c = (
            _num(weather.get("hko_running_daily_max_c"))
            if date_aligned_reference and is_hko else
            _num(weather.get("operational_running_daily_max_c"))
            if date_aligned_reference else None
        )
        if fallback_c is None and date_aligned_reference and not is_hko:
            fallback_c = _num(weather.get("running_daily_max_c"))
        physical_max = (
            fallback_c * 9.0 / 5.0 + 32.0
            if fallback_c is not None
            and str(event.get("market_unit") or "C").upper() == "F"
            else fallback_c
        )
        if fallback_c is not None:
            risk_reference_source = (
                "hko_running_max_context"
                if is_hko else "operational_running_max_context"
            )
    candidate_gap = (
        candidate_bucket - physical_max
        if candidate_bucket is not None and physical_max is not None else None
    )
    if strategy == "CONFIRMED_FACT_LAG_YES":
        confirmation_proven = bool(
            settlement_confirmation.get("positive_yes_confirmation_status")
            == "PROVEN"
            and settlement_confirmation.get(
                "positive_yes_candidate_bucket_confirmed"
            ) is True
        )
        open_day_revision_risk = bool(
            confirmation_proven
            and settlement_confirmation.get("open_day_revision_risk")
        )
        strategy_risk = {
            "status": "PROVEN" if confirmation_proven else "NO_EVIDENCE",
            "risk_class": (
                "OPEN_DAY_RUNNING_MAX_REVISION"
                if open_day_revision_risk else
                "OPEN_DAY_DAILY_SUMMARY_OBSERVATION_ONLY"
                if settlement_confirmation.get(
                    "daily_summary_observation_only"
                ) is True else
                "FINALIZED_DAILY_MAX" if settlement_confirmation.get(
                    "source_finalized"
                ) is True else "SOURCE_BUCKET_NOT_CONFIRMED"
            ),
            "risk_present": (
                open_day_revision_risk if confirmation_proven else None
            ),
            "confirmation_scope": settlement_confirmation.get(
                "confirmation_scope"
            ),
            "source_finalized": settlement_confirmation.get(
                "source_finalized"
            ),
            "terminal_bucket_guaranteed": settlement_confirmation.get(
                "terminal_bucket_guaranteed"
            ),
            "forward_revision_probability_status": (
                "NO_EVIDENCE"
                if open_day_revision_risk or not confirmation_proven
                else "NOT_APPLICABLE"
            ),
            "reason": "open_day_max_can_be_revised_before_official_final"
            if open_day_revision_risk else
            "open_day_daily_summary_cannot_confirm_positive_exact_degree_yes"
            if settlement_confirmation.get(
                "daily_summary_observation_only"
            ) is True else
            "official_daily_max_is_finalized" if settlement_confirmation.get(
                "source_finalized"
            ) is True else "candidate_not_confirmed_by_settlement_source",
            "decision_influence": False,
        }
    elif strategy == "POST_PEAK_UPPER_NO":
        strategy_risk = {
            "status": "NO_EVIDENCE",
            "risk_class": "POST_PEAK_LATE_CROSS",
            "risk_present": True,
            "candidate_gap_market_units": (
                round(candidate_gap, 4) if candidate_gap is not None else None
            ),
            "running_max_reference_market_unit": physical_max,
            "running_max_reference_source": risk_reference_source,
            "minutes_to_p90": p90_minutes,
            "minutes_after_p90": (
                round(-p90_minutes, 4)
                if p90_minutes is not None and p90_minutes <= 0.0 else None
            ),
            "candidate_already_reached": physical_bucket.get(
                "candidate_bucket_physically_reached"
            ),
            "late_cross_probability_status": "NO_EVIDENCE",
            "reason": "post_peak_next_degree_cross_probability_not_calibrated",
            "decision_influence": False,
        }
    else:
        strategy_risk = {
            "status": "NOT_APPLICABLE",
            "risk_class": None,
            "risk_present": False,
            "reason": "no_current_strategy_specific_risk_contract",
            "decision_influence": False,
        }

    if source_integrity.get("monetary_status") != "PROVEN":
        reasons.append("source_integrity_not_proven")
    if timing.get("status") != "causal_available":
        reasons.append("causal_timing_not_available")
    if surface.get("status") != "available":
        reasons.append("probability_surface_not_available")
    if int(surface.get("calibration_sample_size") or 0) <= 0:
        reasons.append("probability_surface_not_calibrated")
    calibration_compatibility = (
        (event.get("model") or {}).get("calibration_compatibility") or {}
    )
    if calibration_compatibility.get("status") != "PROVEN":
        reasons.append("calibration_model_horizon_compatibility_not_proven")
    if economics.get("entry_status") != "executable":
        reasons.append("entry_not_executable")
    # An ask-only quote is retained as settlement research, but is not a
    # reversible paper trade and therefore cannot open/replace money.
    if economics.get("exit_status") != "executable":
        reasons.append("real_exit_not_executable")

    # p10 is the start of the expected peak window, not an entry deadline.
    # Captures before p10 are valuable forecast observations, but they must not
    # move shadow money.  The former two-hour exception allowed KSEA to open
    # 78 minutes before p10 while the day still had substantial heating time.
    # Keep the evidence, and require the monetary action to wait for the
    # station-specific expected window.
    inside_peak_window = phase == "EXPECTED_PEAK_WINDOW"

    if strategy == "EARLY_FORECAST_VALUE":
        reasons.append("forecast_only_requires_causal_forward_calibration")
    elif strategy == "PRE_HIT_NEXT_YES":
        if verdict != "HEATING_CONTINUES":
            reasons.append("heating_not_confirmed")
        if not inside_peak_window:
            reasons.append("too_early_for_transition_money")
    elif strategy == "REHEAT_REVERSAL_YES":
        if verdict != "HEATING_CONTINUES":
            reasons.append("reheating_not_confirmed")
        if not inside_peak_window:
            reasons.append("reheat_outside_transition_window")
    elif strategy == "CONFIRMED_FACT_LAG_YES":
        # Reaching an exact bucket early does not prove the final daily maximum
        # will stop there.  Exact-bucket money waits for post-peak cooling.
        if not (phase == "AFTER_EXPECTED_WINDOW" and verdict == "COOLING_STARTED"):
            reasons.append("exact_bucket_can_still_overshoot")
        if not settlement_confirmation[
            "positive_yes_candidate_bucket_confirmed"
        ]:
            reasons.append("settlement_source_candidate_bucket_not_confirmed")
        if (
            settlement_confirmation.get("daily_summary_observation_only") is True
            and (
                settlement_confirmation.get(
                    "intraday_settlement_station_observation"
                ) or {}
            ).get("status") != "PROVEN"
        ):
            reasons.append(
                "open_day_daily_summary_not_station_observation_proof"
            )
    elif strategy == "OVERSHOOT_ROTATION":
        if verdict != "HEATING_CONTINUES":
            reasons.append("continued_heating_not_confirmed")
        if not inside_peak_window:
            reasons.append("rotation_outside_transition_window")
        if previous_event is None:
            reasons.append("previous_generation_missing")
    elif strategy == "POST_PEAK_UPPER_NO":
        if not (phase == "AFTER_EXPECTED_WINDOW" and verdict == "COOLING_STARTED"):
            reasons.append("post_peak_cooling_not_confirmed")
        if physical_bucket["candidate_bucket_physically_reached"]:
            reasons.append("same_station_physical_max_reached_candidate_bucket")
        # The settlement-station daily summary is an independent same-day
        # observation.  When it already reports the exact candidate bucket,
        # an upper-bucket NO cannot be treated as eligible merely because the
        # faster current/METAR high-water started later or missed that print.
        # Open-day rows can still be revised, so the observation is retained
        # and quarantined from money rather than promoted to terminal truth.
        if settlement_confirmation["candidate_bucket_confirmed"]:
            reasons.append(
                "settlement_source_candidate_bucket_reached"
            )

    # PRE_HIT/REHEAT/OVERSHOOT evidence describes a path event: the next
    # degree may be reached while heating continues.  A Polymarket YES token,
    # however, settles on the *terminal exact daily maximum*.  The two
    # probabilities are not interchangeable.  Until a causal exit policy is
    # independently replayed and explicitly supplied, retain the complete
    # observation/book but quarantine it from shadow money.
    if strategy in TRANSITION_STRATEGIES:
        policy_proven = transition_exit_policy_proven(exit_policy)
        if not policy_proven:
            reasons.append("transition_exit_policy_not_causally_proven")

    return {
        "contract_version": MONEY_CONTRACT_VERSION,
        "status": "ELIGIBLE" if not reasons else "OBSERVATION_ONLY",
        "reasons": sorted(set(reasons)),
        "strategy_horizon": strategy_horizon,
        "probability_semantics": (
            "terminal_exact_bucket_probability"
            if strategy_horizon == "FINAL_DAILY_MAX_SETTLEMENT"
            else "transition_probability_not_yet_calibrated"
        ),
        "transition_exit_policy": {
            "status": exit_policy.get("status") or "NO_EVIDENCE",
            "version": exit_policy.get("version"),
            "replay_report_sha256": exit_policy.get("replay_report_sha256"),
        } if strategy in TRANSITION_STRATEGIES else None,
        "same_station_physical_bucket": physical_bucket,
        "settlement_source_candidate_confirmation": settlement_confirmation,
        "strategy_risk_diagnostics": strategy_risk,
        "all_observations_retained": True,
        "live_orders_allowed": False,
        "decision_influence": False,
    }


def execution_economics(
    quote: Mapping[str, Any],
    *,
    probability: float | None,
    stake_usd: float,
    fee_rate: float,
    capture_at: datetime | None,
    max_shares: float = DEFAULT_MAX_SHARES_PER_POSITION,
) -> dict[str, Any]:
    freshness = quote_freshness(quote, capture_at=capture_at)
    best_ask = _num(quote.get("best_ask"))
    sized_budget = min(
        float(stake_usd),
        max(float(max_shares), 0.0) * best_ask,
    ) if best_ask is not None else float(stake_usd)
    fill = _buy_from_asks(quote, sized_budget)
    rejection = None
    if quote.get("fetch_status") != "ok":
        rejection = "book_fetch_failed"
    elif freshness["status"] != "fresh":
        rejection = freshness["status"]
    elif not fill["fully_filled"]:
        rejection = "insufficient_ask_depth"
    average_ask = _num(fill.get("average_ask"))
    if rejection is None and (average_ask is None or not 0.0 < average_ask < 1.0):
        rejection = "missing_or_invalid_ask"
    shares = _num(fill.get("shares")) if rejection is None else None
    principal = _num(fill.get("cost_usd")) if shares is not None else None
    entry_fee = taker_fee(shares or 0.0, average_ask or 0.0, fee_rate)
    exit_fill = sell_to_bids(quote, shares or 0.0)
    exit_bid = _num(exit_fill.get("average_bid"))
    exit_fee = taker_fee(shares or 0.0, exit_bid or 0.0, fee_rate) if exit_fill["fully_filled"] else None
    expected_pnl = (
        probability * shares - principal - entry_fee
        if probability is not None and shares is not None and principal is not None else None
    )
    immediate_pnl = (
        float(exit_fill["proceeds_usd"]) - principal - entry_fee - float(exit_fee or 0.0)
        if rejection is None and principal is not None and exit_fill["fully_filled"] else None
    )
    return {
        "entry_status": "executable" if rejection is None else "not_executable",
        "entry_rejection": rejection,
        "allocation_cap_usd": stake_usd,
        "max_shares_per_position": max_shares,
        "allocated_stake_usd": principal,
        "size_status": "share_capped" if sized_budget + 1e-12 < stake_usd else "full_budget",
        "freshness": freshness,
        "fill": fill,
        "shares": shares,
        "entry_fee_usd": entry_fee,
        "exit_status": (
            "unavailable_without_entry" if shares is None else
            "executable" if exit_fill["fully_filled"] else
            "missing_bid" if exit_fill["missing_bid"] else
            "insufficient_bid_depth"
        ),
        "immediate_exit": exit_fill,
        "exit_fee_usd": exit_fee,
        "spread": quote.get("spread"),
        "expected_settlement_pnl_usd": round(expected_pnl, 8) if expected_pnl is not None else None,
        "immediate_exit_pnl_usd": round(immediate_pnl, 8) if immediate_pnl is not None else None,
        "break_even_probability": round((float(principal or 0.0) + entry_fee) / shares, 8) if shares else None,
        "decision_influence": False,
    }


def _probabilities(
    surface: Mapping[str, Any], *, field: str = "probability",
) -> dict[str, float]:
    return {
        str(row.get("bucket_label") or ""): float(row.get(field) or 0.0)
        for row in surface.get("rows") or [] if isinstance(row, Mapping)
    }


def _full_yes_ladder(event: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        dict(quote)
        for quote in event.get("market_ladder") or []
        if isinstance(quote, Mapping)
        and str(quote.get("side") or "").upper() == "YES"
    ]


def build_airport_transition_event(
    event: Mapping[str, Any],
    *,
    peak_timing: Mapping[str, Any] | None,
    previous_event: Mapping[str, Any] | None = None,
    stake_usd: float = 1.0,
    fee_rate: float = 0.05,
    decision_at: datetime | None = None,
    transition_exit_policy: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    surface = build_joint_probability_surface(event)
    source_integrity = source_integrity_observation(event)
    # Degree choice is based on the weather surface.  The blended/market
    # surface remains an observation and the book remains the execution
    # boundary, but neither may silently choose the physical outcome.
    probabilities = _probabilities(surface, field="weather_probability")
    market_probabilities = _probabilities(surface, field="market_prior_probability")
    roles = _quotes_by_role(event)
    observers = build_strategy_observations(event, peak_timing, previous_event=previous_event)
    capture = _capture_time(event)
    decision_time = decision_at or capture
    candidates: list[dict[str, Any]] = []
    for strategy in STRATEGIES:
        observation = observers[strategy]
        quote_options: list[tuple[str | None, Mapping[str, Any]]] = []
        if strategy == "EARLY_FORECAST_VALUE":
            # Early in the day, the forecast mode can be more than two
            # degrees above the running maximum.  Evaluate every listed YES
            # bucket instead of selecting the best of a truncated corridor.
            quote_options = [
                (str(quote.get("role") or "full_ladder_yes"), quote)
                for quote in _full_yes_ladder(event)
            ]
        else:
            role = observation.get("candidate_role")
            quote = roles.get(str(role)) if role else None
            if isinstance(quote, Mapping):
                quote_options = [(str(role), quote)]
        strategy_candidates = []
        for role, quote in quote_options:
            if not isinstance(quote, Mapping) or quote.get("present") is not True:
                continue
            label = str(quote.get("bucket_label") or "")
            yes_probability = probabilities.get(label)
            probability = (
                None if yes_probability is None else 1.0 - yes_probability
                if str(quote.get("side") or "YES").upper() == "NO" else yes_probability
            )
            economics = execution_economics(
                quote, probability=probability, stake_usd=stake_usd,
                fee_rate=fee_rate, capture_at=decision_time,
            )
            strategy_candidates.append({
                "strategy": strategy,
                "role": role,
                "token_id": quote.get("token_id"),
                "bucket_label": label,
                "side": quote.get("side"),
                "probability": probability,
                "weather_probability": probability,
                "strategy_horizon": STRATEGY_HORIZONS[strategy],
                "probability_semantics": "terminal_exact_bucket_probability",
                "market_prior_probability": market_probabilities.get(label),
                "quote": dict(quote),
                "economics": economics,
                "observer_status": observation["status"],
                "decision_influence": False,
            })
            strategy_candidates[-1]["monetary_shadow_contract"] = monetary_shadow_contract(
                strategy,
                strategy_candidates[-1],
                timing=_timing_evidence(event, peak_timing),
                source_integrity=source_integrity,
                surface=surface,
                event=event,
                previous_event=previous_event,
                transition_exit_policy=transition_exit_policy,
            )
        if strategy_candidates:
            if strategy == "EARLY_FORECAST_VALUE":
                # Degree selection is meteorological.  A one-tick tail must
                # not win merely because dividing a small stake by a tiny ask
                # creates a large nominal share count.  Economics is applied
                # only after the most weather-supported degree is fixed.
                candidate = max(
                    strategy_candidates,
                    key=lambda row: (
                        row["probability"]
                        if row.get("probability") is not None else -math.inf,
                        row["economics"].get("expected_settlement_pnl_usd")
                        if row["economics"].get("expected_settlement_pnl_usd") is not None
                        else -math.inf,
                    ),
                )
                candidate["degree_selection_basis"] = "highest_weather_probability"
                candidate["price_used_for_degree_selection"] = False
            else:
                candidate = max(
                    strategy_candidates,
                    key=lambda row: (
                        row["economics"].get("expected_settlement_pnl_usd")
                        if row["economics"].get("expected_settlement_pnl_usd") is not None
                        else -math.inf
                    ),
                )
            candidates.append(candidate)
            observation["candidate"] = candidate
        else:
            observation["candidate"] = None
            if observation["status"] == "OBSERVED":
                observation["status"] = "NO_EVIDENCE"
                observation["reasons"] = sorted(set([*observation["reasons"], "candidate_book_missing"]))

    eligible = [
        row for row in candidates
        if row["observer_status"] == "OBSERVED"
        and (row.get("monetary_shadow_contract") or {}).get("status") == "ELIGIBLE"
        and row["economics"]["entry_status"] == "executable"
        and (row["economics"].get("expected_settlement_pnl_usd") or 0.0) > 0.0
    ]
    selected = max(
        eligible,
        key=lambda row: (
            # Select the physical outcome first.  A one-tick tail can no
            # longer beat the best-supported degree merely by producing many
            # cheap shares; executable economics only breaks probability ties.
            row.get("probability")
            if row.get("probability") is not None else -math.inf,
            row["economics"]["expected_settlement_pnl_usd"],
            -(row["economics"]["fill"].get("average_ask") or 1.0),
            row["strategy"],
        ),
        default=None,
    )
    current_label = str((roles.get("current_yes") or {}).get("bucket_label") or "") or None
    timing_evidence = _timing_evidence(event, peak_timing)
    city_weather_adaptation = build_city_weather_adaptation_shadow(
        event, timing_evidence, previous_event,
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "icao": event.get("icao"),
        "city": event.get("city"),
        "local_date": event.get("local_date"),
        "event_slug": event.get("event_slug"),
        "capture_generation_id": next(
            (quote.get("capture_generation_id") for quote in roles.values() if quote.get("capture_generation_id")),
            None,
        ),
        "captured_at_utc": capture.isoformat() if capture else None,
        "decision_at_utc": decision_time.isoformat() if decision_time else None,
        "capture_age_at_decision_seconds": (
            round((decision_time - capture).total_seconds(), 3)
            if decision_time is not None and capture is not None else None
        ),
        "source_status": event.get("source_status"),
        "source_integrity": source_integrity,
        "weather": event.get("weather"),
        "intraday_source_row_consistency": event.get(
            "intraday_source_row_consistency"
        ),
        "model": event.get("model"),
        "timing_evidence": timing_evidence,
        "city_weather_adaptation_shadow": city_weather_adaptation,
        "current_bucket_label": current_label,
        "ladder_roles": {
            role: dict(quote)
            for role, quote in roles.items()
        },
        "joint_probability_surface": surface,
        "strategy_observations": observers,
        "strategy_candidates": candidates,
        "single_monetary_shadow_selection": selected,
        "selection_status": (
            "selected" if selected is not None else
            "OBSERVATION_ONLY" if any(
                row.get("status") == "OBSERVED" for row in observers.values()
            ) else "NO_EVIDENCE"
        ),
        "selection_formula": "six_observers_horizon_separated_causal_money_contract_v10",
        "all_observations_retained": True,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "safety": {
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
