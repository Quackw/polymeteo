#!/usr/bin/env python3
"""Causal development replay for the frozen Cycle 6 rotation contract.

This tool is deliberately outside the forward cohort.  It reuses the frozen
production selector and execution/exit accounting, reads archived generations
chronologically, and never writes the live Cycle 6 state.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from work import build_pre_reached_next_degree_flip_shadow_v1 as engine
from work import build_weather_confirmed_rotation_cycle6_v1 as rotation
from work import build_weather_exact_next_degree_cycle5_evidence_v2 as evidence


SCHEMA = "weather_confirmed_rotation_cycle6_replay_v1"
EMPTY_CLOSEOUTS = {"passports": {}}


def compact_row(row: Mapping[str, Any], *, gate: bool) -> dict[str, Any]:
    receipt = row.get("source_authority_receipt") or {}
    value = {
        "capture_generation_id": row.get("capture_generation_id"),
        "observed_at_utc": row.get("observed_at_utc"),
        "station": row.get("station"),
        "local_date": row.get("local_date"),
        "event_slug": row.get("event_slug"),
        "source_authority_receipt": {
            "audit_verdict": receipt.get("audit_verdict"),
            "source_conflict": receipt.get("source_conflict"),
            "potential_stale_source_conflict": receipt.get(
                "potential_stale_source_conflict"
            ),
            "authorized_max_c": receipt.get("authorized_max_c"),
        },
    }
    if gate:
        value.update({
            "family": row.get("family"),
            "phase": row.get("phase"),
            "fifth_layer_verdict": row.get("fifth_layer_verdict"),
            "one_more_or_hotter_probability_given_snapshot": row.get(
                "one_more_or_hotter_probability_given_snapshot"
            ),
            "reasons": list(row.get("reasons") or []),
        })
    return value


def read_json_any(path: Path) -> dict[str, Any]:
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(path, "rt", encoding="utf-8") as stream:
            value = json.load(stream)
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def iter_jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            for line in stream:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    yield value


def compact_architectures(
    journal_paths: Iterable[Path], contract: Mapping[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """Keep only exact entry gates and unique clean authority highs."""
    boundary = datetime(1970, 1, 1, tzinfo=timezone.utc)
    rows_by_generation: dict[str, dict[str, Any]] = {}
    generated_at: dict[str, datetime] = {}
    counts: Counter[str] = Counter()
    for row in iter_jsonl(journal_paths):
        counts["journal_rows"] += 1
        generation = str(row.get("capture_generation_id") or "")
        observed = engine.parse_time(row.get("observed_at_utc"))
        if not generation or observed is None:
            counts["invalid_identity_or_clock"] += 1
            continue
        if observed > generated_at.get(generation, boundary):
            generated_at[generation] = observed
        generation_rows = rows_by_generation.setdefault(
            generation, {"gates": {}, "highs": {}},
        )
        clean = engine.clean_authority(row)
        if clean:
            receipt = row.get("source_authority_receipt") or {}
            high = engine.number(receipt.get("authorized_max_c"))
            authority_key = (
                str(row.get("station") or "").upper(),
                str(row.get("local_date") or ""),
            )
            generation_rows["highs"].setdefault(authority_key, set()).add(high)
        if row.get("family") != "CONDITIONAL_OVERSHOOT":
            continue
        synthetic = {"observations": [row]}
        gates, _ = rotation.clean_gate_rows(synthetic, contract, boundary)
        if gates:
            key = next(iter(gates))
            generation_rows["gates"].setdefault(key, compact_row(row, gate=True))
            counts["exact_gate_rows"] += 1
    architectures: dict[str, dict[str, Any]] = {}
    for generation, keyed in rows_by_generation.items():
        at = generated_at.get(generation)
        if at is None:
            continue
        architectures[generation] = {
            "capture_generation_id": generation,
            "generated_at_utc": at.isoformat(),
            "gate_rows": list(keyed["gates"].values()),
            "authority_highs": [
                {"station": station, "local_date": local_date, "values": sorted(values)}
                for (station, local_date), values in keyed["highs"].items()
            ],
        }
    counts["compact_generations"] = len(architectures)
    counts["compact_gate_rows"] = sum(len(row["gate_rows"]) for row in architectures.values())
    counts["compact_authority_keys"] = sum(len(row["authority_highs"]) for row in architectures.values())
    return architectures, dict(counts)


def materialize_architecture(compact: Mapping[str, Any]) -> dict[str, Any]:
    observations = list(compact.get("gate_rows") or [])
    for item in compact.get("authority_highs") or []:
        for high in item.get("values") or []:
            observations.append({
                "station": item.get("station"),
                "local_date": item.get("local_date"),
                "source_authority_receipt": {
                    "audit_verdict": "GREEN",
                    "source_conflict": False,
                    "potential_stale_source_conflict": False,
                    "authorized_max_c": high,
                },
            })
    return {
        "schema_version": engine.ARCHITECTURE_SCHEMA,
        "capture_generation_id": compact.get("capture_generation_id"),
        "generated_at_utc": compact.get("generated_at_utc"),
        "observations": observations,
        "safety": dict(engine.SAFETY),
    }


def atomic_paths(archive: Path) -> list[Path]:
    paths = [*archive.glob("*.json"), *archive.glob("*.json.gz")]
    return sorted(paths, key=lambda path: (path.stat().st_mtime_ns, path.name))


def generation_from_atomic_path(path: Path) -> str:
    name = path.name
    for suffix in (".json.gz", ".json"):
        if name.endswith(suffix):
            return name[:-len(suffix)]
    return ""


def opportunity_subset(state: Mapping[str, Any], dates: set[str]) -> list[Mapping[str, Any]]:
    return [
        row for row in (state.get("opportunities") or {}).values()
        if isinstance(row, Mapping) and str(row.get("local_date") or "") in dates
    ]


def subset_summary(state: Mapping[str, Any], dates: set[str]) -> dict[str, Any]:
    opportunities = opportunity_subset(state, dates)
    return {
        "local_dates": sorted(dates),
        "economic_opportunities": len(opportunities),
        "MARKET_TAKER": engine.lane_summary(opportunities, "MARKET_TAKER"),
        "LIMIT_IMPROVE_ONE_TICK": engine.lane_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
        "split_MARKET_TAKER": evidence.split_summary(opportunities, "MARKET_TAKER"),
        "split_LIMIT_IMPROVE_ONE_TICK": evidence.split_summary(opportunities, "LIMIT_IMPROVE_ONE_TICK"),
    }


def replay(
    *, contract_path: Path, journals: list[Path], archive: Path,
    closeouts_path: Path, holdout_dates: int,
) -> dict[str, Any]:
    contract, contract_sha = rotation.load_contract(contract_path)
    architectures, compaction = compact_architectures(journals, contract)
    state: dict[str, Any] | None = None
    last_atomic: dict[str, Any] = {}
    last_architecture: dict[str, Any] = {}
    previous_captured: datetime | None = None
    counts: Counter[str] = Counter()
    all_events: list[dict[str, Any]] = []
    for path in atomic_paths(archive):
        counts["atomic_files_seen"] += 1
        indexed_generation = generation_from_atomic_path(path)
        compact_architecture = architectures.get(indexed_generation)
        if compact_architecture is None:
            counts["atomic_skipped_by_filename_generation_index"] += 1
            continue
        atomic = read_json_any(path)
        generation = str(atomic.get("capture_generation_id") or "")
        if generation != indexed_generation:
            raise ValueError(f"atomic filename/content generation mismatch at {path}")
        architecture = materialize_architecture(compact_architecture)
        captured = engine.parse_time(atomic.get("captured_at_utc"))
        architecture_at = engine.parse_time(architecture.get("generated_at_utc"))
        if captured is None or architecture_at is None or captured > architecture_at:
            counts["causal_clock_rejected"] += 1
            continue
        if previous_captured is not None and captured <= previous_captured:
            raise ValueError(f"atomic archive is not strictly chronological at {path}")
        previous_captured = captured
        counts["aligned_generations"] += 1
        reference = architecture_at
        if state is None:
            state = rotation.initialize_state(
                architecture, atomic, contract_sha, reference=reference,
            )
            counts["baseline_generations"] += 1
        else:
            state, _, events = rotation.process_cycle(
                architecture, atomic, EMPTY_CLOSEOUTS, state, contract,
                contract_sha, reference=reference,
            )
            all_events.extend(events)
        last_atomic, last_architecture = atomic, architecture
    if state is None:
        raise ValueError("no causally aligned archived generations were replayable")
    closeouts = read_json_any(closeouts_path)
    passport_times = [
        engine.parse_time(row.get("collected_at_utc"))
        for row in (closeouts.get("passports") or {}).values()
        if isinstance(row, Mapping)
    ]
    reference = max(
        [datetime.now(timezone.utc), *[row for row in passport_times if row is not None]],
    )
    state, report, official_events = rotation.process_cycle(
        last_architecture, last_atomic, closeouts, state, contract, contract_sha,
        reference=reference, new_entries_allowed=False,
    )
    all_events.extend(official_events)
    opportunity_dates = sorted({
        str(row.get("local_date")) for row in (state.get("opportunities") or {}).values()
        if isinstance(row, Mapping) and row.get("local_date")
    })
    source_dates = sorted({
        str(row.get("local_date"))
        for architecture in architectures.values()
        for row in architecture.get("authority_highs") or []
        if row.get("local_date")
    })
    dates = source_dates or opportunity_dates
    split = max(0, len(dates) - max(0, holdout_dates))
    development_dates, holdout = set(dates[:split]), set(dates[split:])
    event_counts = Counter(str(row.get("event") or "unknown") for row in all_events)
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": reference.isoformat(),
        "mode": "HISTORICAL_DEVELOPMENT_REPLAY_NOT_FORWARD_VALIDATION",
        "contract_sha256": contract_sha,
        "source": {
            "journal_paths": [str(path) for path in journals],
            "atomic_archive": str(archive),
            "official_closeouts": str(closeouts_path),
        },
        "compaction": compaction,
        "replay_counts": dict(counts),
        "event_counts": dict(sorted(event_counts.items())),
        "full_replay_report": report,
        "chronological_split": {
            "source_local_dates": dates,
            "development": subset_summary(state, development_dates),
            "late_holdout": subset_summary(state, holdout),
            "late_holdout_is_internal_only": True,
            "forward_profit_proven": False,
        },
        "opportunities": list((state.get("opportunities") or {}).values()),
        "bottom_shadow_observations": list((state.get("bottom_shadow_observations") or {}).values()),
        "safety": dict(engine.SAFETY),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--journal", type=Path, action="append", required=True)
    parser.add_argument("--atomic-archive", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--holdout-dates", type=int, default=2)
    args = parser.parse_args()
    result = replay(
        contract_path=args.contract, journals=args.journal,
        archive=args.atomic_archive, closeouts_path=args.official_closeouts,
        holdout_dates=args.holdout_dates,
    )
    engine.atomic_json(args.output, result)
    print(engine.canonical({
        "output": str(args.output),
        "opportunities": result["full_replay_report"]["economic_opportunities"],
        "late_holdout_dates": result["chronological_split"]["late_holdout"]["local_dates"],
        **engine.SAFETY,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
