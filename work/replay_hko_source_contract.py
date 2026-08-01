#!/usr/bin/env python3
"""Replay preserved Hong Kong cases against the HKO-only source contract."""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.hko_source_roles import apply_hko_official_weather  # noqa: E402


DEFAULT_CASES = ROOT / "tests" / "fixtures" / "hko_source_contract_cases.json"


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def replay_case(case: dict[str, Any]) -> dict[str, Any]:
    market_date = str(case["market_date"])
    hko_final = number(case.get("hko_final_daily_max_c"))
    hko_running = number(case.get("hko_running_daily_max_c"))
    selected_max = hko_final if hko_final is not None else hko_running
    expected_bucket = case.get("expected_bucket")
    payload = {
        "station": "HKO",
        "actual_observation_station": "HKO",
        "date": market_date,
        "generated_at_utc": f"{market_date}T09:00:00+00:00",
        "observed_at_utc": f"{market_date}T08:55:00+00:00",
        "age_minutes": 5,
        "hko_current_temp_c": case.get("hko_current_temp_c"),
        "hko_running_daily_max_c": hko_running,
        "hko_final_daily_max_c": hko_final,
        "vhhh_current_temp_c": case.get("vhhh_current_temp_c"),
        "vhhh_running_daily_max_c": case.get("vhhh_running_daily_max_c"),
        "market_bucket": math.floor(selected_max) if selected_max is not None else None,
        "live_source_status": (
            "live_provisional_available" if selected_max is not None else "live_source_missing"
        ),
        "final_source_status": (
            "final_published" if hko_final is not None else "final_not_published"
        ),
        "settlement_source_status": (
            "verified_final"
            if hko_final is not None
            else "verified_live_provisional"
            if selected_max is not None
            else "unavailable"
        ),
        "live_source": "Hong Kong Observatory Regional Weather",
        "settlement_source": "Hong Kong Observatory Daily Extract / Absolute Daily Max",
        "final_published": hko_final is not None,
        "aviation_context": {
            "station": "VHHH",
            "role": "nearby_aviation_reference",
            "temp_c": case.get("vhhh_current_temp_c"),
            "running_daily_max_c": case.get("vhhh_running_daily_max_c"),
            "decision_influence": False,
        },
    }
    base = {
        "source": "AviationWX",
        "current_temp_c": case.get("vhhh_current_temp_c"),
        "observed_max_c": case.get("vhhh_running_daily_max_c"),
        "day_state": "PEAK_LOCKED",
        "temperature_phase": "past_peak",
        "fresh": True,
    }
    facts = apply_hko_official_weather(
        base,
        station="HKO",
        market_date=market_date,
        official_payload=payload,
        reference_utc=f"{market_date}T09:00:00+00:00",
    )
    selected_bucket = (
        math.floor(float(facts["observed_max_c"]))
        if facts.get("observed_max_c") is not None
        else None
    )
    checks = {
        "bucket_matches_hko": selected_bucket == expected_bucket,
        "settlement_station_is_hko": facts.get("settlement_station") == "HKO",
        "physical_pass_station_is_hko": facts.get("physical_pass_station") == "HKO",
        "vhhh_is_context_only": (
            facts.get("aviation_context_station") == "VHHH"
            and facts.get("aviation_context", {}).get("decision_influence") is False
        ),
        "vhhh_phase_removed": facts.get("temperature_phase") is None,
        "floor_rule": facts.get("bucket_rule") == "one_decimal_floor",
    }
    return {
        "case_id": case["case_id"],
        "market_date": market_date,
        "expected_status": case["expected_status"],
        "hko_selected_max_c": facts.get("observed_max_c"),
        "vhhh_running_daily_max_c": case.get("vhhh_running_daily_max_c"),
        "market_visible_bucket": case.get("market_visible_bucket"),
        "expected_bucket": expected_bucket,
        "selected_bucket": selected_bucket,
        "source_status": facts.get("hko_official_status"),
        "evidence": case.get("evidence"),
        "checks": checks,
        "passed": all(checks.values()),
    }


def replay(cases: list[dict[str, Any]]) -> dict[str, Any]:
    rows = [replay_case(case) for case in cases]
    return {
        "schema_version": "hko_source_contract_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "summary": {
            "cases": len(rows),
            "passed": sum(bool(row["passed"]) for row in rows),
            "failed": sum(not bool(row["passed"]) for row in rows),
            "official_final_cases": sum(
                row["expected_status"] == "official_final" for row in rows
            ),
            "pending_official_cases": sum(
                row["expected_status"] == "await_official_source" for row in rows
            ),
        },
        "rows": rows,
        "safety": {
            "paper_only": True,
            "live_enabled": False,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_changed": False,
        },
    }


def render_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# Hong Kong / HKO source-contract replay",
        "",
        f"Cases: `{summary['cases']}`; passed: `{summary['passed']}`; failed: `{summary['failed']}`.",
        "",
        "| Date | HKO max | VHHH max | Expected | Selected | Status | Result |",
        "|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload["rows"]:
        lines.append(
            "| {date} | {hko} | {vhhh} | {expected} | {selected} | `{status}` | {result} |".format(
                date=row["market_date"],
                hko="—" if row["hko_selected_max_c"] is None else row["hko_selected_max_c"],
                vhhh="—" if row["vhhh_running_daily_max_c"] is None else row["vhhh_running_daily_max_c"],
                expected="pending" if row["expected_bucket"] is None else row["expected_bucket"],
                selected="none" if row["selected_bucket"] is None else row["selected_bucket"],
                status=row["expected_status"],
                result="PASS" if row["passed"] else "FAIL",
            )
        )
    lines.extend([
        "",
        "July 31 remains a preserved pending case: the visible market winner is not substituted for missing HKO official truth, and VHHH is not used as a fallback.",
        "",
        "Safety: paper-only replay; live, Telegram, risk and orders unchanged.",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--json-output", type=Path)
    parser.add_argument("--md-output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    payload = replay(cases)
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if args.md_output:
        args.md_output.parent.mkdir(parents=True, exist_ok=True)
        args.md_output.write_text(render_markdown(payload), encoding="utf-8")
    if not args.json_output and not args.md_output:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
