"""Build a shadow probability passport from one atomic ladder generation."""

from __future__ import annotations

from core.final_bucket_probability_contract_v1 import distribution as final_distribution
from core.heating_weather_inputs_v1 import configured_city_health as active_city_health

import hashlib
import json
import math
from collections import defaultdict
from datetime import datetime, time, timezone
from typing import Any, Callable, Mapping, Sequence
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import station_is_active
from forecast.bucket_probability_surface import build_normal_ensemble_surface, normal_cdf
from forecast.normal_bucket_probabilities import (
    RUN_MATCHED_ANCHOR_RUN,
    build_run_signature,
)


SCHEMA_VERSION = "atomic_probability_passport_v1"
FORMULA_VERSION = "market_interval_exact_run_calibrated_normal_v3"
PROBABILITY_MASS_TOLERANCE = 0.001
# Fahrenheit bucket boundaries arrive converted and independently rounded to
# Celsius.  A shared 79/80 F boundary can therefore differ by a few 1e-5 C.
# One millidegree is far below any market bucket width while avoiding a false
# topology gap caused only by serialization precision.
INTERVAL_BOUNDARY_TOLERANCE_C = 1e-3


def _intraday_proof(row: Mapping[str, Any]) -> dict[str, Any]:
    weather = row.get("weather_facts")
    facts = weather if isinstance(weather, Mapping) else {}
    contract = facts.get("market_source_contract_v10")
    source = contract if isinstance(contract, Mapping) else {}
    proof = source.get("wu_intraday_settlement_station_observation")
    return dict(proof) if isinstance(proof, Mapping) else {}


def _evidence_fingerprint(value: Mapping[str, Any]) -> str:
    raw = json.dumps(
        dict(value), ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _num(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _dt(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _local_date(value: Any) -> str | None:
    """Return an ISO local date without converting its timezone."""

    text = str(value or "").strip()
    if len(text) < 10:
        return None
    candidate = text[:10]
    try:
        datetime.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


def _interval(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    value = row.get("bucket_interval_c")
    if not isinstance(value, Mapping):
        value = (row.get("model_features") or {}).get("bucket_interval_c") or {}
    return _num(value.get("low")), _num(value.get("high"))


def _interval_probability(low: float | None, high: float | None, mean: float, std: float) -> float:
    lower = 0.0 if low is None else normal_cdf(low, mean, std)
    upper = 1.0 if high is None else normal_cdf(high, mean, std)
    return max(0.0, min(1.0, upper - lower))


def _conditional_interval_probability(
    low: float | None,
    high: float | None,
    mean: float,
    std: float,
    observed_running_max_c: float | None,
) -> float:
    """Condition final Tmax on the already observed monotonic daily maximum."""

    if observed_running_max_c is None:
        return _interval_probability(low, high, mean, std)
    clipped_low = observed_running_max_c if low is None else max(low, observed_running_max_c)
    if high is not None and clipped_low >= high:
        return 0.0
    survival = max(1.0 - normal_cdf(observed_running_max_c, mean, std), 1e-12)
    numerator = _interval_probability(clipped_low, high, mean, std)
    return max(0.0, min(1.0, numerator / survival))


def _inside(value: float, low: float | None, high: float | None) -> bool:
    return (low is None or value >= low) and (high is None or value < high)


def _next_contiguous_row(
    current: Mapping[str, Any] | None,
    rows: Sequence[Mapping[str, Any]],
) -> Mapping[str, Any] | None:
    """Return the next physical market interval, never the next listed row.

    Markets can temporarily omit one or more degree buckets.  Treating the
    next surviving row as ``+1`` silently changes the weather meaning of the
    role (for example 36 C -> 39 C).  Adjacency is therefore defined by the
    normalized interval boundary shared by the two market buckets.
    """

    if not isinstance(current, Mapping):
        return None
    _, current_high = _interval(current)
    if current_high is None:
        return None
    for candidate in rows:
        candidate_low, _ = _interval(candidate)
        if candidate_low is None:
            continue
        if abs(candidate_low - current_high) <= INTERVAL_BOUNDARY_TOLERANCE_C:
            return candidate
    return None


def _model_values(row: Mapping[str, Any]) -> tuple[list[float], list[str]]:
    features = row.get("model_features") or {}
    values = []
    identities = []
    for name, key in (("ifs", "tmax_c"), ("aifs", "tmax_c"), ("herbie", "adjusted_tmax_c")):
        model = features.get(name) or {}
        if name == "herbie" and model.get("decision_influence") is not True:
            continue
        value = _num(model.get(key))
        if value is not None:
            values.append(value)
            identities.append(name)
    return values, identities


def _model_run_provenance(
    row: Mapping[str, Any], forecast_models: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """Retain the run clocks needed to prove calibration-horizon alignment."""

    features = row.get("model_features") or {}
    result: dict[str, dict[str, Any]] = {}
    for name in forecast_models:
        model = features.get(name) or {}
        result[str(name)] = {
            "cycle_utc": model.get("cycle_utc"),
            "generated_at_utc": model.get("generated_at_utc"),
            "coverage_status": model.get("coverage_status"),
            "full_day_coverage": model.get("full_day_coverage"),
            "first_local_hour": model.get("first_local_hour"),
            "last_local_hour": model.get("last_local_hour"),
            "lead_count": model.get("lead_count"),
        }
    return result


def _calibration_compatibility(
    calibration: Any,
    forecast_models: Sequence[str],
    *,
    forecast_run_provenance: Mapping[str, Mapping[str, Any]] | None = None,
    target_local_date: str | None = None,
    station_timezone: str | None = None,
) -> dict[str, Any]:
    if calibration is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "station_calibration_missing",
            "forecast_models": sorted(set(forecast_models)),
            "calibration_anchor_models": [],
        }
    anchor_models = sorted({
        str(value or "").strip().lower()
        for value in getattr(calibration, "anchor_models", ())
        if str(value or "").strip()
    })
    current = sorted({str(value).strip().lower() for value in forecast_models})
    if not anchor_models:
        return {
            "status": "NO_EVIDENCE",
            "reason": "calibration_model_provenance_missing",
            "forecast_models": current,
            "calibration_anchor_models": [],
        }
    if set(anchor_models) != set(current):
        return {
            "status": "BROKEN",
            "reason": "calibration_anchor_model_incompatible_with_forecast_ensemble",
            "forecast_models": current,
            "calibration_anchor_models": anchor_models,
        }
    result = {
        "status": "PROVEN",
        "reason": "calibration_anchor_model_matches_forecast_ensemble",
        "forecast_models": current,
        "calibration_anchor_models": anchor_models,
    }
    anchor_runs = sorted({
        str(value or "").strip().lower()
        for value in getattr(calibration, "anchor_runs", ())
        if str(value or "").strip()
    })
    result["calibration_anchor_runs"] = anchor_runs
    if RUN_MATCHED_ANCHOR_RUN in anchor_runs:
        signature = build_run_signature(
            forecast_run_provenance or {},
            target_local_date=str(target_local_date or ""),
            station_timezone=str(station_timezone or ""),
        )
        calibration_signature = str(
            getattr(calibration, "run_signature", "") or ""
        )
        result.update({
            "forecast_run_signature": signature,
            "calibration_run_signature": calibration_signature or None,
            "forecast_run_provenance": dict(forecast_run_provenance or {}),
        })
        if not signature or not calibration_signature:
            return {
                **result,
                "status": "BROKEN",
                "reason": "run_matched_calibration_signature_missing",
            }
        if signature != calibration_signature:
            return {
                **result,
                "status": "BROKEN",
                "reason": "run_matched_calibration_signature_mismatch",
            }
        result["reason"] = "calibration_exact_run_signature_matches_forecast"
        return result
    # The v2 station error memory is trained on the last forecast that was
    # available before the target station-day began.  Applying its mean error
    # wholesale to a same-day model update changes the forecast horizon and
    # was shown to shift exact-degree modes by several Celsius.  Fail closed:
    # keep the current model values, but do not apply that historical bias
    # unless every decision model was actually available before local midnight.
    if "latest_available_before_station_midnight" not in anchor_runs:
        return result
    provenance = forecast_run_provenance or {}
    try:
        local_day = datetime.fromisoformat(str(target_local_date or "")[:10]).date()
        cutoff = datetime.combine(
            local_day, time.min, ZoneInfo(str(station_timezone or "")),
        ).astimezone(timezone.utc)
    except (KeyError, TypeError, ValueError):
        return {
            **result,
            "status": "BROKEN",
            "reason": "calibration_anchor_run_cutoff_not_proven",
            "target_local_date": target_local_date,
            "station_timezone": station_timezone,
        }
    incompatible: list[str] = []
    missing: list[str] = []
    normalized: dict[str, dict[str, Any]] = {}
    for model_name in current:
        model = provenance.get(model_name) or {}
        cycle = _dt(model.get("cycle_utc"))
        generated = _dt(model.get("generated_at_utc"))
        normalized[model_name] = {
            "cycle_utc": None if cycle is None else cycle.isoformat(),
            "generated_at_utc": (
                None if generated is None else generated.isoformat()
            ),
        }
        if cycle is None or generated is None:
            missing.append(model_name)
        elif cycle >= cutoff or generated >= cutoff:
            incompatible.append(model_name)
    result.update({
        "station_day_start_utc": cutoff.isoformat(),
        "forecast_run_provenance": normalized,
    })
    if missing:
        return {
            **result,
            "status": "BROKEN",
            "reason": "forecast_run_provenance_missing_for_calibration",
            "models_missing_run_provenance": missing,
        }
    if incompatible:
        return {
            **result,
            "status": "BROKEN",
            "reason": "calibration_anchor_run_incompatible_with_forecast_horizon",
            "models_after_station_day_start": incompatible,
        }
    result["reason"] = "calibration_model_and_anchor_run_match_forecast_ensemble"
    return result


def _quote(
    row: Mapping[str, Any] | None,
    *,
    absent_status: str = "source_missing",
) -> dict[str, Any]:
    if not isinstance(row, Mapping):
        return {"status": absent_status, "present": False}
    bid, ask = _num(row.get("best_bid")), _num(row.get("best_ask"))
    if bid is not None and ask is not None:
        status = "two_sided" if bid <= ask else "crossed_book"
    elif bid is not None:
        status = "bid_only"
    elif ask is not None:
        status = "ask_only"
    else:
        status = "empty_book"
    return {
        "status": status,
        "present": True,
        "token_id": row.get("token_id"),
        "condition_id": row.get("condition_id"),
        "market_slug": row.get("market_slug"),
        "event_slug": row.get("event_slug"),
        "bucket_label": row.get("bucket_label"),
        "bucket_market_unit": row.get("bucket_c"),
        "bucket_normalized_c": row.get("bucket_c_normalized"),
        "bucket_interval_c": row.get("bucket_interval_c"),
        "side": row.get("side"),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": _num(row.get("bid_depth_usd")),
        "ask_depth_usd": _num(row.get("ask_depth_usd")),
        "spread": _num(row.get("spread")),
        "min_tick": _num(row.get("min_tick")),
        "order_min_size": _num(row.get("order_min_size")),
        "execution_cost_observation": row.get("execution_cost_observation"),
        "book_hash": row.get("book_hash"),
        "book_timestamp": row.get("book_timestamp"),
        # Preserve the independently measured request/receive clocks.  The
        # previous passport kept only captured_at_utc (= receive time), which
        # made a causal post-decision request impossible to prove later.
        "request_started_at_utc": row.get("request_started_at_utc"),
        "received_at_utc": row.get("received_at_utc"),
        "request_duration_ms": _num(row.get("request_duration_ms")),
        "captured_at_utc": row.get("captured_at_utc"),
        "capture_generation_id": row.get("capture_generation_id"),
        "fetch_status": row.get("fetch_status"),
        "fill_1usd": row.get("fill_1usd"),
        "asks_top": row.get("asks_top") or [],
        "bids_top": row.get("bids_top") or [],
    }


def build_atomic_probability_passport(
    payload: Mapping[str, Any],
    *,
    calibration_loader: Callable[[str, str], Any],
    run_matched_calibration_loader: (
        Callable[[str, str, str, Mapping[str, Mapping[str, Any]]], Any] | None
    ) = None,
    reference_utc: datetime | None = None,
    max_snapshot_age_minutes: float = 20.0,
) -> dict[str, Any]:
    reference = (reference_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    generation = str(payload.get("capture_generation_id") or "")
    captured = _dt(payload.get("captured_at_utc"))
    age = None if captured is None else (reference - captured).total_seconds() / 60.0
    rows = [
        row for row in payload.get("rows") or []
        if isinstance(row, Mapping) and station_is_active(row.get("icao"))
    ]
    groups: dict[tuple[str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    generation_mismatches = 0
    for row in rows:
        if str(row.get("capture_generation_id") or "") != generation:
            generation_mismatches += 1
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("event_slug") or ""),
        )
        groups[key].append(row)

    events = []
    intraday_row_evidence_mismatches = 0
    for (icao, local_date, event_slug), event_rows in sorted(groups.items()):
        first = event_rows[0]
        # A paper token can remain observable after it falls outside the
        # current four-role corridor.  This applies to both the current airport
        # paper position and the frozen v12 position.  Such a row is evidence
        # for exit/replacement only and must never change the probability
        # surface or chosen degree.
        decision_rows = [
            row for row in event_rows
            if not (
                row.get("market_roster_target") is False
                and (
                    row.get("active_paper_position") is True
                    or row.get("tracked_shadow_position") is True
                )
            )
        ]
        intraday_proofs = [_intraday_proof(row) for row in decision_rows]
        intraday_proof_present = any(bool(proof) for proof in intraday_proofs)
        intraday_fingerprints = {
            _evidence_fingerprint(proof) for proof in intraday_proofs
        }
        intraday_rows_consistent = len(intraday_fingerprints) <= 1
        if not intraday_rows_consistent:
            intraday_row_evidence_mismatches += 1
        intraday_row_consistency = {
            "schema_version": "wu_intraday_atomic_row_consistency_v1",
            "status": (
                "BROKEN" if not intraday_rows_consistent else
                "PROVEN" if intraday_proof_present else "NO_EVIDENCE"
            ),
            "reason": (
                "intraday_source_proof_differs_across_same_generation_rows"
                if not intraday_rows_consistent else
                "same_intraday_source_proof_on_all_decision_rows"
                if intraday_proof_present else
                "intraday_source_proof_absent"
            ),
            "decision_row_count": len(decision_rows),
            "distinct_proof_fingerprint_count": len(intraday_fingerprints),
            "proof_sha256": (
                next(iter(intraday_fingerprints))
                if intraday_rows_consistent and intraday_proof_present else None
            ),
            "decision_influence": False,
        }
        weather = first.get("weather_facts") or {}
        source_contract = (
            weather.get("market_source_contract_v10")
            if isinstance(weather.get("market_source_contract_v10"), Mapping)
            else {}
        )
        source_status = str(source_contract.get("source_status") or "source_missing")
        source_aligned = source_contract.get("date_aligned") is True
        observed_c = (
            _num(source_contract.get("market_reference_max_c"))
            if source_aligned else None
        )
        from core.rejected_day_floor_guard_v1 import check_floor
        floor_day_check = check_floor(
            observed_c, source=source_contract.get("market_reference_source"), station=icao,
            day=local_date, evidence=(source_contract.get("aviation_context") or {}).get(
                "station_day_high_water_evidence") or {},
        )
        if floor_day_check["status"] == "REJECTED_PREVIOUS_LOCAL_DAY":
            observed_c = None
            source_aligned = False
            source_status = "rejected_previous_local_day_maximum"
        values, forecast_models = _model_values(first)
        forecast_run_provenance = _model_run_provenance(
            first, forecast_models,
        )
        raw_weather = first.get("weather_facts") or {}
        station_timezone = str(raw_weather.get("station_timezone") or "")
        calibration_candidate = None
        if run_matched_calibration_loader is not None:
            calibration_candidate = run_matched_calibration_loader(
                icao, local_date, station_timezone, forecast_run_provenance,
            )
        if calibration_candidate is None:
            calibration_candidate = calibration_loader(icao, local_date)
        calibration_compatibility = _calibration_compatibility(
            calibration_candidate,
            forecast_models,
            forecast_run_provenance=forecast_run_provenance,
            target_local_date=local_date,
            station_timezone=station_timezone,
        )
        calibration = (
            calibration_candidate
            if calibration_compatibility["status"] == "PROVEN"
            else None
        )
        if calibration is None:
            mean_error, std_error, sample_size, method = 0.0, 1.5, 0, "fallback"
        else:
            mean_error = float(calibration.mean_error_c)
            std_error = float(calibration.std_error_c)
            sample_size = int(calibration.sample_size)
            method = str(calibration.method)
        forecast = sum(values) / len(values) if values else None
        base = None
        if forecast is not None:
            base = build_normal_ensemble_surface(
                station=icao,
                forecast_tmax_c=forecast,
                calibration_mean_error_c=mean_error,
                calibration_std_error_c=std_error,
                calibration_sample_size=sample_size,
                calibration_method=method,
                ensemble_values=values,
                bucket_rule="one_decimal_floor" if icao == "HKO" else "nearest_integer",
            )

        yes_rows = [row for row in decision_rows if str(row.get("side") or "").upper() == "YES"]
        yes_rows.sort(key=lambda row: (-math.inf if _interval(row)[0] is None else _interval(row)[0]))
        surface_rows = []
        if base is not None:
            for row in yes_rows:
                low, high = _interval(row)
                surface_rows.append(
                    {
                        "bucket_label": row.get("bucket_label"),
                        "bucket_market_unit": row.get("bucket_c"),
                        "interval_c": {"low": low, "high": high},
                        "probability": round(
                            _conditional_interval_probability(
                                low,
                                high,
                                base.mean_true_tmax_c,
                                base.std_true_tmax_c,
                                observed_c,
                            ),
                            8,
                        ),
                    }
                )
        mass = sum(float(row["probability"]) for row in surface_rows)
        topology = (
            "complete"
            if surface_rows and abs(mass - 1.0) <= PROBABILITY_MASS_TOLERANCE
            else "gap_or_overlap"
        )

        current_index = None
        if observed_c is not None:
            for index, row in enumerate(yes_rows):
                if _inside(observed_c, *_interval(row)):
                    current_index = index
                    break
        by_side_label = {
            (str(row.get("side") or "").upper(), str(row.get("bucket_label") or "")): row
            for row in decision_rows
        }
        current_yes = yes_rows[current_index] if current_index is not None else None
        next_yes = _next_contiguous_row(current_yes, yes_rows)
        next2_yes = _next_contiguous_row(next_yes, yes_rows)
        current_no = None if current_yes is None else by_side_label.get(("NO", str(current_yes.get("bucket_label") or "")))
        roles = {
            "current_yes": _quote(current_yes),
            "current_no": _quote(current_no),
            "higher_step_1_yes": _quote(next_yes, absent_status="market_bucket_not_listed"),
            "higher_step_2_yes": _quote(next2_yes, absent_status="market_bucket_not_listed"),
        }
        next_no = None if next_yes is None else by_side_label.get(
            ("NO", str(next_yes.get("bucket_label") or ""))
        )
        missing = []
        if len(values) < 2:
            missing.append("model_values")
        if not source_contract:
            missing.append("market_source_contract")
        if not source_aligned:
            missing.append("weather_date_alignment")
        if not intraday_rows_consistent:
            missing.append("intraday_source_proof_row_mismatch")
        if source_status in {
            "source_missing", "row_missing", "date_mismatch", "date_misaligned",
            "missing_or_date_mismatch", "fetch_failed",
        }:
            missing.append("settlement_source")
        source_age = _num(
            source_contract.get("observation_age_minutes")
            if source_contract.get("observation_age_minutes") is not None
            else source_contract.get("source_age_minutes")
        )
        fetch_age = _num(source_contract.get("fetch_age_minutes"))
        reference_source = str(
            source_contract.get("market_reference_source") or ""
        )
        # Cadence-aware evidence permission: hourly METAR remains usable for
        # its normal reporting interval, while fast WU/HKO observations must
        # be materially fresher.  Every stale row is still retained.
        max_weather_age_minutes = (
            90.0 if reference_source == "accumulated_metar" else 30.0
        )
        official_final_available = (
            _num(source_contract.get("market_final_daily_max_c")) is not None
        )
        if (
            not official_final_available
            and (
                source_age is None
                or source_age < -5.0
                or source_age > max_weather_age_minutes
            )
        ):
            missing.append("weather_freshness")
        if current_index is None:
            missing.append("current_bucket")
        if current_index is not None and not roles["current_no"].get("present"):
            missing.append("current_no")
        capture_local_date = _local_date(
            weather.get("capture_local_time") or weather.get("local_time")
        )
        # A finite current/next interval proves that a hotter adjacent role
        # should exist.  If its row is absent, keep every surviving market row
        # but do not advertise the current-day four-role capture as complete.
        # Historical/future partial ladders remain explicit pending evidence.
        _, current_high = _interval(current_yes or {})
        _, next_high = _interval(next_yes or {})
        roles_expected_now = not capture_local_date or local_date == capture_local_date
        if roles_expected_now and current_high is not None and next_yes is None:
            missing.append("higher_step_1_yes")
        if (
            roles_expected_now
            and next_yes is not None
            and next_high is not None
            and next2_yes is None
        ):
            missing.append("higher_step_2_yes")
        future_event_pending = bool(
            capture_local_date and local_date and local_date > capture_local_date
        )
        past_event_pending_closeout = bool(
            capture_local_date
            and local_date
            and local_date < capture_local_date
            and source_aligned
            and not official_final_available
            and not [item for item in missing if item != "weather_freshness"]
        )
        pending = list(missing)
        if past_event_pending_closeout and "official_final" not in pending:
            pending.append("official_final")
        event_status = (
            "future_event_pending"
            if future_event_pending
            else "past_event_pending_closeout"
            if past_event_pending_closeout
            else "complete" if not missing else "source_missing"
        )
        active_position_exit_observation = any(
            row.get("active_paper_position") is True for row in event_rows
        )
        retained_position_quotes = []
        for row in event_rows:
            if not (
                row.get("active_paper_position") is True
                or row.get("tracked_shadow_position") is True
            ):
                continue
            retained_position_quotes.append({
                **_quote(row),
                "active_paper_position": row.get("active_paper_position") is True,
                "tracked_shadow_position": row.get("tracked_shadow_position") is True,
                "position_key": (
                    row.get("active_position_key")
                    or row.get("tracked_position_key")
                ),
                "position_source": (
                    row.get("active_position_source")
                    or row.get("tracked_position_source")
                ),
                # Preserve whether this token belonged to the canonical market
                # roster.  Health can then prove that an evidence-only token
                # did not leak back into the four monetary roles.
                "market_roster_target": row.get("market_roster_target") is True,
                "decision_influence": False,
            })
        probability_surface_status = "available" if surface_rows else "source_missing"
        if (
            surface_rows
            and abs(mass - 1.0) > PROBABILITY_MASS_TOLERANCE
            and (
                event_status in {
                    "future_event_pending", "past_event_pending_closeout",
                }
                or active_position_exit_observation
            )
        ):
            # An unopened or already elapsed market can expose only part of
            # its original bucket ladder.  Preserve the probabilities, but
            # never advertise the surviving rows as a complete normalized
            # surface that a decision consumer could mistake for evidence.
            probability_surface_status = "partial_market_topology"
        unavailable_roles = [
            name
            for name, quote in roles.items()
            if quote.get("status") == "market_bucket_not_listed"
        ]
        hko_weather_fields = (
            {
                "hko_current_temp_c": source_contract.get(
                    "hko_current_temp_c"
                ),
                "hko_running_daily_max_c": source_contract.get(
                    "hko_running_daily_max_c"
                ),
                "hko_final_daily_max_c": source_contract.get(
                    "hko_final_daily_max_c"
                ),
                "vhhh_current_temp_c": source_contract.get(
                    "vhhh_current_temp_c"
                ),
                "vhhh_running_daily_max_c": source_contract.get(
                    "vhhh_running_daily_max_c"
                ),
                "vhhh_date_aligned": source_contract.get(
                    "vhhh_date_aligned"
                ),
                "vhhh_observed_at_utc": source_contract.get(
                    "vhhh_observed_at_utc"
                ),
                "vhhh_running_max_contract_version": source_contract.get(
                    "vhhh_running_max_contract_version"
                ),
                "vhhh_legacy_contamination_evidence": source_contract.get(
                    "vhhh_legacy_contamination_evidence"
                ),
                "hko_vhhh_delta_c": source_contract.get(
                    "hko_vhhh_delta_c"
                ),
                "hko_vhhh_running_max_delta_c": source_contract.get(
                    "hko_vhhh_running_max_delta_c"
                ),
                "vhhh_decision_influence": False,
            }
            if icao == "HKO"
            else {}
        )
        events.append(
            {
                "icao": icao,
                "city": first.get("city") or icao,
                "local_date": local_date,
                "event_slug": event_slug,
                # Generation and capture time belong to the atomic event,
                # even when a particular weather source or quote is absent.
                # Downstream observers must never lose causal identity merely
                # because the station is in its local-day rollover window.
                "capture_generation_id": generation,
                "captured_at_utc": payload.get("captured_at_utc"),
                "market_unit": first.get("market_unit"),
                "bucket_rule": source_contract.get("bucket_rule") or ("one_decimal_floor" if icao == "HKO" else "market_intervals"),
                "source_status": event_status,
                "source_missing": (
                    []
                    if future_event_pending or past_event_pending_closeout
                    else missing
                ),
                "source_pending": (
                    pending
                    if future_event_pending or past_event_pending_closeout
                    else []
                ),
                "past_event_pending_closeout": past_event_pending_closeout,
                "active_position_exit_observation": (
                    active_position_exit_observation
                ),
                "retained_position_quotes": retained_position_quotes,
                "intraday_source_row_consistency": intraday_row_consistency,
                "capture_local_date": capture_local_date,
                "weather": {
                    "source": source_contract.get("market_reference_source"),
                    # Keep the exact event settlement authority beside the
                    # operational temperature.  In native-F US markets a
                    # converted METAR/MADIS value must never be mistaken for
                    # a NOAA WRH Hourly Data print merely because both refer
                    # to the same physical station.
                    "settlement_source_authority": {
                        "status": source_contract.get(
                            "event_source_contract_status"
                        ),
                        "provider": source_contract.get(
                            "event_source_contract_provider"
                        ),
                        "native_unit": source_contract.get(
                            "market_temperature_unit"
                        ),
                        "contract_hash": source_contract.get(
                            "event_source_contract_hash"
                        ),
                        "event_slug": source_contract.get(
                            "event_source_contract_event_slug"
                        ),
                        "target_event_slug": source_contract.get(
                            "event_source_contract_target_event_slug"
                        ),
                        "match_status": source_contract.get(
                            "event_source_contract_match_status"
                        ),
                        "running_daily_max_role": (
                            source_contract.get("source_roles") or {}
                        ).get("running_daily_max"),
                        "official_settlement_role": (
                            source_contract.get("source_roles") or {}
                        ).get("official_settlement"),
                        "decision_influence": False,
                    },
                    "source_status": source_status,
                    "date_aligned": source_aligned,
                    # Preserve the source clock separately from the collector
                    # clock.  Ages are convenient health summaries, but they
                    # are not enough to reproduce a station/date decision.
                    "source_observed_at_utc": source_contract.get(
                        "source_observed_at_utc"
                    ),
                    "source_snapshot_utc": source_contract.get(
                        "source_snapshot_utc"
                    ),
                    "source_age_minutes": source_age,
                    "observation_age_minutes": source_age,
                    "fetch_age_minutes": fetch_age,
                    "max_observation_age_minutes": max_weather_age_minutes,
                    "current_temp_c": source_contract.get("market_current_temp_c"),
                    "running_daily_max_c": observed_c,
                    "maximum_local_day_check": floor_day_check,
                    "operational_running_daily_max_c": source_contract.get("operational_running_daily_max_c"),
                    "official_history_running_daily_max_c": source_contract.get("official_history_running_daily_max_c"),
                    "official_history_finalized": source_contract.get("official_history_finalized"),
                    "official_history_confirm_status": source_contract.get("official_history_confirm_status"),
                    "wu_intraday_settlement_station_observation": dict(
                        source_contract.get(
                            "wu_intraday_settlement_station_observation"
                        )
                    )
                    if isinstance(
                        source_contract.get(
                            "wu_intraday_settlement_station_observation"
                        ), Mapping,
                    )
                    else {},
                    "official_final_c": source_contract.get("market_final_daily_max_c"),
                    **hko_weather_fields,
                    "market_station": source_contract.get("market_station"),
                    "settlement_station": source_contract.get("settlement_station"),
                    "aviation_context": source_contract.get("aviation_context"),
                    "current_observation": source_contract.get("current_observation"),
                    "heating_inputs": source_contract.get("heating_inputs"),
                    "high_water_observed_at_utc": source_contract.get("high_water_observed_at_utc"),
                    "legacy_weather_reference": source_contract.get("legacy_v9_weather_reference"),
                },
                "model": {
                    "values_c": values,
                    "forecast_mean_c": None if forecast is None else round(forecast, 6),
                    "mean_true_tmax_c": None if base is None else base.mean_true_tmax_c,
                    "std_true_tmax_c": None if base is None else base.std_true_tmax_c,
                    "calibration_method": method,
                    "calibration_sample_size": sample_size,
                    "forecast_models": forecast_models,
                    "forecast_run_provenance": forecast_run_provenance,
                    "calibration_compatibility": calibration_compatibility,
                    "calibration_candidate_method": (
                        None if calibration_candidate is None
                        else str(calibration_candidate.method)
                    ),
                    "calibration_candidate_sample_size": (
                        0 if calibration_candidate is None
                        else int(calibration_candidate.sample_size)
                    ),
                    "calibration_candidate_anchor_sources": (
                        [] if calibration_candidate is None
                        else list(getattr(calibration_candidate, "anchor_sources", ()))
                    ),
                    "calibration_candidate_anchor_runs": (
                        [] if calibration_candidate is None
                        else list(getattr(calibration_candidate, "anchor_runs", ()))
                    ),
                    "calibration_source_path": (
                        None if calibration_candidate is None
                        else getattr(calibration_candidate, "source_path", None)
                    ),
                    "calibration_source_sha256": (
                        None if calibration_candidate is None
                        else getattr(calibration_candidate, "source_sha256", None)
                    ),
                },
                "final_bucket_probabilities": final_distribution(dict(status=probability_surface_status, interval_topology=topology, rows=surface_rows), mass_tolerance=PROBABILITY_MASS_TOLERANCE),
                "probability_surface": {
                    "status": probability_surface_status,
                    "interval_topology": topology,
                    "total_probability_mass": round(mass, 8),
                    "conditioning": "final_tmax_at_or_above_observed_running_max",
                    "conditioning_floor_c": observed_c,
                    "rows": surface_rows,
                },
                "ladder_roles": roles,
                # The canonical four-role contract above remains unchanged.
                # Additional rows are retained for strategy observers such as
                # post-peak NO of the first not-yet-reached bucket.
                "strategy_roles": {
                    "higher_step_1_no": _quote(
                        next_no, absent_status="market_bucket_not_listed"
                    ),
                },
                "market_ladder": [
                    _quote(row)
                    for row in event_rows
                ],
                "market_unavailable_roles": unavailable_roles,
                "all_observations_retained": True,
                "decision_influence": False,
            }
        )

    snapshot_status = "complete"
    snapshot_missing = []
    if not generation:
        snapshot_missing.append("capture_generation_id")
    if captured is None:
        snapshot_missing.append("captured_at_utc")
    elif age is not None and (age < -1.0 or age > max_snapshot_age_minutes):
        snapshot_missing.append("snapshot_freshness")
    if generation_mismatches:
        snapshot_missing.append("row_generation_mismatch")
    if intraday_row_evidence_mismatches:
        snapshot_missing.append("intraday_source_proof_row_mismatch")
    if not rows:
        snapshot_missing.append("rows")
    if snapshot_missing:
        snapshot_status = "source_missing"
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": reference.replace(microsecond=0).isoformat(),
        "source_schema_version": payload.get("schema_version"),
        "source_evidence_builder_sha256": payload.get("evidence_builder_sha256"),
        "probability_formula_version": FORMULA_VERSION,
        "capture_generation_id": generation,
        "captured_at_utc": payload.get("captured_at_utc"),
        "snapshot_age_minutes": None if age is None else round(age, 3),
        "snapshot_status": snapshot_status,
        "source_missing": snapshot_missing,
        "row_generation_mismatches": generation_mismatches,
        "intraday_row_evidence_mismatches": intraday_row_evidence_mismatches,
        "heating_input_health": active_city_health(events, reference.isoformat()),
        "event_count": len(events),
        "events": events,
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "live_changed": False,
            "telegram_sent": False,
            "risk_changed": False,
            "orders_sent": False,
        },
    }
