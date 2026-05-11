#!/usr/bin/env python3
"""Check consistency across Polymeteo 2.0 Strategy/Risk artifacts.

The Strategy/Risk layer has several derived reports. This guard makes sure the
same closed NO/avoid facts are counted consistently in closeout, replay, and
anti-bad-YES performance reports.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_replay.json"
ANTI_BAD_YES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.json"
NO_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_risk_consistency.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_risk_consistency.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def nested(payload: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = payload
    for key in keys:
        if not isinstance(current, Mapping):
            return default
        current = current.get(key)
    return default if current is None else current


def check_equal(name: str, left: Any, right: Any) -> Dict[str, Any]:
    return {
        "check": name,
        "left": left,
        "right": right,
        "ok": left == right,
    }


def build_checks(
    *,
    closeout: Mapping[str, Any],
    replay: Mapping[str, Any],
    anti_bad_yes: Mapping[str, Any],
    no_replay: Mapping[str, Any],
) -> Dict[str, Any]:
    closeout_avoid = nested(closeout, "summary", "by_avoid_effect", default={}) or {}
    anti_summary = nested(anti_bad_yes, "summary", default={}) or {}
    replay_avoid = nested(replay, "summary", "avoid_branch", default={}) or {}
    closeout_no = nested(closeout, "summary", "by_no_outcome", default={}) or {}
    no_summary = nested(no_replay, "summary", default={}) or {}
    no_outcomes = nested(no_summary, "by_outcome", default={}) or {}

    checks = [
        check_equal("avoid_saved_closeout_vs_anti_bad_yes", closeout_avoid.get("saved", 0), anti_summary.get("saved", 0)),
        check_equal("avoid_wrong_closeout_vs_anti_bad_yes", closeout_avoid.get("wrong", 0), anti_summary.get("wrong", 0)),
        check_equal("avoid_neutral_closeout_vs_anti_bad_yes", closeout_avoid.get("neutral", 0), anti_summary.get("neutral", 0)),
        check_equal(
            "avoid_saved_anti_bad_yes_vs_replay",
            anti_summary.get("saved", 0),
            replay_avoid.get("saved_yes_losses", 0),
        ),
        check_equal(
            "avoid_wrong_anti_bad_yes_vs_replay",
            anti_summary.get("wrong", 0),
            replay_avoid.get("missed_yes_winners", 0),
        ),
        check_equal("avoid_neutral_anti_bad_yes_vs_replay", anti_summary.get("neutral", 0), replay_avoid.get("neutral", 0)),
        check_equal("no_win_closeout_vs_no_replay", closeout_no.get("NO_win_real", 0), no_outcomes.get("NO_win_real", 0)),
        check_equal("no_lose_closeout_vs_no_replay", closeout_no.get("NO_lose", 0), no_outcomes.get("NO_lose", 0)),
    ]
    failed = [row for row in checks if not row["ok"]]
    return {
        "status": "ok" if not failed else "mismatch",
        "checks": checks,
        "failed_checks": failed,
        "failed_count": len(failed),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Strategy/Risk Consistency",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This is a reporting guard, not a trading component.",
        "",
        "## Summary",
        "",
        f"- Status: **{summary.get('status')}**",
        f"- Failed checks: **{summary.get('failed_count')}**",
        "",
        "## Checks",
        "",
        "| Check | OK | Left | Right |",
        "|---|---|---:|---:|",
    ]
    for row in summary.get("checks") or []:
        lines.append(f"| {row.get('check')} | {row.get('ok')} | {row.get('left')} | {row.get('right')} |")
    return "\n".join(lines).rstrip() + "\n"


def run_strategy_risk_consistency(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    replay_json: Path = REPLAY_JSON,
    anti_bad_yes_json: Path = ANTI_BAD_YES_JSON,
    no_replay_json: Path = NO_REPLAY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "closeout": str(closeout_json),
            "no_avoid_replay": str(replay_json),
            "anti_bad_yes": str(anti_bad_yes_json),
            "no_strategy_replay": str(no_replay_json),
        },
        "summary": build_checks(
            closeout=read_json(closeout_json),
            replay=read_json(replay_json),
            anti_bad_yes=read_json(anti_bad_yes_json),
            no_replay=read_json(no_replay_json),
        ),
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_strategy_risk_consistency()
    summary = payload.get("summary") or {}
    print(
        "strategy_risk_consistency "
        f"status={summary.get('status')} "
        f"failed={summary.get('failed_count')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
