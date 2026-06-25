#!/usr/bin/env python3
"""One-shot daytime runner for weather market-inertia read-only boards.

The runner exists to capture the upper-NO market-inertia shape earlier in the
day. It does not schedule itself, does not promote thresholds, and does not
touch live/TG/risk settings.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_market_inertia_blocker_drilldown_board import (  # noqa: E402
    OUTPUT_JSON as DRILLDOWN_JSON,
    run_weather_market_inertia_blocker_drilldown_board,
)
from scripts.weather_market_inertia_candidate_board import (  # noqa: E402
    OUTPUT_JSON as CANDIDATE_JSON,
    run_weather_market_inertia_candidate_board,
)
from scripts.weather_market_inertia_early_capture_gap_board import (  # noqa: E402
    OUTPUT_JSON as GAP_JSON,
    run_weather_market_inertia_early_capture_gap_board,
)
from scripts.weather_market_inertia_early_watch_board import (  # noqa: E402
    OUTPUT_JSON as EARLY_WATCH_JSON,
    run_weather_market_inertia_early_watch_board,
)
from scripts.weather_market_inertia_evening_summary_board import (  # noqa: E402
    OUTPUT_JSON as EVENING_SUMMARY_JSON,
    run_weather_market_inertia_evening_summary_board,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_daytime_runner.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_daytime_runner.md"

BoardRunner = Callable[[], Mapping[str, Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def default_board_runners() -> list[tuple[str, BoardRunner]]:
    return [
        ("candidate", run_weather_market_inertia_candidate_board),
        ("blocker_drilldown", run_weather_market_inertia_blocker_drilldown_board),
        ("early_watch", run_weather_market_inertia_early_watch_board),
        ("early_capture_gap", run_weather_market_inertia_early_capture_gap_board),
        ("evening_summary", run_weather_market_inertia_evening_summary_board),
    ]


def verdict_for(*, early_watch_rows: int, priority_fix: str | None, evening_verdict: str | None) -> tuple[str, str]:
    if early_watch_rows > 0:
        return "early_watch_visible", "fresh early-watch rows exist; keep read-only and track closeout"
    if priority_fix in {"capture_quotes_before_after_fact_move", "run_scan_before_late_hold"}:
        return "needs_earlier_intraday_capture", "run this runner before late/after-fact states dominate"
    if evening_verdict:
        return str(evening_verdict), "use evening summary verdict; no fresh early-watch rows yet"
    return "wait_for_signal", "no market-inertia signal visible in current artifacts"


def build_payload(
    *,
    board_runners: list[tuple[str, BoardRunner]] | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    executed: list[dict[str, Any]] = []
    payloads: dict[str, Mapping[str, Any]] = {}
    for name, runner in board_runners or default_board_runners():
        board_payload = runner()
        payloads[name] = board_payload
        executed.append(
            {
                "name": name,
                "mode": board_payload.get("mode"),
                "read_only": bool(board_payload.get("read_only")),
                "paper_only": bool(board_payload.get("paper_only")),
            }
        )

    candidate = summary(payloads.get("candidate", {}))
    early = summary(payloads.get("early_watch", {}))
    gap = summary(payloads.get("early_capture_gap", {}))
    evening = summary(payloads.get("evening_summary", {}))

    early_watch_rows = int(early.get("watch_rows") or 0)
    priority_fix = str(gap.get("priority_fix") or "")
    verdict, next_action = verdict_for(
        early_watch_rows=early_watch_rows,
        priority_fix=priority_fix,
        evening_verdict=str(evening.get("verdict") or ""),
    )

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_market_inertia_daytime_runner",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "verdict": verdict,
            "next_action": next_action,
            "candidate_rows": candidate.get("rows", 0),
            "blocked_would_win_rows": candidate.get("blocked_would_win_rows", 0),
            "pending_truth_rows": candidate.get("pending_truth_rows", 0),
            "early_watch_rows": early_watch_rows,
            "priority_fix": priority_fix or None,
            "evening_summary_verdict": evening.get("verdict"),
            "boards_executed": [item["name"] for item in executed],
        },
        "boards": executed,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_runner": False,
            "tg_eligible_by_this_runner": False,
            "money_lane_counter_changed": False,
            "scheduling_changed_by_this_runner": False,
        },
        "output_paths": {
            "candidate_json": str(CANDIDATE_JSON),
            "drilldown_json": str(DRILLDOWN_JSON),
            "early_watch_json": str(EARLY_WATCH_JSON),
            "early_capture_gap_json": str(GAP_JSON),
            "evening_summary_json": str(EVENING_SUMMARY_JSON),
            "runner_json": str(OUTPUT_JSON),
            "runner_md": str(OUTPUT_MD),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    return "\n".join(
        [
            "# Weather Market Inertia Daytime Runner",
            "",
            f"Generated: `{payload.get('generated_at_utc')}`",
            "",
            "Mode: **read-only one-shot daytime runner**. No scheduler, no promotion, no Telegram/live eligibility.",
            "",
            f"- Verdict: **{s.get('verdict')}**",
            f"- Next action: **{s.get('next_action')}**",
            f"- Candidate rows: **{s.get('candidate_rows')}**",
            f"- Blocked would-win rows: **{s.get('blocked_would_win_rows')}**",
            f"- Pending truth rows: **{s.get('pending_truth_rows')}**",
            f"- Early watch rows: **{s.get('early_watch_rows')}**",
            f"- Priority fix: **{s.get('priority_fix')}**",
            f"- Boards executed: `{s.get('boards_executed')}`",
            "",
        ]
    )


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run_weather_market_inertia_daytime_runner(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    board_runners: list[tuple[str, BoardRunner]] | None = None,
) -> dict[str, Any]:
    payload = build_payload(board_runners=board_runners)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weather_market_inertia_daytime_runner()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_daytime_runner "
        f"verdict={s.get('verdict')} "
        f"candidates={s.get('candidate_rows')} "
        f"early_watch={s.get('early_watch_rows')} "
        f"priority_fix={s.get('priority_fix')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
