#!/usr/bin/env python3
"""Refresh read-only post_peak_upper_NO strict reports.

This is the branch-local button after new evidence lands. It does not fetch
remote data, does not place orders, and does not change live flags.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.post_peak_upper_no_next_case_check import run_post_peak_upper_no_next_case_check  # noqa: E402
from scripts.post_peak_upper_no_strict_readiness import run_post_peak_upper_no_strict_readiness  # noqa: E402
from scripts.thermal_core_upper_no_micro_live_corridor import run_thermal_core_upper_no_micro_live_corridor  # noqa: E402
from scripts.thermal_core_upper_no_micro_live_review_package import (  # noqa: E402
    run_thermal_core_upper_no_micro_live_review_package,
)
from scripts.thermal_core_upper_no_shadow_integrity_audit import run_thermal_core_upper_no_shadow_integrity_audit  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "post_peak_upper_NO_readiness_refresh.json"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_refresh() -> Dict[str, Any]:
    integrity = run_thermal_core_upper_no_shadow_integrity_audit()
    package = run_thermal_core_upper_no_micro_live_review_package()
    corridor = run_thermal_core_upper_no_micro_live_corridor()
    readiness = run_post_peak_upper_no_strict_readiness()
    next_case = run_post_peak_upper_no_next_case_check()
    cap = readiness["summary"]["cap_0_08_strict_fresh_post_peak"]
    payload = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "post_peak_upper_NO_readiness_refresh",
        "read_only": True,
        "real_money_enabled": False,
        "micro_live_enabled": False,
        "steps": {
            "shadow_integrity": integrity.get("mode"),
            "review_package": package.get("mode"),
            "micro_live_corridor": corridor.get("mode"),
            "strict_readiness": readiness.get("mode"),
            "next_case_check": next_case.get("mode"),
        },
        "summary": {
            "readiness_verdict": readiness.get("readiness_verdict"),
            "current_signal_status": readiness.get("current_signal_status"),
            "corridor_status": corridor.get("status"),
            "cap0.08_strict_fresh_wins": cap.get("wins"),
            "cap0.08_strict_fresh_losses_or_flat": cap.get("losses_or_flat"),
            "cap0.08_strict_fresh_closed": cap.get("closed"),
            "remaining_clean_closed_cases": next_case.get("remaining_clean_closed_cases"),
            "next_action": next_case.get("next_action"),
            "allowed_rows": readiness["summary"].get("allowed_rows"),
            "hard_blockers": readiness.get("hard_blockers"),
        },
    }
    write_json(OUTPUT_JSON, payload)
    return payload


def main() -> int:
    payload = run_refresh()
    summary = payload["summary"]
    print(
        "post_peak_upper_NO_readiness_refresh "
        f"verdict={summary['readiness_verdict']} "
        f"cap0.08_strict_fresh={summary['cap0.08_strict_fresh_wins']}/"
        f"{summary['cap0.08_strict_fresh_losses_or_flat']} "
        f"remaining={summary['remaining_clean_closed_cases']} "
        f"next_action={summary['next_action']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
