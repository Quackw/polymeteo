#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PULT_SCRIPT = ROOT / "work/build_live_preprint_pult.py"


def load_pult_module():
    spec = importlib.util.spec_from_file_location("build_live_preprint_pult", PULT_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load build_live_preprint_pult.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    pult = load_pult_module()
    now = datetime(2026, 7, 3, 11, 0, tzinfo=timezone.utc)
    market_date = "2026-07-03"
    cases = {
        "LFPB": "open_window",
        "KLAX": "open_window",
        "WSSS": "open_window",
        "NZWN": "near_market_end",
    }
    results = {
        station: pult.local_market_timing(station, market_date, now=now)
        for station in cases
    }
    failures = []
    for station, expected in cases.items():
        actual = results[station]["market_timing_status"]
        if actual != expected:
            failures.append(f"{station}: expected {expected}, got {actual}")
        if results[station].get("market_timezone") in {"", "UTC"}:
            failures.append(f"{station}: missing real timezone")
        if not results[station].get("market_local_time"):
            failures.append(f"{station}: missing local time")

    statuses = {row["market_timing_status"] for row in results.values()}
    if len(statuses) < 2:
        failures.append("timing layer collapsed: all test cities have same status")

    if failures:
        raise SystemExit("Timing layer check failed:\n- " + "\n- ".join(failures))
    print("Timing layer check ok")


if __name__ == "__main__":
    main()
