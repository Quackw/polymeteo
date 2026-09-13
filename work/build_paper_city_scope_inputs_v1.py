#!/usr/bin/env python3
"""Build entry-only inputs with the unchanged, frozen free-model implementation.

Only the three paper entry services see these directories through systemd bind
mounts. Weather collectors, source score journals and legacy position quotes
continue to see the original full inputs. Failure leaves a stale restricted
packet: the existing freshness gates block entry while closeouts keep running.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.paper_city_scope_v1 import load_policy, project_passport
from work.run_free_market_model_v2 import run as run_frozen_model


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".incoming")
    tmp.write_text(json.dumps(value, sort_keys=True, allow_nan=False) + "\n")
    tmp.replace(path)


def run(root=ROOT):
    output = root / "outputs/paper_city_scope_inputs_v1"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy = load_policy(root / "config/paper_city_scope_v1.json")
        source = root / "outputs/atomic_probability_passport/latest.json"
        if source.stat().st_size > 16000000:
            raise ValueError("city_scope_source_too_large")
        raw = source.read_bytes()
        parent_sha = hashlib.sha256(raw).hexdigest()
        projected = project_passport(json.loads(raw), policy, parent_sha)
        view = output / "view"
        # Only data/config are redirected. The frozen runner hashes its real
        # executing sources, not this data root; its identity remains truthful.
        for rel in ["config/free_forecast_plan_v1.json", "config/free_market_model_v2.json",
                    "outputs/free_forecast_pair_v1/latest.json", "outputs/pair_market_settlement_cache.json"]:
            link = view / rel
            link.parent.mkdir(parents=True, exist_ok=True)
            expected = root / rel
            if link.is_symlink():
                if link.resolve() != expected.resolve():
                    raise ValueError("city_scope_unexpected_symlink")
            elif link.exists():
                raise ValueError("city_scope_unexpected_file")
            else:
                link.symlink_to(expected)
        passport_path = view / "outputs/atomic_probability_passport/latest.json"
        write_json(passport_path, projected)
        native = run_frozen_model(view, view / "outputs/free_market_model_v2_pair_v1")
        if any(event["station"] not in policy["active_stations"] for event in native["events"]):
            raise ValueError("city_scope_model_outside_allowlist")
        if native["input_sha256"]["passport"] != hashlib.sha256(passport_path.read_bytes()).hexdigest():
            raise ValueError("city_scope_packet_binding_failed")
        report = dict(schema_version="paper_city_scope_inputs_v1", status="OK",
                      generated_at_utc=datetime.now(timezone.utc).isoformat(),
                      policy=policy, parent_passport_sha256=parent_sha,
                      capture_generation_id=native["capture_generation_id"],
                      retained_stations=sorted({event["station"] for event in native["events"]}),
                      retained_events=len(native["events"]),
                      excluded_events=projected["paper_city_scope"]["excluded_events"],
                      model_identity=native["model_identity"], original_journals_modified=False,
                      existing_position_closeouts_scoped=False, actual_orders_sent=False)
        write_json(output / "latest.json", report)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    print(json.dumps(run(parser.parse_args().root), sort_keys=True))
