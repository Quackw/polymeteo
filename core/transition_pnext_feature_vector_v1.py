"""Canonical flattening and causal clocks for Transition V2 P(next) features."""

from __future__ import annotations

from core.transition_dataset_v2 import parse_time


NUMERIC = (
    "forecast_minus_observed", "model_disagreement", "heating_velocity",
    "heating_acceleration", "time_since_last_high", "number_of_recent_highs",
)
CLOUDS = ("CLR", "FEW", "SCT", "BKN", "OVC")
SELECTED_FEATURES = NUMERIC + ("time_to_peak", "wind", "cloud", "precipitation")
FEATURE_NAMES = NUMERIC + (
    "time_to_peak_p50", "wind_speed_knots",
) + tuple(f"cloud_{value}" for value in CLOUDS) + (
    "precip_any", "rain_or_shower", "thunder", "fog_or_mist",
    "plateau_rate", "reheat_rate", "reversal_rate", "market_unit_f",
)


def causal_clock_reason(row, context, *, require_label=True):
    decision = parse_time(row.get("decision_at_utc"))
    if decision is None:
        return "DECISION_CLOCK_INVALID"
    if require_label:
        label_known = parse_time(row.get("label_known_at_utc"))
        if label_known is None or label_known <= decision:
            return "LABEL_CLOCK_INVALID"
    snapshot = row.get("feature_snapshot") or {}
    for name in SELECTED_FEATURES:
        feature = snapshot.get(name) or {}
        known = parse_time(feature.get("known_at_utc"))
        observed = parse_time(feature.get("observed_at_utc"))
        if known is None or observed is None:
            continue
        if observed > known or known > decision:
            return f"FEATURE_CLOCK_INVALID:{name}"
    history_known = parse_time(context.get("latest_history_known_at_utc"))
    if history_known is not None and history_known >= decision:
        return "HISTORY_CLOCK_INVALID"
    return None


def missing_required_features(row, context):
    snapshot = row.get("feature_snapshot") or {}
    missing = []
    for name in NUMERIC:
        value = (snapshot.get(name) or {}).get("value")
        if not isinstance(value, (int, float)):
            missing.append(name)
    peak = (snapshot.get("time_to_peak") or {}).get("value") or {}
    if not isinstance(peak.get("p50"), (int, float)):
        missing.append("time_to_peak.p50")
    wind = (snapshot.get("wind") or {}).get("value") or {}
    if not isinstance(wind.get("speed_knots"), (int, float)):
        missing.append("wind.speed_knots")
    cloud = (snapshot.get("cloud") or {}).get("value")
    if cloud not in CLOUDS:
        missing.append("cloud")
    phenomena = (snapshot.get("precipitation") or {}).get("value")
    if not isinstance(phenomena, list):
        missing.append("precipitation")
    for name in ("historical_plateau_context", "historical_reheat_context", "historical_reversal_context"):
        rate = (context.get(name) or {}).get("rate")
        if not isinstance(rate, (int, float)):
            missing.append(f"{name}.rate")
    return missing


def extract(row, context):
    if missing_required_features(row, context):
        return None
    snapshot = row.get("feature_snapshot") or {}
    values = [float((snapshot.get(name) or {})["value"]) for name in NUMERIC]
    peak = (snapshot.get("time_to_peak") or {}).get("value") or {}
    values.append(float(peak["p50"]))
    wind = (snapshot.get("wind") or {}).get("value") or {}
    values.append(float(wind["speed_knots"]))
    cloud = (snapshot.get("cloud") or {}).get("value")
    values.extend(1.0 if cloud == name else 0.0 for name in CLOUDS)
    phenomena = (snapshot.get("precipitation") or {}).get("value")
    codes = " ".join(str(value).upper() for value in phenomena)
    values.extend([
        float(bool(phenomena)), float("RA" in codes or "DZ" in codes or "SH" in codes),
        float("TS" in codes), float("FG" in codes or "BR" in codes),
    ])
    for name in ("historical_plateau_context", "historical_reheat_context", "historical_reversal_context"):
        values.append(float((context.get(name) or {})["rate"]))
    values.append(1.0 if row.get("market_units") == "F" else 0.0)
    return values
