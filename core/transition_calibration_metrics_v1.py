"""Frozen station-day-weighted probability metrics for Transition Edge V1."""

from __future__ import annotations

from collections import defaultdict
import math
import random
from typing import Any, Iterable, Mapping


FIXED_BINS = tuple((index / 10.0, (index + 1) / 10.0) for index in range(10))


def calibration_eligibility(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Apply the pre-registered 20 day / 5 days per outcome-class rule."""
    by_day: dict[tuple[str, str], list[bool]] = defaultdict(list)
    for row in rows:
        by_day[(str(row.get("station")), str(row.get("station_local_date")))].append(
            bool(row.get("label"))
        )
    # A station-day can contain several reached→next transitions and therefore
    # both row-level outcome classes.  It remains one independent cluster, but
    # may provide class support for both classes.  We never turn its rows into
    # extra independent days.
    yes = sum(any(labels) for labels in by_day.values())
    no = sum(any(not label for label in labels) for labels in by_day.values())
    mixed = sum(len(set(labels)) > 1 for labels in by_day.values())
    eligible = len(by_day) >= 20 and yes >= 5 and no >= 5
    return {
        "status": "ELIGIBLE" if eligible else "INSUFFICIENT_EVIDENCE",
        "training_station_days": len(by_day),
        "yes_station_days": yes,
        "no_station_days": no,
        "mixed_label_station_days": mixed,
        "minimum_training_station_days": 20,
        "minimum_station_days_per_outcome_class": 5,
        "fallback": None if eligible else "RAW_AS_IDENTITY_FALLBACK",
    }


def _validate(rows: Iterable[Mapping[str, Any]], probability_field: str) -> list[dict[str, Any]]:
    result = []
    for row in rows:
        station = str(row.get("station") or "")
        date = str(row.get("station_local_date") or "")
        value = row.get(probability_field)
        if not station or not date or not isinstance(row.get("label"), bool):
            raise ValueError("METRIC_ROW_IDENTITY_OR_LABEL_INVALID")
        if isinstance(value, bool):
            raise ValueError("METRIC_PROBABILITY_INVALID")
        try:
            probability = float(value)
        except (TypeError, ValueError):
            raise ValueError("METRIC_PROBABILITY_INVALID") from None
        if not math.isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("METRIC_PROBABILITY_INVALID")
        result.append({**dict(row), "_probability": probability, "_day": (station, date)})
    if not result:
        raise ValueError("METRIC_ROWS_EMPTY")
    return result


def _weights(rows: list[dict[str, Any]]) -> list[float]:
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        counts[row["_day"]] += 1
    # Each station-day has total weight one. Dividing by the day count turns
    # the total into an average without changing Brier/ECE values.
    days = len(counts)
    return [1.0 / (days * counts[row["_day"]]) for row in rows]


def _point(rows: list[dict[str, Any]]) -> dict[str, Any]:
    weights = _weights(rows)
    brier = sum(weight * (row["_probability"] - int(row["label"])) ** 2 for row, weight in zip(rows, weights))
    accuracy = sum(weight * ((row["_probability"] >= 0.5) == row["label"]) for row, weight in zip(rows, weights))
    bins = []
    ece = 0.0
    for index, (low, high) in enumerate(FIXED_BINS):
        selected = [
            (row, weight) for row, weight in zip(rows, weights)
            if low <= row["_probability"] < high or (index == 9 and row["_probability"] == 1.0)
        ]
        effective = sum(weight for _, weight in selected)
        if selected:
            predicted = sum(weight * row["_probability"] for row, weight in selected) / effective
            actual = sum(weight * int(row["label"]) for row, weight in selected) / effective
            gap = predicted - actual
            ece += effective * abs(gap)
        else:
            predicted = actual = gap = None
        bins.append({
            "bin_index": index,
            "low_inclusive": low,
            "high_exclusive_except_final": high,
            "raw_row_count": len(selected),
            "independent_station_days": len({row["_day"] for row, _ in selected}),
            "effective_weight": effective,
            "predicted_mean": predicted,
            "actual_frequency": actual,
            "calibration_gap": gap,
        })
    return {"brier": brier, "accuracy_at_0_5": accuracy, "ece_fixed_10_bins": ece, "calibration_bins": bins}


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def station_day_metrics(
    rows: Iterable[Mapping[str, Any]], probability_field: str, *,
    bootstrap_replicates: int = 1000, bootstrap_seed: int = 20260822,
) -> dict[str, Any]:
    validated = _validate(rows, probability_field)
    point = _point(validated)
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in validated:
        groups[row["_day"]].append(row)
    day_keys = sorted(groups)
    interval: dict[str, Any]
    if len(day_keys) < 2 or bootstrap_replicates < 100:
        interval = {"status": "INSUFFICIENT_FOR_INTERVAL"}
    else:
        rng = random.Random(bootstrap_seed)
        samples = {"brier": [], "accuracy_at_0_5": [], "ece_fixed_10_bins": []}
        for _ in range(bootstrap_replicates):
            sampled_rows = []
            for sample_index in range(len(day_keys)):
                key = rng.choice(day_keys)
                # Give repeated clusters distinct identities so each sampled
                # cluster receives equal weight in the bootstrap replicate.
                for row in groups[key]:
                    sampled_rows.append({**row, "_day": (key[0], key[1], sample_index)})
            values = _point(sampled_rows)
            for name in samples:
                samples[name].append(values[name])
        interval = {
            "status": "CLUSTER_BOOTSTRAP_STATION_DAY",
            "replicates": bootstrap_replicates,
            "seed": bootstrap_seed,
            "confidence": 0.95,
            "intervals": {
                name: {"low": _percentile(values, 0.025), "high": _percentile(values, 0.975)}
                for name, values in samples.items()
            },
        }
    return {
        "schema_version": "transition_calibration_metrics_v1",
        "probability_field": probability_field,
        "weighting_contract": "EQUAL_TOTAL_WEIGHT_PER_STATION_DAY_ROWS_SPLIT_WITHIN_DAY",
        "observation_count": len(validated),
        "independent_station_day_count": len(day_keys),
        **point,
        "uncertainty": interval,
    }


def paired_difference_metrics(
    rows: Iterable[Mapping[str, Any]], left_field: str, right_field: str, *,
    bootstrap_replicates: int = 1000, bootstrap_seed: int = 20260822,
) -> dict[str, Any]:
    materialized = list(rows)
    left = station_day_metrics(materialized, left_field, bootstrap_replicates=bootstrap_replicates, bootstrap_seed=bootstrap_seed)
    right = station_day_metrics(materialized, right_field, bootstrap_replicates=bootstrap_replicates, bootstrap_seed=bootstrap_seed)
    return {
        "schema_version": "transition_paired_probability_difference_v1",
        "paired_observation_count": len(materialized),
        "paired_station_day_count": left["independent_station_day_count"],
        "left_field": left_field,
        "right_field": right_field,
        "brier_left_minus_right": left["brier"] - right["brier"],
        "accuracy_left_minus_right": left["accuracy_at_0_5"] - right["accuracy_at_0_5"],
        "note": "NEGATIVE_BRIER_DIFFERENCE_FAVOURS_LEFT",
    }
