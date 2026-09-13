"""Pure, reproducible free forecast -> market probability experiment.

All probabilities are uncalibrated shadow estimates. No network, money state,
legacy calibration, observations from paid APIs, or trading imports.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, time, timezone
import hashlib
import json
import math
import statistics
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS

FAMILIES = {"ifs": "ecmwf", "aifs": "ecmwf", "gfs": "noaa", "icon": "dwd", "icon_eu": "dwd"}
VARIANTS = ("full", "without_ecmwf", "without_noaa", "without_dwd", "without_sampling_adjustment")


def utc(value):
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone_required")
    return result.astimezone(timezone.utc)


def number(value):
    if isinstance(value, bool):
        raise ValueError("boolean_not_number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite_number")
    return result


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def validate_policy(policy):
    if (policy.get("schema_version") != "free_market_model_v2_policy"
            or policy.get("shadow_only") is not True
            or policy.get("decision_influence") is not False
            or policy.get("paid_api_allowed") is not False
            or tuple(policy.get("variants", [])) != VARIANTS):
        raise ValueError("invalid_shadow_policy")
    for key, low, high in [("component_sigma_c", .5, 5), ("max_cycle_age_hours", 6, 48),
                           ("max_snapshot_age_seconds", 30, 1800), ("max_quote_age_seconds", 1, 300),
                           ("scenario_budget_usd", .1, 100), ("scenario_fee_rate", 0, .2)]:
        if not low <= number(policy[key]) <= high:
            raise ValueError("invalid_policy_" + key)


def expected_times(day, zone, step):
    date = datetime.fromisoformat(day).date()
    start = datetime.combine(date, time.min, zone).astimezone(timezone.utc)
    end = datetime.combine(date + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
    tick = start.replace(hour=start.hour // step * step, minute=0, second=0, microsecond=0)
    result = set()
    while tick < end:
        if tick >= start:
            result.add(tick)
        tick += timedelta(hours=step)
    return result


def read_forecasts(payload, stations, scope, as_of, policy, *, aligned):
    expected_schema = "free_forecast_aligned_v1" if aligned else "free_forecast_shadow_v1"
    if (payload.get("schema_version") != expected_schema or payload.get("status") != "ok"
            or payload.get("scope_sha256") != scope or payload.get("shadow_only") is not True
            or payload.get("decision_influence") is not False or payload.get("live_trading_allowed") is not False):
        raise ValueError("forecast_export_contract")
    cycle, completed = utc(payload["cycle_utc"]), utc(payload["completed_at_utc"])
    if not cycle <= completed <= as_of or as_of - cycle > timedelta(hours=policy["max_cycle_age_hours"]):
        raise ValueError("forecast_export_time")
    rows, rejected = {}, Counter()
    for row in payload.get("rows", []):
        try:
            station, model, day = row["station"], row["model"], row["local_date"]
            if station not in stations or station in PAUSED_STATIONS:
                raise ValueError("station_outside_scope")
            if model not in (FAMILIES if aligned else {"gfs", "icon", "icon_eu"}):
                raise ValueError("unknown_model")
            zone = ZoneInfo(stations[station]["tz"])
            if row["timezone"] != stations[station]["tz"] or utc(row["cycle_utc"]) != cycle:
                raise ValueError("station_cycle_mismatch")
            today = as_of.astimezone(zone).date()
            target = datetime.fromisoformat(day).date()
            if not today <= target <= today + timedelta(days=policy["forecast_horizon_days"]):
                raise ValueError("outside_forecast_horizon")
            complete = "sampling_day_complete" if aligned else "hourly_day_complete"
            if row.get(complete) is not True:
                raise ValueError("incomplete_local_day")
            curve = row["curve"]
            points = {utc(p["valid_at_utc"]): number(p["temperature_c"]) for p in curve}
            if len(points) != len(curve) or set(points) != expected_times(day, zone, 6 if aligned else 1):
                raise ValueError("curve_coverage_mismatch")
            if any(not cycle <= utc(p["received_at_utc"]) <= completed for p in curve):
                raise ValueError("curve_availability_mismatch")
            if utc(row["available_at_utc"]) != max(utc(p["received_at_utc"]) for p in curve):
                raise ValueError("row_availability_mismatch")
            if abs(max(points.values()) - number(row["sampled_tmax_c"])) > 1e-5:
                raise ValueError("maximum_curve_mismatch")
            key = station, day, model
            if key in rows:
                raise ValueError("duplicate_forecast")
            rows[key] = dict(row, sampled_tmax_c=max(points.values()))
        except (ValueError, TypeError, KeyError) as exc:
            rejected[str(exc)] += 1
    if rejected.get("duplicate_forecast"):
        raise ValueError("duplicate_forecast")
    return rows, dict(rejected)


def station_components(station, day, direct, aligned, variant, sigma):
    models = {m: aligned.get((station, day, m)) for m in FAMILIES}
    if not all(models[m] is not None and (station, day, m) in direct for m in ("gfs", "icon")):
        raise ValueError("hourly_anchor_missing")
    if not all(models[m] is not None for m in ("ifs", "aifs")):
        raise ValueError("ecmwf_core_source_missing")
    gaps = []
    for m in ("gfs", "icon"):
        hourly = direct[station, day, m]
        six = {p["valid_at_utc"]: p["temperature_c"] for p in models[m]["curve"]}
        matched = {p["valid_at_utc"]: p["temperature_c"] for p in hourly["curve"] if p["valid_at_utc"] in six}
        if six != matched:
            raise ValueError("direct_aligned_points_disagree")
        gaps.append(hourly["sampled_tmax_c"] - models[m]["sampled_tmax_c"])
    adjustment = statistics.mean(gaps)
    components = []
    excluded = variant.removeprefix("without_")
    for model, row in models.items():
        family = FAMILIES[model]
        if row is None or family == excluded:
            continue
        if family == "ecmwf":
            delta = 0.0 if variant == "without_sampling_adjustment" else adjustment
            center = row["sampled_tmax_c"] + delta
            role = "six_hour_max_plus_hourly_anchor_gap"
        else:
            hourly = direct.get((station, day, model))
            if hourly is None:
                continue
            center, delta, role = hourly["sampled_tmax_c"], 0.0, "hourly_sampled_max"
        components.append(dict(model=model, family=family, mean_c=center, sigma_c=sigma,
                               sampling_adjustment_c=delta, role=role))
    counts = Counter(c["family"] for c in components)
    if not counts:
        raise ValueError("no_model_components")
    for c in components:
        c["weight"] = 1 / len(counts) / counts[c["family"]]
    # In source ablations the gap uses only retained hourly families. An excluded
    # model must not leak through a sampling correction into the ECMWF component.
    if excluded in {"noaa", "dwd"}:
        gap = gaps[1 if excluded == "noaa" else 0]
        for c in components:
            if c["family"] == "ecmwf":
                c["mean_c"] += gap - c["sampling_adjustment_c"]
                c["sampling_adjustment_c"] = gap
    return components


def cdf(value, components):
    if value == -math.inf:
        return 0.0
    if value == math.inf:
        return 1.0
    return sum(c["weight"] * .5 * math.erfc(-(value-c["mean_c"]) / (c["sigma_c"]*math.sqrt(2))) for c in components)


def interval_probability(interval, components):
    low = -math.inf if interval["low"] is None else number(interval["low"])
    high = math.inf if interval["high"] is None else number(interval["high"])
    if low >= high:
        raise ValueError("invalid_interval")
    return max(0.0, min(1.0, cdf(high, components)-cdf(low, components)))


def canonical_interval(interval, event):
    """Restore native half-F boundaries after the passport's mixed precision.

    Tails use a 4-decimal Celsius center while ranges use native Fahrenheit;
    this introduces <= 0.00005 C gaps. Snap only under the explicit native
    rounding rule, never bridge a missing bucket or infer a market's unit.
    """
    result = dict(interval)
    if event.get("market_unit") == "F" and event.get("bucket_rule") == "nearest_integer":
        for key in ("low", "high"):
            if result[key] is None:
                continue
            c = number(result[key])
            native = c*9/5+32
            snapped = (round(native*2)/2-32)*5/9
            if abs(c-snapped) > 0.000051:
                raise ValueError("noncanonical_fahrenheit_boundary")
            result[key] = snapped
    return result


def distribution_summary(components):
    mean = sum(c["weight"]*c["mean_c"] for c in components)
    variance = sum(c["weight"]*(c["sigma_c"]**2+(c["mean_c"]-mean)**2) for c in components)
    quantiles = {}
    for q in (.1, .5, .9):
        low = min(c["mean_c"]-10*c["sigma_c"] for c in components)
        high = max(c["mean_c"]+10*c["sigma_c"] for c in components)
        for _ in range(50):
            mid = (low+high)/2
            if cdf(mid, components) < q:
                low = mid
            else:
                high = mid
        quantiles[str(q)] = (low+high)/2
    return dict(mean_c=mean, std_c=math.sqrt(variance), quantiles_c=quantiles, components=components)


def book_scenario(quote, probability, as_of, generation, policy):
    """Depth-based hypothetical purchase. Never asserts an executed/admissible order."""
    result = dict(status="unavailable", actual_fill=False, order_admissibility="not_proven",
                  actual_fee_status="unknown", simulated_cost_usd=None, simulated_shares=None,
                  gross_expected_pnl_usd=None, fee_scenario_expected_pnl_usd=None)
    try:
        received = utc(quote.get("received_at_utc") or quote["captured_at_utc"])
        age = (as_of-received).total_seconds()
        if quote.get("capture_generation_id") != generation or quote.get("fetch_status") != "ok":
            raise ValueError("quote_identity_or_fetch")
        if not 0 <= age <= policy["max_quote_age_seconds"]:
            raise ValueError("quote_stale_or_future")
        asks = [(number(x["price"]), number(x["size"])) for x in quote.get("asks_top", [])]
        if not asks or any(not 0 < p < 1 or s <= 0 for p, s in asks) or asks != sorted(asks):
            raise ValueError("missing_or_invalid_ask_depth")
        if abs(asks[0][0]-number(quote["best_ask"])) > 1e-9:
            raise ValueError("ask_depth_top_mismatch")
        bid = quote.get("best_bid")
        if bid is not None and number(bid) > asks[0][0]:
            raise ValueError("crossed_book")
        remaining, shares, fee, legs = policy["scenario_budget_usd"], 0., 0., []
        for price, size in asks:
            quantity = min(size, remaining/price)
            if quantity <= 0:
                break
            cost = quantity*price
            shares += quantity
            remaining -= cost
            fee += quantity*policy["scenario_fee_rate"]*price*(1-price)
            legs.append(dict(price=price, shares=quantity))
        cost = policy["scenario_budget_usd"]-remaining
        result.update(status="full_depth_scenario" if remaining < 1e-8 else "partial_depth_scenario",
                      quote_age_seconds=age, simulated_cost_usd=cost, simulated_shares=shares,
                      gross_expected_pnl_usd=probability*shares-cost,
                      fee_scenario_usd=fee, fee_scenario_rate=policy["scenario_fee_rate"],
                      fee_scenario_expected_pnl_usd=probability*shares-cost-fee,
                      average_price=cost/shares, legs=legs)
    except (ValueError, TypeError, KeyError) as exc:
        result["reason"] = str(exc)
    return result


def build(direct_payload, aligned_payload, passport, plan, policy, as_of):
    validate_policy(policy)
    as_of = utc(as_of)
    stations = {r["icao"]: r for r in plan["stations"] if r["icao"] not in PAUSED_STATIONS}
    scope = fingerprint([r for r in plan["stations"] if r["icao"] not in PAUSED_STATIONS])
    if direct_payload["cycle_utc"] != aligned_payload["cycle_utc"]:
        raise ValueError("forecast_cycles_disagree")
    direct, rejected_direct = read_forecasts(direct_payload, stations, scope, as_of, policy, aligned=False)
    aligned, rejected_aligned = read_forecasts(aligned_payload, stations, scope, as_of, policy, aligned=True)
    generation = passport.get("capture_generation_id")
    if not generation or not 0 <= (as_of-utc(passport["captured_at_utc"])).total_seconds() <= policy["max_snapshot_age_seconds"]:
        raise ValueError("market_snapshot_stale_or_future")
    if utc(passport["generated_at_utc"]) > as_of:
        raise ValueError("passport_generated_in_future")
    events, counts = [], Counter()
    seen_events, seen_tokens = set(), set()
    for event in passport.get("events", []):
        station, day = event.get("icao"), event.get("local_date")
        if station not in stations or station in PAUSED_STATIONS:
            counts["excluded_station"] += 1
            continue
        identity = station, day, event.get("event_slug")
        if identity in seen_events:
            raise ValueError("duplicate_event")
        seen_events.add(identity)
        out = dict(station=station, local_date=day, timezone=stations[station]["tz"],
                   event_slug=event.get("event_slug"), capture_generation_id=generation,
                   status="unavailable", variants={}, contracts=[])
        try:
            if event.get("capture_generation_id") != generation:
                raise ValueError("event_generation_mismatch")
            components = {v: station_components(station, day, direct, aligned, v, policy["component_sigma_c"]) for v in VARIANTS}
            out["variants"] = {v: distribution_summary(cs) for v, cs in components.items()}
            quotes = event.get("market_ladder", [])
            yes = [q for q in quotes if q.get("side") == "YES"]
            intervals = sorted((canonical_interval(q["bucket_interval_c"], event) for q in yes), key=lambda x: -math.inf if x["low"] is None else number(x["low"]))
            if not intervals or intervals[0]["low"] is not None or intervals[-1]["high"] is not None:
                raise ValueError("incomplete_market_tails")
            for i, interval in enumerate(intervals):
                interval_probability(interval, components["full"])
                if i and (interval["low"] is None or intervals[i-1]["high"] is None or abs(number(interval["low"])-number(intervals[i-1]["high"])) > 1e-8):
                    raise ValueError("market_gap_or_overlap")
            baseline = {(r.get("bucket_label"), fingerprint(r.get("interval_c"))): r.get("probability")
                        for r in (event.get("probability_surface") or {}).get("rows", [])}
            contract_identity = dict(station=station, local_date=day, event_slug=event.get("event_slug"),
                                     bucket_rule=event.get("bucket_rule"), market_unit=event.get("market_unit"), intervals=intervals,
                                     settlement_station=(event.get("weather") or {}).get("settlement_station"),
                                     declared_source=(event.get("weather") or {}).get("source"))
            out["contract_context"] = contract_identity
            out["contract_context_sha256"] = fingerprint(contract_identity)
            out["settlement_rule_status"] = "canonical_intervals_full_text_not_archived_here"
            out["observations_used"] = False
            out["calibration_status"] = "uncalibrated_frozen_prior"
            out["interval_normalization"] = "native_half_F_grid_max_0.000051C" if event.get("market_unit") == "F" and event.get("bucket_rule") == "nearest_integer" else "unchanged"
            event_tokens = set()
            for q in quotes:
                token = q.get("token_id")
                if not token or token in seen_tokens or token in event_tokens:
                    raise ValueError("missing_or_duplicate_token")
                if q.get("side") not in {"YES", "NO"} or q.get("capture_generation_id") != generation:
                    raise ValueError("contract_identity_mismatch")
                interval = canonical_interval(q["bucket_interval_c"], event)
                if interval not in intervals:
                    raise ValueError("no_interval_not_in_yes_ladder")
                event_tokens.add(token)
                ps = {v: interval_probability(interval, cs) for v, cs in components.items()}
                if q["side"] == "NO":
                    ps = {v: 1-p for v, p in ps.items()}
                prior = baseline.get((q.get("bucket_label"), fingerprint(q["bucket_interval_c"])))
                if prior is not None:
                    prior = number(prior)
                    prior = prior if q["side"] == "YES" else 1-prior
                    if not 0 <= prior <= 1:
                        raise ValueError("invalid_baseline_probability")
                bid, ask = q.get("best_bid"), q.get("best_ask")
                mid = (number(bid)+number(ask))/2 if bid is not None and ask is not None and 0 <= number(bid) <= number(ask) <= 1 else None
                out["contracts"].append(dict(token_id=token, condition_id=q.get("condition_id"),
                    side=q["side"], bucket_label=q.get("bucket_label"), interval_c=interval,
                    probabilities=ps, baseline_probability=prior, market_mid=mid,
                    quote=q, execution=book_scenario(q, ps["full"], as_of, generation, policy),
                    decision="RESEARCH_ONLY_UNCALIBRATED", decision_influence=False))
            out["status"] = "forecast_probability_available"
            seen_tokens.update(event_tokens)
            out["probability_mass_by_variant"] = {v: sum(interval_probability(x, cs) for x in intervals) for v, cs in components.items()}
        except (ValueError, TypeError, KeyError) as exc:
            out.update(reason=str(exc), contracts=[], variants={}, status="unavailable")
        counts[out["status"]] += 1
        events.append(out)
    return dict(schema_version="free_market_model_v2", policy_sha256=fingerprint(policy),
                generated_at_utc=as_of.isoformat(), capture_generation_id=generation,
                forecast_cycle_utc=direct_payload["cycle_utc"], coordinate_scope_sha256=scope,
                shadow_only=True, decision_influence=False, live_trading_allowed=False,
                promotion_status="NOT_PROMOTED", events=events,
                summary=dict(counts, contracts=sum(len(e["contracts"]) for e in events)),
                rejected_forecasts={"direct": rejected_direct, "aligned": rejected_aligned},
                limits=["uncalibrated_probabilities", "sampling_adjustment_is_experimental",
                        "no_intraday_observation_conditioning", "no_order_execution_or_portfolio",
                        "fee_scenarios_are_not_observed_fees", "full_resolution_rule_text_not_in_passport",
                        "same_family_models_not_independent", "no_exact_WRH_replacement"])
