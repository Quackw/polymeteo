#!/usr/bin/env python3
"""Build a pre-boundary remaining-gain calibration from official closeouts.

Historical rows train magnitude only.  They never become paper positions or
reported strategy PnL.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Mapping


ROOT = Path(__file__).resolve().parents[1]


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def rate_band(trend_30m_c: float) -> str:
    rate = trend_30m_c * 2.0
    if rate < 0.8:
        return "below_heating_threshold"
    if rate < 2.0:
        return "heating_0_8_to_2_0_cph"
    if rate < 4.0:
        return "heating_2_0_to_4_0_cph"
    return "heating_above_4_0_cph"


def clock_minute(value: Any) -> int | None:
    try:
        hour, minute = str(value or "").split(":", 1)
        result = int(hour) * 60 + int(minute[:2])
    except (TypeError, ValueError):
        return None
    return result if 0 <= result < 1440 else None


def phase_band(local_time: Any, profile: Mapping[str, Any]) -> str | None:
    try:
        observed = datetime.fromisoformat(str(local_time or "")).hour * 60 + datetime.fromisoformat(str(local_time or "")).minute
    except ValueError:
        return None
    p10 = clock_minute(profile.get("p10_local"))
    p50 = clock_minute(profile.get("median_peak_local"))
    p90 = clock_minute(profile.get("p90_local"))
    if None in {p10, p50, p90}:
        return None
    assert p10 is not None and p50 is not None and p90 is not None
    if observed < p10:
        return "BEFORE_P10"
    if observed < p50:
        return "P10_TO_P50"
    if observed <= p90:
        return "P50_TO_P90"
    return "AFTER_P90"


def quantile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * probability
    lower = math.floor(position); upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def build(
    journal: Path, closeouts: dict[str, Any], *, training_cutoff: datetime,
    min_samples: int, profiles: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    passports = closeouts.get("passports") if isinstance(closeouts.get("passports"), dict) else {}
    samples: dict[tuple[str, str, float], dict[str, Any]] = {}
    station_profiles = (
        profiles.get("stations") if isinstance((profiles or {}).get("stations"), dict) else {}
    )
    rejected = {"invalid": 0, "post_cutoff": 0, "unsettled": 0, "not_at_max": 0, "profile_missing": 0}
    try:
        handle = journal.open(encoding="utf-8")
    except OSError:
        handle = []
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                rejected["invalid"] += 1; continue
            recorded = parse_time(row.get("recorded_at_utc"))
            station = str(row.get("icao") or "").upper(); local_date = str(row.get("local_date") or "")
            if recorded is None or not station or not local_date:
                rejected["invalid"] += 1; continue
            if recorded >= training_cutoff:
                rejected["post_cutoff"] += 1; continue
            passport = passports.get(f"{station}|{local_date}")
            if not isinstance(passport, dict) or passport.get("status") != "PROVEN" or passport.get("source_finalized") is not True:
                rejected["unsettled"] += 1; continue
            snapshot = row.get("weather_snapshot") if isinstance(row.get("weather_snapshot"), dict) else {}
            current = number(snapshot.get("current_temp_c")); maximum = number(snapshot.get("observed_max_c"))
            trend = number(snapshot.get("trend_30m_c")); official = number(passport.get("official_daily_max_c"))
            if None in {current, maximum, trend, official}:
                rejected["invalid"] += 1; continue
            assert current is not None and maximum is not None and trend is not None and official is not None
            if current < maximum - 0.05:
                rejected["not_at_max"] += 1; continue
            profile = station_profiles.get(station) if isinstance(station_profiles.get(station), dict) else {}
            phase = phase_band(snapshot.get("local_time"), profile)
            if phase is None:
                rejected["profile_missing"] += 1; continue
            remaining = max(0.0, official - maximum)
            key = (station, local_date, round(maximum, 3))
            candidate = {
                "station": station, "local_date": local_date,
                "observed_at_utc": snapshot.get("observed_at_utc"),
                "recorded_at_utc": recorded.isoformat(), "observed_max_c": maximum,
                "trend_30m_c": trend, "rate_band": rate_band(trend), "phase_band": phase,
                "official_daily_max_c": official, "remaining_gain_c": remaining,
            }
            previous = samples.get(key)
            if previous is None or candidate["recorded_at_utc"] < previous["recorded_at_utc"]:
                samples[key] = candidate
    groups: dict[str, list[float]] = {}
    phase_groups: dict[str, list[float]] = {}
    for sample in samples.values():
        groups.setdefault(sample["rate_band"], []).append(sample["remaining_gain_c"])
        phase_groups.setdefault(sample["phase_band"], []).append(sample["remaining_gain_c"])
    calibration = {}
    for band, values in sorted(groups.items()):
        calibration[band] = {
            "status": "PROVEN" if len(values) >= min_samples else "NO_EVIDENCE",
            "sample_count": len(values), "independent_station_days": len({
                (row["station"], row["local_date"])
                for row in samples.values() if row["rate_band"] == band
            }),
            "low_c": round(quantile(values, .10), 3),
            "median_c": round(quantile(values, .50), 3),
            "high_c": round(quantile(values, .90), 3),
        }
    phase_calibration = {}
    for band, values in sorted(phase_groups.items()):
        independent_days = len({
            (row["station"], row["local_date"])
            for row in samples.values() if row["phase_band"] == band
        })
        phase_calibration[band] = {
            "status": (
                "PROVEN" if len(values) >= min_samples and independent_days >= 10
                else "NO_EVIDENCE"
            ),
            "sample_count": len(values),
            "independent_station_days": independent_days,
            "low_c": round(quantile(values, .10), 3),
            "median_c": round(quantile(values, .50), 3),
            "high_c": round(quantile(values, .90), 3),
            "probability_gain_ge_0_5": round(sum(value >= .5 for value in values) / len(values), 4),
            "probability_gain_ge_1_0": round(sum(value >= 1.0 for value in values) / len(values), 4),
        }
    payload = {
        "schema_version": "fast_causal_heating_replay_v1",
        "purpose": "remaining_gain_calibration_only_not_strategy_pnl",
        "training_cutoff_utc": training_cutoff.isoformat(),
        "minimum_samples_per_band": min_samples,
        "sample_count": len(samples),
        "independent_station_days": len({(x[0], x[1]) for x in samples}),
        "calibration": calibration,
        "phase_calibration": phase_calibration,
        "rejected": rejected,
        "official_settlement_only": True,
        "paper_positions_created": 0,
        "safety": {
            "paper_only": True, "shadow_only": True, "decision_influence": False,
            "orders_sent": False, "telegram_sent": False,
        },
    }
    payload["calibration_sha256"] = hashlib.sha256(
        json.dumps({"rate": calibration, "phase": phase_calibration}, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--training-cutoff-utc", required=True)
    parser.add_argument("--min-samples", type=int, default=20)
    parser.add_argument("--profiles", type=Path, default=ROOT / "config/peak_timing_profiles.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cutoff = parse_time(args.training_cutoff_utc)
    if cutoff is None:
        raise SystemExit("invalid training cutoff")
    try:
        closeouts = json.loads(args.official_closeouts.read_text())
    except (OSError, json.JSONDecodeError):
        closeouts = {}
    try:
        profiles = json.loads(args.profiles.read_text())
    except (OSError, json.JSONDecodeError):
        profiles = {}
    result = build(args.journal, closeouts, training_cutoff=cutoff, min_samples=args.min_samples, profiles=profiles)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    incoming = args.output.with_name(args.output.name + ".incoming")
    incoming.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    os.replace(incoming, args.output)
    print(json.dumps({k: result[k] for k in ("sample_count", "independent_station_days", "calibration_sha256")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
