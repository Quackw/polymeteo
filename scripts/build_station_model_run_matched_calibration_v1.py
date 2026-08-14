#!/usr/bin/env python3
"""Build exact run/horizon matched station error cohorts from frozen evidence.

The input model histories are append-only IFS/AIFS shadow observations.  Truth
is reused from the identity-proven station calibration v2 artifacts, so this
builder performs no network requests and cannot silently change settlement
identity.  Output remains paper/shadow evidence and never places orders.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import tempfile
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

try:
    from forecast.normal_bucket_probabilities import (
        RUN_MATCHED_ANCHOR_RUN,
        RUN_MATCHED_SCHEMA_VERSION,
        build_run_signature,
    )
    from project_paths import BASE_DIR
except ModuleNotFoundError:  # pragma: no cover
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from forecast.normal_bucket_probabilities import (
        RUN_MATCHED_ANCHOR_RUN,
        RUN_MATCHED_SCHEMA_VERSION,
        build_run_signature,
    )
    from project_paths import BASE_DIR


DEFAULT_MODELS = ("aifs", "ifs")
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
CSV_FIELDS = (
    "schema_version",
    "icao",
    "local_date",
    "run_signature",
    "anchor_tmax_c",
    "actual_official_tmax_c",
    "forecast_error_c",
    "anchor_source",
    "anchor_models",
    "anchor_run",
    "forecast_available_at_utc",
    "model_cycles_json",
    "model_generated_json",
    "model_values_json",
    "model_coverage_json",
    "official_source_family",
    "official_available_at_utc",
    "official_availability_basis",
    "official_source_payload_sha256",
    "official_observation_ids",
    "official_observation_names",
    "official_observation_count",
    "station_timezone",
    "truth_artifact_path",
    "truth_artifact_sha256",
)


def parse_utc(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def finite(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence_path(path: Path) -> str:
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return path.name


def read_jsonl(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        try:
            stream = path.open("r", encoding="utf-8")
        except OSError:
            continue
        with stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def valid_model_row(row: Mapping[str, Any], models: set[str]) -> bool:
    return bool(
        str(row.get("icao") or "").strip()
        and len(str(row.get("local_date") or "")) == 10
        and str(row.get("model") or "").strip().lower() in models
        and str(row.get("tz") or "").strip()
        and parse_utc(row.get("cycle_utc")) is not None
        and parse_utc(row.get("generated_at_utc")) is not None
        and finite(row.get("tmax_c")) is not None
        and str(row.get("coverage_status") or "") in {"full_day", "partial_day"}
        and finite(row.get("first_local_hour")) is not None
        and finite(row.get("last_local_hour")) is not None
    )


def select_causal_run_pairs(
    rows: Iterable[Mapping[str, Any]],
    *,
    required_models: Sequence[str] = DEFAULT_MODELS,
) -> dict[tuple[str, str], dict[str, dict[str, dict[str, Any]]]]:
    """Reconstruct every exact pair that could coexist before station-day end."""

    required = tuple(sorted({str(name).lower() for name in required_models}))
    allowed = set(required)
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for raw in rows:
        if not valid_model_row(raw, allowed):
            continue
        key = (
            str(raw.get("icao") or "").strip().upper(),
            str(raw.get("local_date") or "").strip(),
        )
        grouped[key].append(dict(raw))

    output: dict[tuple[str, str], dict[str, dict[str, dict[str, Any]]]] = {}
    for key, candidates in grouped.items():
        timezone_name = str(candidates[0].get("tz") or "")
        try:
            local_day = date.fromisoformat(key[1])
            day_end = datetime.combine(
                local_day + timedelta(days=1), time.min, ZoneInfo(timezone_name),
            ).astimezone(timezone.utc)
        except (KeyError, ValueError):
            continue
        latest: dict[str, dict[str, Any]] = {}
        signatures: dict[str, dict[str, dict[str, Any]]] = {}
        ordered = sorted(
            candidates,
            key=lambda row: (
                parse_utc(row.get("generated_at_utc")) or datetime.max.replace(
                    tzinfo=timezone.utc
                ),
                str(row.get("model") or ""),
            ),
        )
        for row in ordered:
            generated = parse_utc(row.get("generated_at_utc"))
            if generated is None or generated >= day_end:
                continue
            latest[str(row.get("model") or "").lower()] = row
            if any(model not in latest for model in required):
                continue
            provenance = {
                model: {
                    "cycle_utc": latest[model].get("cycle_utc"),
                    "generated_at_utc": latest[model].get("generated_at_utc"),
                    "coverage_status": latest[model].get("coverage_status"),
                    "first_local_hour": latest[model].get("first_local_hour"),
                    "last_local_hour": latest[model].get("last_local_hour"),
                    "lead_count": latest[model].get("lead_count"),
                }
                for model in required
            }
            signature = build_run_signature(
                provenance,
                target_local_date=key[1],
                station_timezone=timezone_name,
            )
            if signature:
                signatures[signature] = {
                    model: dict(latest[model]) for model in required
                }
        if signatures:
            output[key] = signatures
    return output


def load_frozen_truth(
    truth_dir: Path,
) -> dict[tuple[str, str], tuple[dict[str, Any], Path, str]]:
    truth: dict[tuple[str, str], tuple[dict[str, Any], Path, str]] = {}
    for path in sorted(truth_dir.glob("*_forecast_error_memory.csv")):
        station = path.name.split("_", 1)[0].upper()
        digest = sha256(path)
        try:
            stream = path.open("r", encoding="utf-8", newline="")
        except OSError:
            continue
        with stream:
            for row in csv.DictReader(stream):
                local_day = str(row.get("local_date") or "")
                actual = finite(row.get("actual_official_tmax_c"))
                available = parse_utc(row.get("official_available_at_utc"))
                timezone_name = str(row.get("station_timezone") or "")
                if (
                    len(local_day) != 10
                    or actual is None
                    or available is None
                    or not timezone_name
                ):
                    continue
                truth[(station, local_day)] = (dict(row), path, digest)
    return truth


def build_rows(
    pairs: Mapping[
        tuple[str, str], Mapping[str, Mapping[str, Mapping[str, Any]]]
    ],
    truth: Mapping[tuple[str, str], tuple[Mapping[str, Any], Path, str]],
    *,
    required_models: Sequence[str] = DEFAULT_MODELS,
) -> dict[str, list[dict[str, Any]]]:
    required = tuple(sorted({str(name).lower() for name in required_models}))
    result: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (station, local_day), signatures in sorted(pairs.items()):
        frozen = truth.get((station, local_day))
        if frozen is None:
            continue
        official, truth_path, truth_sha = frozen
        actual = finite(official.get("actual_official_tmax_c"))
        if actual is None:
            continue
        for signature, model_rows in sorted(signatures.items()):
            values = {model: float(model_rows[model]["tmax_c"]) for model in required}
            anchor = sum(values.values()) / len(values)
            available = max(
                parse_utc(model_rows[model].get("generated_at_utc"))
                for model in required
            )
            assert available is not None
            cycles = {model: model_rows[model].get("cycle_utc") for model in required}
            generated = {
                model: model_rows[model].get("generated_at_utc") for model in required
            }
            coverage = {
                model: {
                    "coverage_status": model_rows[model].get("coverage_status"),
                    "first_local_hour": model_rows[model].get("first_local_hour"),
                    "last_local_hour": model_rows[model].get("last_local_hour"),
                    "lead_count": model_rows[model].get("lead_count"),
                }
                for model in required
            }
            result[station].append({
                "schema_version": RUN_MATCHED_SCHEMA_VERSION,
                "icao": station,
                "local_date": local_day,
                "run_signature": signature,
                "anchor_tmax_c": round(anchor, 4),
                "actual_official_tmax_c": round(actual, 4),
                "forecast_error_c": round(actual - anchor, 4),
                "anchor_source": "ecmwf_shadow_run_matched_ensemble",
                "anchor_models": "|".join(required),
                "anchor_run": RUN_MATCHED_ANCHOR_RUN,
                "forecast_available_at_utc": available.isoformat(),
                "model_cycles_json": json.dumps(cycles, sort_keys=True, separators=(",", ":")),
                "model_generated_json": json.dumps(generated, sort_keys=True, separators=(",", ":")),
                "model_values_json": json.dumps(values, sort_keys=True, separators=(",", ":")),
                "model_coverage_json": json.dumps(coverage, sort_keys=True, separators=(",", ":")),
                "official_source_family": official.get("official_source_family"),
                "official_available_at_utc": official.get("official_available_at_utc"),
                "official_availability_basis": official.get("official_availability_basis"),
                "official_source_payload_sha256": official.get("official_source_payload_sha256"),
                "official_observation_ids": official.get("official_observation_ids"),
                "official_observation_names": official.get("official_observation_names"),
                "official_observation_count": official.get("official_observation_count"),
                "station_timezone": official.get("station_timezone"),
                "truth_artifact_path": evidence_path(truth_path),
                "truth_artifact_sha256": truth_sha,
            })
    return dict(result)


def atomic_write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-history", action="append", required=True, type=Path)
    parser.add_argument(
        "--truth-dir", type=Path,
        default=BASE_DIR / "config" / "station_model_calibration_v2",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=BASE_DIR / "config" / "station_model_calibration_run_matched_v1",
    )
    args = parser.parse_args()
    histories = read_jsonl(args.model_history)
    pairs = select_causal_run_pairs(histories)
    truth = load_frozen_truth(args.truth_dir)
    station_rows = build_rows(pairs, truth)
    for station, rows in station_rows.items():
        atomic_write_csv(
            args.output_dir / f"{station}_forecast_error_memory.csv", rows,
        )
    station_files = {
        station: {
            "path": f"{station}_forecast_error_memory.csv",
            "sha256": sha256(
                args.output_dir / f"{station}_forecast_error_memory.csv"
            ),
            "rows": len(rows),
        }
        for station, rows in sorted(station_rows.items())
    }
    signature_counts: dict[str, dict[str, int]] = {}
    for station, rows in station_rows.items():
        counts: dict[str, int] = defaultdict(int)
        for row in rows:
            counts[str(row["run_signature"])] += 1
        signature_counts[station] = dict(sorted(counts.items()))
    manifest = {
        "schema_version": RUN_MATCHED_SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "required_models": list(DEFAULT_MODELS),
        "anchor_run": RUN_MATCHED_ANCHOR_RUN,
        "model_history_paths": [evidence_path(path) for path in args.model_history],
        "model_history_sha256": {
            evidence_path(path): sha256(path) for path in args.model_history
        },
        "truth_dir": evidence_path(args.truth_dir),
        "station_count": len(station_rows),
        "row_count": sum(len(rows) for rows in station_rows.values()),
        "station_files": station_files,
        "signature_counts": signature_counts,
        "safety": SAFETY,
    }
    atomic_write_json(args.output_dir / "manifest.json", manifest)
    print(json.dumps({
        "status": "PROVEN" if station_rows else "NO_EVIDENCE",
        "stations": len(station_rows),
        "rows": manifest["row_count"],
        "output_dir": str(args.output_dir),
        "safety": SAFETY,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
