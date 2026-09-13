#!/usr/bin/env python3
"""Read-only paired Exact replay: full current inputs vs the same inputs without optional forecasts.

This measures current decision dependence, not profitability or future value.
No network requests, live reports, positions, gates or runtime state are written.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import shutil
import tempfile


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def run(root, source_path, output):
    sys.path.insert(0, str(root))
    from core.atomic_probability_passport import build_atomic_probability_passport
    from forecast.normal_bucket_probabilities import load_normal_error_calibration, load_run_matched_normal_error_calibration
    sys.path.insert(0, "/tmp/polymeteo-source-comparison-deps")
    import ijson
    output.parent.mkdir(parents=True, exist_ok=True)
    frozen = output.with_name(output.stem + ".source.json")
    with source_path.open("rb") as source_stream, frozen.open("wb") as destination:
        shutil.copyfileobj(source_stream, destination, 1024 * 1024)
    with frozen.open("rb") as stream:
        source_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    source = {}
    with frozen.open("rb") as stream:
        for prefix, event, value in ijson.parse(stream, use_float=True):
            if prefix in {"captured_at_utc", "capture_generation_id", "schema_version"} and event == "string":
                source[prefix] = value
            if "captured_at_utc" in source and "capture_generation_id" in source:
                break
    reference = datetime.fromisoformat(source["captured_at_utc"].replace("Z", "+00:00"))
    calibrations = {}

    def normal(station, local_date):
        key = ("normal", station, local_date)
        if key not in calibrations:
            calibrations[key] = load_normal_error_calibration(station, target_local_date=local_date)
        return calibrations[key]

    def matched(station, local_date, station_timezone, provenance):
        key = ("matched", station, local_date, station_timezone, canonical(provenance))
        if key not in calibrations:
            calibrations[key] = load_run_matched_normal_error_calibration(station,
                target_local_date=local_date, station_timezone=station_timezone,
                forecast_run_provenance=provenance)
        return calibrations[key]

    def build(payload):
        return build_atomic_probability_passport(payload, calibration_loader=normal,
            run_matched_calibration_loader=matched, reference_utc=reference,
            max_snapshot_age_minutes=20)

    removed = Counter()
    optional_forecasts = {"herbie", "gefs", "aigefs", "hgefs", "hrrr", "nbm"}
    fields = ("model", "probability_surface", "ladder_roles", "strategy_roles",
              "source_status", "source_missing", "source_pending")
    def indexed(report):
        return {"|".join(str(e.get(k) or "") for k in ["icao", "local_date", "event_slug"]):
                {k: e.get(k) for k in fields} for e in report.get("events", [])}
    a, b, model_sets = {}, {}, Counter()
    # The builder groups independently by station/date/event. Partition on disk
    # to avoid retaining every repeated weather context in the 80 MB snapshot.
    with tempfile.TemporaryDirectory(prefix="source-event-partitions-") as directory:
        paths, handles = {}, {}
        try:
            with frozen.open("rb") as stream:
                for row in ijson.items(stream, "rows.item", use_float=True):
                    key = "|".join(str(row.get(k) or "") for k in ["icao", "local_date", "event_slug"])
                    if key not in paths:
                        paths[key] = Path(directory) / (hashlib.sha256(key.encode()).hexdigest() + ".jsonl")
                        handles[key] = paths[key].open("w")
                    handles[key].write(canonical(row) + "\n")
        finally:
            for handle in handles.values():
                handle.close()
        for key, path in sorted(paths.items()):
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            baseline = build({**source, "rows": rows})
            candidate_rows = []
            for row in rows:
                models = row.get("model_features") or {}
                removed.update(k for k in models if k in optional_forecasts)
                candidate_rows.append({**row, "model_features": {k: v for k, v in models.items() if k not in optional_forecasts}})
            candidate = build({**source, "rows": candidate_rows})
            a.update(indexed(baseline)); b.update(indexed(candidate))
            model_sets.update("+".join(e.get("model", {}).get("forecast_models") or []) for e in baseline.get("events", []))
    changed = [k for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
    result = {"schema_version": "optional_source_input_comparison_v1",
              "generated_at_utc": datetime.now(timezone.utc).isoformat(),
              "capture_generation_id": source.get("capture_generation_id"),
              "source_sha256": source_digest, "events": len(a),
              "removed_model_features_by_book_row": dict(removed),
              "model_sets": dict(model_sets),
              "changed_events": changed, "unchanged_events": len(a) - len(changed),
              "probability_and_role_results_identical": not changed,
              "baseline_sha256": hashlib.sha256(canonical(a).encode()).hexdigest(),
              "candidate_sha256": hashlib.sha256(canonical(b).encode()).hexdigest(),
              "limits": ["single_frozen_generation", "event_partitioned_replay", "current_input_dependence_only", "not_a_profitability_test", "does_not_remove_indirect_upstream_consumers"],
              "safety": {"orders_sent": False, "live_changed": False, "risk_changed": False, "telegram_sent": False}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.root, args.input, args.output)
