#!/usr/bin/env python3
from __future__ import annotations

"""Run thin-base history backfill and source probe workflow.

This orchestrates existing evidence-only scripts. It may perform network reads,
but it never changes trading permissions, alert flags, or execution settings.
"""

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
THIN_ICAOS = ["KATL", "KHOU", "KMIA", "KORD", "ZUUU"]
OUTPUT_JSON = ANALYSIS_DIR / "thin_base_history_source_backfill.json"
OUTPUT_MD = ANALYSIS_DIR / "thin_base_history_source_backfill.md"


def run_command(argv: Sequence[str], *, timeout: int = 900) -> dict[str, Any]:
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        completed = subprocess.run(
            list(argv),
            cwd=str(BASE_DIR),
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except Exception as exc:  # pragma: no cover
        return {
            "argv": list(argv),
            "started_at_utc": started,
            "returncode": 999,
            "ok": False,
            "stdout_tail": "",
            "stderr_tail": str(exc)[-2000:],
        }
    return {
        "argv": list(argv),
        "started_at_utc": started,
        "returncode": completed.returncode,
        "ok": completed.returncode == 0,
        "stdout_tail": completed.stdout[-2000:],
        "stderr_tail": completed.stderr[-2000:],
    }


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def date_range_from_market_history() -> tuple[str, str]:
    dates: list[str] = []
    for slug in ("atlanta", "houston", "miami", "chicago", "chengdu"):
        for row in read_csv(ANALYSIS_DIR / f"{slug}_market_history_refresh.csv"):
            value = str(row.get("local_date") or "")
            if value:
                dates.append(value)
    if not dates:
        return "2025-12-01", "2026-05-26"
    return min(dates), "2026-05-26"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_report(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Thin-Base History / Source Backfill",
        "",
        f"- Generated: `{payload['generated_at_utc']}`.",
        f"- Date range: `{payload['date_range']['start']}` to `{payload['date_range']['end']}`.",
        f"- Commands ok/failed: `{payload['summary']['ok']}/{payload['summary']['failed']}`.",
        "- Safety: evidence-only; no live flags changed.",
        "",
        "| Step | Result | Command |",
        "| --- | --- | --- |",
    ]
    for result in payload["commands"]:
        lines.append(
            f"| `{result['step']}` | `{'ok' if result['ok'] else 'failed:' + str(result['returncode'])}` | "
            f"`{' '.join(result['argv'])}` |"
        )
    lines.extend(["", "## Outputs", ""])
    for label, path in payload["outputs"].items():
        lines.append(f"- {label}: `{path}`")
    return "\n".join(lines) + "\n"


def build_outputs(*, start_date: str = "", end_date: str = "2026-05-26", skip_network: bool = False) -> dict[str, Any]:
    inferred_start, inferred_end = date_range_from_market_history()
    start = start_date or inferred_start
    end = end_date or inferred_end
    commands: list[tuple[str, list[str], int]] = []
    if not skip_network:
        commands.extend(
            [
                (
                    "iem_history_backfill",
                    [
                        "python3",
                        "scripts/asian_history_scraper.py",
                        "--targets",
                        ",".join(THIN_ICAOS),
                        "--start-date",
                        start,
                        "--end-date",
                        end,
                        "--delay-sec",
                        "0",
                        "--jitter-sec",
                        "0",
                        "--refresh-current-month",
                    ],
                    1800,
                ),
                (
                    "open_meteo_forecast_backfill",
                    [
                        "python3",
                        "scripts/open_meteo_previous_runs_backfill.py",
                        *[item for icao in THIN_ICAOS for item in ("--station", icao)],
                        "--start-date",
                        start,
                        "--end-date",
                        end,
                        "--sleep-sec",
                        "0",
                        "--timeout-sec",
                        "20",
                        "--max-retries",
                        "3",
                    ],
                    1200,
                ),
                (
                    "wu_web_source_probe",
                    [
                        "python3",
                        "scripts/probe_thin_base_wu_web_settlement.py",
                        "--all-thin-base",
                        "--since-date",
                        start,
                        "--limit",
                        "0",
                        "--timeout-sec",
                        "20",
                    ],
                    1800,
                ),
            ]
        )
    commands.extend(
        [
            (
                "rebuild_thin_base_pack",
                ["python3", "scripts/build_thin_base_onboarding_pack.py", "--all-thin-base"],
                600,
            ),
            (
                "rebuild_red_repair_batch",
                ["python3", "scripts/run_red_city_repair_batch.py", "--no-run"],
                900,
            ),
            (
                "rebuild_city_health",
                ["python3", "scripts/run_city_health_repair_audit.py"],
                900,
            ),
        ]
    )
    results = []
    for step, argv, timeout in commands:
        result = run_command(argv, timeout=timeout)
        result["step"] = step
        results.append(result)
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "date_range": {"start": start, "end": end},
        "summary": {
            "ok": sum(1 for result in results if result["ok"]),
            "failed": sum(1 for result in results if not result["ok"]),
        },
        "commands": results,
        "outputs": {
            "thin_base_pack_summary": str(ANALYSIS_DIR / "thin_base_onboarding_pack_summary.md"),
            "wu_probe_summary": str(ANALYSIS_DIR / "thin_base_wu_web_settlement_probe_summary.csv"),
            "red_repair_batch": str(ANALYSIS_DIR / "red_city_repair_batch.md"),
            "city_health_matrix": str(ANALYSIS_DIR / "city_health_matrix.md"),
        },
    }
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(payload), encoding="utf-8")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run thin-base history/source backfill workflow.")
    parser.add_argument("--start-date", default="")
    parser.add_argument("--end-date", default="2026-05-26")
    parser.add_argument("--skip-network", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = build_outputs(start_date=args.start_date, end_date=args.end_date, skip_network=bool(args.skip_network))
    print(
        "thin_base_history_source_backfill "
        f"ok={payload['summary']['ok']} failed={payload['summary']['failed']} "
        f"report={OUTPUT_MD}"
    )
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
