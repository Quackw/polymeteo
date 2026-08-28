"""Read-only adapters from existing Polymeteo evidence into V2 rows.

The adapter accepts a complete station-max-jump atomic evidence bundle.  It
does not calculate a market token from a temperature: exact-next identity is
accepted only from the bundle's explicit ``higher_step_1_yes`` role, tied to
the same station, local date, and capture generation as the reached event.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

from core.transition_exact_next_semantics_v1 import exact_next_matches_request
from core.transition_market_interval_v1 import (
    SCHEMA_VERSION as MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION,
    bucket_identity_matches,
    value_in_bucket_interval,
)
from core.transition_reached_advance_v1 import build_reached_advance

from core.transition_dataset_v2 import DatasetResult, build_dataset_row, parse_time


BUNDLE_SCHEMA = "station_max_jump_atomic_evidence_bundle_v1"
REQUEST_SCHEMA = "station_max_jump_atomic_request_v1"
def _reject(reason: str) -> DatasetResult:
    return DatasetResult("REJECTED", reason)


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _season(local_date: str) -> str | None:
    try:
        month = int(local_date.split("-")[1])
    except (IndexError, TypeError, ValueError):
        return None
    if month in {12, 1, 2}:
        return "DJF"
    if month in {3, 4, 5}:
        return "MAM"
    if month in {6, 7, 8}:
        return "JJA"
    return "SON"


def _celsius(value: Any, unit: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if str(unit).upper() == "C":
        return number
    if str(unit).upper() == "F":
        return (number - 32.0) * 5.0 / 9.0
    return None


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def _add_feature(
    features: list[dict[str, Any]], *, name: str, value: Any,
    observed_at: Any, known_at: Any, decision_at: datetime,
    provenance: str, evidence_grade: str = "PROVEN",
) -> None:
    observed = parse_time(observed_at)
    known = parse_time(known_at)
    if value is None or observed is None or known is None:
        return
    if observed > known or known > decision_at:
        return
    features.append({
        "name": name,
        "value": value,
        "observed_at_utc": observed.isoformat(),
        "known_at_utc": known.isoformat(),
        "provenance": provenance,
        "evidence_grade": evidence_grade,
    })


def _derived_event_features(
    *, bundle: Mapping[str, Any], event: Mapping[str, Any],
    decision_at: datetime,
) -> list[dict[str, Any]]:
    features: list[dict[str, Any]] = []
    decision_iso = decision_at.isoformat()
    weather = _mapping(event.get("weather"))
    aviation = _mapping(weather.get("aviation_context"))
    aviation_observed = aviation.get("observation_utc")
    _add_feature(
        features, name="cloud", value=aviation.get("cloud_cover_category"),
        observed_at=aviation_observed, known_at=decision_iso,
        decision_at=decision_at, provenance="atomic_event.aviation_context",
    )
    _add_feature(
        features, name="precipitation", value=aviation.get("phenomena"),
        observed_at=aviation_observed, known_at=decision_iso,
        decision_at=decision_at, provenance="atomic_event.aviation_context",
    )
    wind = {
        "speed_knots": aviation.get("wind_speed_knots"),
        "gust_knots": aviation.get("wind_gust_knots"),
        "direction_deg": aviation.get("wind_direction_deg"),
    }
    if any(value is not None for value in wind.values()):
        _add_feature(
            features, name="wind", value=wind, observed_at=aviation_observed,
            known_at=decision_iso, decision_at=decision_at,
            provenance="atomic_event.aviation_context",
        )

    source_observed = weather.get("source_observed_at_utc")
    source_known = weather.get("source_snapshot_utc")
    _add_feature(
        features, name="source_freshness",
        value={
            "age_minutes": weather.get("source_age_minutes"),
            "status": weather.get("source_status"),
        },
        observed_at=source_observed, known_at=source_known,
        decision_at=decision_at, provenance="atomic_event.weather_source_clock",
    )

    timing = _mapping(bundle.get("peak_timing_snapshot"))
    if timing.get("status") == "PROVEN":
        timing_observed = timing.get("source_cutoff_utc")
        timing_known = timing.get("as_of_utc")
        _add_feature(
            features, name="time_to_peak", value=timing.get("minutes_to_peak"),
            observed_at=timing_observed, known_at=timing_known,
            decision_at=decision_at, provenance="peak_timing_snapshot_v1",
        )
        _add_feature(
            features, name="position_in_peak_window", value=timing.get("phase"),
            observed_at=timing_observed, known_at=timing_known,
            decision_at=decision_at, provenance="peak_timing_snapshot_v1",
        )

    model = _mapping(event.get("model"))
    run_provenance = _mapping(model.get("forecast_run_provenance"))
    generated = [
        parse_time(_mapping(value).get("generated_at_utc"))
        for value in run_provenance.values()
    ]
    generated = [value for value in generated if value is not None]
    if generated:
        latest_generated = max(generated)
        earliest_cycle = min(
            (parse_time(_mapping(value).get("cycle_utc")) for value in run_provenance.values()),
            default=None,
            key=lambda value: value or decision_at,
        )
        observed_clock = earliest_cycle or latest_generated
        values = model.get("values_c")
        numeric_values = [float(value) for value in values] if isinstance(values, list) else []
        forecast_mean = model.get("forecast_mean_c")
        _add_feature(
            features, name="forecast_tmax", value=forecast_mean,
            observed_at=observed_clock, known_at=latest_generated,
            decision_at=decision_at, provenance="atomic_event.model",
        )
        if numeric_values:
            _add_feature(
                features, name="forecast_range",
                value={"low_c": min(numeric_values), "high_c": max(numeric_values)},
                observed_at=observed_clock, known_at=latest_generated,
                decision_at=decision_at, provenance="atomic_event.model",
            )
            _add_feature(
                features, name="model_disagreement",
                value=max(numeric_values) - min(numeric_values),
                observed_at=observed_clock, known_at=latest_generated,
                decision_at=decision_at, provenance="atomic_event.model",
            )
        _add_feature(
            features, name="forecast_age",
            value=(decision_at - latest_generated).total_seconds(),
            observed_at=latest_generated, known_at=latest_generated,
            decision_at=decision_at, provenance="atomic_event.model_clock",
        )
        running_max_c = weather.get("running_daily_max_c")
        try:
            forecast_delta = float(forecast_mean) - float(running_max_c)
        except (TypeError, ValueError):
            forecast_delta = None
        _add_feature(
            features, name="forecast_minus_observed", value=forecast_delta,
            observed_at=source_observed, known_at=decision_iso,
            decision_at=decision_at, provenance="atomic_event.model_minus_weather",
        )

    intraday = _mapping(weather.get("wu_intraday_settlement_station_observation"))
    fetched = intraday.get("fetched_at_utc")
    normalized = intraday.get("normalized_observations")
    normalized = normalized if isinstance(normalized, list) else []
    sequence_provenance = "wu_intraday.normalized_observations"
    sequence_grade = "PROVEN" if (
        intraday.get("payload_quality_status") == "PROVEN"
        and intraday.get("settlement_source_identity_status") == "PROVEN"
    ) else "PARTIAL"
    if not normalized:
        request = _mapping(bundle.get("request"))
        request_sequence = request.get("causal_temperature_sequence")
        if (
            request.get("causal_temperature_sequence_status") == "PROVEN"
            and isinstance(request_sequence, list)
        ):
            normalized = request_sequence
            fetched = request.get("captured_at_utc")
            sequence_provenance = "atomic_request.same_station_aviation_sequence"
            sequence_grade = "PROVEN"
    causal_sequence = []
    for item in normalized:
        item = _mapping(item)
        observed = parse_time(item.get("observed_at_utc"))
        if observed is None or observed > decision_at or item.get("temp_native") is None:
            continue
        causal_sequence.append({
            "observed_at_utc": observed.isoformat(),
            "observed_at_local": item.get("observed_at_local"),
            "temp_native": item.get("temp_native"),
            "native_unit": item.get("native_unit"),
        })
    causal_sequence.sort(key=lambda item: item["observed_at_utc"])
    if causal_sequence:
        latest = causal_sequence[-1]
        grade = sequence_grade
        _add_feature(
            features, name="recent_temperature_sequence",
            value=causal_sequence[-6:], observed_at=latest["observed_at_utc"],
            known_at=fetched, decision_at=decision_at,
            provenance=sequence_provenance,
            evidence_grade=grade,
        )
        _add_feature(
            features, name="local_time", value=latest.get("observed_at_local"),
            observed_at=latest["observed_at_utc"], known_at=fetched,
            decision_at=decision_at, provenance=sequence_provenance,
            evidence_grade=grade,
        )
        if len(causal_sequence) >= 2:
            previous = causal_sequence[-2]
            delta_hours = (
                parse_time(latest["observed_at_utc"]) - parse_time(previous["observed_at_utc"])
            ).total_seconds() / 3600.0
            velocity = (
                (float(latest["temp_native"]) - float(previous["temp_native"])) / delta_hours
                if delta_hours > 0 else None
            )
            _add_feature(
                features, name="heating_velocity", value=velocity,
                observed_at=latest["observed_at_utc"], known_at=fetched,
                decision_at=decision_at, provenance="derived_from_causal_sequence",
                evidence_grade=grade,
            )
            prior_values = [
                float(item["temp_native"]) for item in causal_sequence[:-1]
            ]
            prior_high = max(prior_values)
            prior_high_item = next(
                item for item in reversed(causal_sequence[:-1])
                if float(item["temp_native"]) == prior_high
            )
            seconds_since_prior_high = (
                parse_time(latest["observed_at_utc"])
                - parse_time(prior_high_item["observed_at_utc"])
            ).total_seconds()
            _add_feature(
                features, name="time_since_last_high",
                value=seconds_since_prior_high,
                observed_at=latest["observed_at_utc"], known_at=fetched,
                decision_at=decision_at, provenance="derived_from_causal_sequence",
                evidence_grade=grade,
            )
        if len(causal_sequence) >= 3:
            first, middle, latest_three = causal_sequence[-3:]
            first_time = parse_time(first["observed_at_utc"])
            middle_time = parse_time(middle["observed_at_utc"])
            latest_time = parse_time(latest_three["observed_at_utc"])
            first_hours = (middle_time - first_time).total_seconds() / 3600.0
            second_hours = (latest_time - middle_time).total_seconds() / 3600.0
            if first_hours > 0 and second_hours > 0:
                first_velocity = (
                    float(middle["temp_native"]) - float(first["temp_native"])
                ) / first_hours
                second_velocity = (
                    float(latest_three["temp_native"])
                    - float(middle["temp_native"])
                ) / second_hours
                acceleration = (
                    second_velocity - first_velocity
                ) / ((first_hours + second_hours) / 2.0)
                _add_feature(
                    features, name="heating_acceleration", value=acceleration,
                    observed_at=latest_three["observed_at_utc"], known_at=fetched,
                    decision_at=decision_at,
                    provenance="derived_from_causal_sequence",
                    evidence_grade=grade,
                )
        recent_values = [float(item["temp_native"]) for item in causal_sequence[-6:]]
        high = max(recent_values)
        _add_feature(
            features, name="number_of_recent_highs",
            value=sum(value == high for value in recent_values),
            observed_at=latest["observed_at_utc"], known_at=fetched,
            decision_at=decision_at, provenance="derived_from_causal_sequence",
            evidence_grade=grade,
        )

    passport_context = _mapping(
        _mapping(bundle.get("atomic_probability_passport")).get("city_passport_v2_context")
    )
    passport = _mapping(passport_context.get("passport"))
    passport_known = passport_context.get("captured_at_utc")
    if passport:
        _add_feature(
            features, name="city_passport_features", value=passport,
            observed_at=passport_known, known_at=passport_known,
            decision_at=decision_at, provenance="city_passport_v2_context",
            evidence_grade="PARTIAL",
        )
        claims = _mapping(passport.get("claims"))
        for feature_name, claim_name in (
            ("historical_reversal_context", "historical_reversals"),
            ("historical_reheat_context", "historical_reached_next"),
        ):
            claim = _mapping(claims.get(claim_name))
            _add_feature(
                features, name=feature_name, value=claim.get("value"),
                observed_at=passport_known, known_at=passport_known,
                decision_at=decision_at, provenance=f"city_passport.{claim_name}",
                evidence_grade=str(claim.get("evidence_grade") or "NO_EVIDENCE"),
            )
    return features


def adapt_station_max_jump_bundle(
    bundle: Mapping[str, Any], *, decision_at_utc: str | None = None,
) -> DatasetResult:
    """Freeze one reached→exact-next row from a proven atomic bundle.

    This is deliberately strict about identity and deliberately permissive
    about economics: it creates no proposal, entry, owner, or position.
    """

    if bundle.get("schema_version") != BUNDLE_SCHEMA:
        return _reject("ADAPTER_ATOMIC_BUNDLE_SCHEMA_MISMATCH")
    request = _mapping(bundle.get("request"))
    if request.get("schema_version") != REQUEST_SCHEMA:
        return _reject("ADAPTER_ATOMIC_REQUEST_SCHEMA_MISMATCH")
    safety = _mapping(bundle.get("safety"))
    if not (
        safety.get("paper_only") is True
        and safety.get("shadow_only") is True
        and safety.get("decision_influence") is False
        and safety.get("orders_sent") is False
    ):
        return _reject("ADAPTER_ATOMIC_SAFETY_NOT_PROVEN")
    validation = _mapping(bundle.get("validation"))
    if validation.get("status") != "PROVEN" or validation.get("reasons"):
        return _reject("ADAPTER_ATOMIC_VALIDATION_NOT_PROVEN")

    passport = _mapping(bundle.get("atomic_probability_passport"))
    generation = str(passport.get("capture_generation_id") or "")
    events = passport.get("events")
    if not generation or not isinstance(events, list) or len(events) != 1:
        return _reject("ADAPTER_ATOMIC_EVENT_MISSING_OR_DUPLICATE")
    event = _mapping(events[0])
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    if (
        not station
        or not local_date
        or str(event.get("icao") or "").upper() != station
        or str(event.get("local_date") or "") != local_date
    ):
        return _reject("ADAPTER_ATOMIC_STATION_DATE_MISMATCH")
    if str(event.get("capture_generation_id") or "") != generation:
        return _reject("ADAPTER_ATOMIC_GENERATION_MISMATCH")
    if event.get("source_status") != "complete":
        return _reject("ADAPTER_ATOMIC_SOURCE_INCOMPLETE")

    # The atomic worker may legitimately finish after another station maximum
    # has already superseded the triggering request.  Such a bundle remains
    # valid evidence, but it is not a causal row for the older reached state.
    request_reached_c = _celsius(
        request.get("new_max_native"), request.get("native_unit")
    )
    event_running_max_c = _mapping(event.get("weather")).get("running_daily_max_c")
    try:
        event_running_max_c = float(event_running_max_c)
    except (TypeError, ValueError):
        event_running_max_c = None
    interval_request = (
        request.get("transition_identity_schema_version")
        == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
    )
    reached_superseded = (
        not value_in_bucket_interval(event_running_max_c, request.get("reached_bucket"))
        if interval_request and event_running_max_c is not None
        else (
            request_reached_c is not None
            and event_running_max_c is not None
            and event_running_max_c > request_reached_c + 0.05
        )
    )
    if (
        request_reached_c is not None
        and event_running_max_c is not None
        and reached_superseded
    ):
        return _reject("REACHED_SUPERSEDED_BEFORE_ATOMIC_BOOK")

    roles = _mapping(event.get("ladder_roles"))
    next_role = _mapping(roles.get("higher_step_1_yes"))
    if (
        next_role.get("present") is not True
        and next_role.get("status") == "market_bucket_not_listed"
    ):
        return _reject("TRANSITION_EXACT_NEXT_MARKET_MISSING")
    if (
        next_role.get("present") is not True
        or next_role.get("side") != "YES"
        or str(next_role.get("capture_generation_id") or "") != generation
    ):
        return _reject("TRANSITION_EXACT_NEXT_ROLE_NOT_PROVEN")
    token_id = str(next_role.get("token_id") or "")
    bucket_label = str(next_role.get("bucket_label") or "")
    if not token_id or not bucket_label:
        return _reject("TRANSITION_EXACT_NEXT_IDENTITY_INCOMPLETE")
    transition_event_id = str(request.get("transition_event_id") or "")
    if transition_event_id:
        reached_identity = _finite(request.get("reached_temperature"))
        target_identity = _finite(request.get("target_temperature"))
        interval_identity = (
            request.get("transition_identity_schema_version")
            == MARKET_INTERVAL_IDENTITY_SCHEMA_VERSION
        )
        identity_mismatch = (
            transition_event_id != str(request.get("request_id") or "")
            or target_identity is None
            or reached_identity is None
            or not request.get("source_event_id")
        )
        if interval_identity:
            identity_mismatch = identity_mismatch or not (
                bucket_identity_matches(request.get("reached_bucket"), _mapping(roles.get("current_yes")))
                and bucket_identity_matches(request.get("target_bucket"), next_role)
            )
        else:
            identity_mismatch = identity_mismatch or (
                reached_identity != _finite(request.get("new_max_native"))
                or target_identity != reached_identity + 1.0
            )
        if identity_mismatch:
            return _reject("TRANSITION_REQUEST_IDENTITY_MISMATCH")

    observed_at = request.get("observed_at_utc")
    received_at = request.get("captured_at_utc")
    # A Transition decision cannot precede the exact-next book that the same
    # immutable atomic event carries.  Older bundles recorded the enclosing
    # event clock only to whole seconds while the role-level book clock kept
    # microseconds.  Using only the enclosing clock could therefore make a
    # causally captured book look a few milliseconds "late".  Freeze at the
    # latest already-present atomic clock; never fetch or substitute a book.
    if decision_at_utc is not None:
        decision_at = decision_at_utc
    else:
        atomic_ready_clocks = [
            parse_time(event.get("captured_at_utc")),
            parse_time(next_role.get("received_at_utc")),
            parse_time(next_role.get("captured_at_utc")),
        ]
        atomic_ready_clocks = [value for value in atomic_ready_clocks if value is not None]
        decision_at = max(atomic_ready_clocks).isoformat() if atomic_ready_clocks else None
    observed_clock = parse_time(observed_at)
    received_clock = parse_time(received_at)
    decision_clock = parse_time(decision_at)
    if decision_clock is None:
        return _reject("ADAPTER_DECISION_CLOCK_MISSING")
    if observed_clock is None or received_clock is None:
        return _reject("CAUSAL_REACHED_TIME_MISSING")
    provenance = _mapping(request.get("local_day_max_provenance"))
    provenance_status = str(provenance.get("status") or "")
    if provenance and provenance_status not in {"PROVEN", "ALIGNED"}:
        return _reject("ADAPTER_REACHED_PROVENANCE_NOT_PROVEN")

    reached_event = {
        "reached_event_id": request.get("request_id"),
        "generation_id": generation,
        "station": station,
        "market_date": local_date,
        "timezone": request.get("station_timezone") or request.get("timezone"),
        "market_units": request.get("market_unit"),
        "reached_value": request.get("new_max_native"),
        "previous_reached_value": request.get("previous_max_native"),
        "observed_at_utc": observed_at,
        "received_at_utc": received_at,
        "source_state": "FAST_LEADS",
        "source_evidence": {
            "request_schema": REQUEST_SCHEMA,
            "trigger_source": request.get("trigger_source"),
            "native_unit": request.get("native_unit"),
            "provenance": dict(provenance),
            "transition_identity_schema_version": request.get(
                "transition_identity_schema_version"
            ),
            "reached_bucket": request.get("reached_bucket"),
            "target_bucket": request.get("target_bucket"),
        },
    }
    exact_next = {
        "bucket_label": bucket_label,
        "bucket_native_value": next_role.get("bucket_market_unit"),
        "token_id": token_id,
        "market_id": next_role.get("market_slug"),
        "condition_id": next_role.get("condition_id"),
        "side": "YES",
        "bucket_bounds": next_role.get("bucket_interval_c"),
    }
    if not exact_next_matches_request(request, exact_next):
        return _reject("TRANSITION_EXACT_NEXT_MARKET_MISSING")
    reached_advance = build_reached_advance(
        station=station,
        local_date=local_date,
        previous_reached=request.get("previous_max_native"),
        new_reached=request.get("new_max_native"),
        native_unit=request.get("native_unit"),
        observation_time_utc=observed_at,
        source=request.get("trigger_source"),
        generation=generation,
    )
    features = [
        {
            "name": "city",
            "value": request.get("city"),
            "observed_at_utc": observed_at,
            "known_at_utc": received_at,
            "provenance": "station_max_jump_atomic_request_v1",
            "evidence_grade": "PROVEN" if request.get("city") else "NO_EVIDENCE",
        },
        {
            "name": "season",
            "value": _season(local_date),
            "observed_at_utc": observed_at,
            "known_at_utc": received_at,
            "provenance": "derived_from_market_local_date",
            "evidence_grade": "PROVEN",
        },
        {
            "name": "operational_reached_native",
            "value": request.get("new_max_native"),
            "observed_at_utc": observed_at,
            "known_at_utc": received_at,
            "provenance": "station_max_jump_atomic_request_v1",
            "evidence_grade": "PROVEN",
        },
        {
            "name": "source_latency_seconds",
            "value": (received_clock - observed_clock).total_seconds(),
            "observed_at_utc": observed_at,
            "known_at_utc": received_at,
            "provenance": "station_max_jump_atomic_request_v1_clock",
            "evidence_grade": "PROVEN",
        },
        {
            "name": "operational_previous_max_native",
            "value": request.get("previous_max_native"),
            "observed_at_utc": observed_at,
            "known_at_utc": received_at,
            "provenance": "station_max_jump_atomic_request_v1",
            "evidence_grade": "PROVEN",
        },
        {
            "name": "reached_to_atomic_seconds",
            "value": (decision_clock - received_clock).total_seconds(),
            "observed_at_utc": received_at,
            "known_at_utc": str(decision_at),
            "provenance": "atomic_bundle_causal_clock",
            "evidence_grade": "PROVEN",
        },
    ]
    features.extend(_derived_event_features(
        bundle=bundle, event=event, decision_at=decision_clock,
    ))
    result = build_dataset_row(
        reached_event,
        exact_next=exact_next,
        features=features,
        decision_at_utc=str(decision_at),
        model_scope="HISTORICAL_DIAGNOSTIC",
    )
    if result.row is not None:
        result.row["adapter_evidence"] = {
            "bundle_schema": BUNDLE_SCHEMA,
            "capture_generation_id": generation,
            "exact_next_role": "higher_step_1_yes",
            "exact_next_identity_derived": False,
            "reached_advance": reached_advance,
            "reached_known_at_utc": received_clock.isoformat(),
            "exact_next_book_known_at_utc": decision_clock.isoformat(),
            "transition_event_id": request.get("transition_event_id"),
            "source_event_id": request.get("source_event_id"),
            "target_temperature": request.get("target_temperature"),
            "exact_next_token_id": token_id,
            "exact_next_book_hash": next_role.get("book_hash"),
            "economic_authority": False,
        }
    return result
