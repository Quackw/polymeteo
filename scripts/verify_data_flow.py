#!/usr/bin/env python3
"""Validate live Weather Underground current-observation flow for active ICAOs."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import polymeteo_unified as pm  # noqa: E402


def _fmt_temp(value) -> str:
    try:
        return f"{float(value):.1f}C"
    except Exception:
        return "n/a"


def verify(icaos: list[str], delay_sec: float = 0.5) -> int:
    ok = []
    failed = []
    for icao in icaos:
        try:
            obs = pm.fetch_wu_current(icao)
        except Exception as exc:
            obs = None
            print(f"{icao}: FAIL exception={exc}", flush=True)
        if obs and obs.get("temp") is not None:
            ok.append(icao)
            print(
                f"{icao}: OK temp={_fmt_temp(obs.get('temp'))} "
                f"source={obs.get('source')} mode={obs.get('api_mode')} "
                f"time_utc={obs.get('time_utc') or obs.get('obs_time_utc') or 'n/a'}",
                flush=True,
            )
        else:
            failed.append(icao)
            print(f"{icao}: FAIL no live current observation", flush=True)
        if delay_sec > 0:
            time.sleep(delay_sec)

    total = len(icaos)
    print("", flush=True)
    print(f"WU DATA FLOW: {len(ok)}/{total} feeds successfully retrieved", flush=True)
    if failed:
        print("FAILED:", ", ".join(failed), flush=True)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify WU current-observation data flow.")
    parser.add_argument("--icao", nargs="*", help="Optional ICAO subset; defaults to Telegram active roster.")
    parser.add_argument("--delay-sec", type=float, default=0.5)
    args = parser.parse_args()
    icaos = [str(code).upper() for code in (args.icao or pm.TELEGRAM_ACTIVE_ICAOS)]
    return verify(icaos, delay_sec=args.delay_sec)


if __name__ == "__main__":
    raise SystemExit(main())
