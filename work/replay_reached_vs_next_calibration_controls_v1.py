#!/usr/bin/env python3
"""Read-only historical control replay for reached-vs-next calibration.

The replay is diagnostic only.  Its rows never initialize or update the
prospective runtime state and can never authorize a paper entry.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "work") not in sys.path:
    sys.path.insert(0, str(ROOT / "work"))

import build_reached_vs_next_calibration_shadow_v1 as calibration


def iter_jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        try:
            stream = path.open("r", encoding="utf-8")
        except OSError:
            continue
        with stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    yield value


def replay(
    observations: Iterable[Mapping[str, Any]],
    closeouts: Mapping[str, Any],
    *, reference: datetime,
) -> dict[str, Any]:
    exclusions: Counter[str] = Counter()
    eligible: list[dict[str, Any]] = []
    for raw in observations:
        candidate, reason = calibration._eligible_observation(raw)
        if candidate is None:
            if raw.get("family") == "REACHED_BUCKET_RECEIVER":
                exclusions[reason] += 1
            continue
        eligible.append(candidate)
    eligible.sort(key=lambda row: str(row.get("observed_at_utc") or ""))
    passports = calibration._passport_index(closeouts)
    samples: dict[str, dict[str, Any]] = {}
    for candidate in eligible:
        key = candidate["station_day_id"]
        if key in samples:
            exclusions["later_same_station_day_observation"] += 1
            continue
        observed = calibration.parse_time(candidate.get("observed_at_utc"))
        if observed is None:
            exclusions["observation_time_invalid"] += 1
            continue
        for prior_key, prior_sample in list(samples.items()):
            if prior_sample.get("status") != "PENDING_OFFICIAL_CLOSEOUT":
                continue
            passport = passports.get(prior_key)
            if passport is None:
                continue
            resolved, _ = calibration.resolve_sample(
                prior_sample, passport, reference=observed,
            )
            if resolved is not None:
                samples[prior_key] = resolved
        prior = calibration._prior_samples(samples.values(), observed=observed)
        receipt = calibration.calibrate_probability(
            float(candidate["base_probability_reached_final"]),
            phase=str(candidate.get("phase") or ""),
            verdict=str(candidate.get("fifth_layer_verdict") or ""),
            prior_samples=prior,
        )
        samples[key] = {
            **candidate,
            "schema_version": "reached_vs_next_calibration_control_replay_sample_v1",
            "sample_id": calibration.digest({
                "control_replay": True,
                "station_day_id": key,
                "observation_id": candidate.get("observation_id"),
            }),
            "status": "PENDING_OFFICIAL_CLOSEOUT",
            "frozen_at_utc": candidate["observed_at_utc"],
            "calibrated_probability_reached_final": receipt[
                "probability_reached_final"
            ],
            "calibrated_probability_next_or_hotter": receipt[
                "probability_next_or_hotter"
            ],
            "calibration_receipt": receipt,
            "decision_influence": False,
        }
    for key, sample in list(samples.items()):
        if sample.get("status") != "PENDING_OFFICIAL_CLOSEOUT":
            continue
        passport = passports.get(key)
        if passport is None:
            continue
        resolved, reason = calibration.resolve_sample(
            sample, passport, reference=reference,
        )
        if resolved is not None:
            samples[key] = resolved
        elif reason == "official_final_below_settlement_authorized_reached_bucket":
            samples[key] = {
                **sample,
                "status": "QUARANTINED_SOURCE_CONTRADICTION",
                "quarantine_reason": reason,
            }
    state = {
        "activation_boundary_utc": None,
        "last_processed_capture_generation_id": None,
        "samples": samples,
    }
    report = calibration.build_report(state, reference=reference)
    return {
        "schema_version": "reached_vs_next_calibration_control_replay_v1",
        "generated_at_utc": reference.isoformat(),
        "summary": report["summary"],
        "exclusion_counts": dict(sorted(exclusions.items())),
        "samples": sorted(
            samples.values(), key=lambda row: str(row.get("observed_at_utc") or "")
        ),
        "contract": {
            "diagnostic_only": True,
            "runtime_state_influence": False,
            "paper_entry_influence": False,
            "first_eligible_observation_per_station_day": True,
            "official_closeout_required": True,
            "causal_prior_cutoff_enforced": True,
        },
        "safety": dict(calibration.SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--architecture-journal", type=Path, action="append", required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    board = replay(
        iter_jsonl(args.architecture_journal),
        calibration.read_json(args.official_closeouts),
        reference=datetime.now(timezone.utc),
    )
    calibration.atomic_json(args.output, board)
    print(calibration.canonical({
        "summary": board["summary"],
        "exclusion_counts": board["exclusion_counts"],
        **calibration.SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
