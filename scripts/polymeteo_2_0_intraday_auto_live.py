#!/usr/bin/env python3
"""Run the explicit intraday live automatic-bot loop for Polymeteo 2.0."""

from __future__ import annotations

from dataclasses import replace
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_strategy_risk_nightly import Step, run_steps, summarize_run  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_live_run.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_live_run.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def live_auto_bot_config():
    from project_auto_trading_bot import load_auto_bot_config

    cfg = load_auto_bot_config()
    return replace(cfg, mode="live")


def run_auto_trading_bot_live() -> Mapping[str, Any]:
    from project_auto_trading_bot import run_auto_trading_bot

    return run_auto_trading_bot(config=live_auto_bot_config())


def default_steps() -> list[Step]:
    from project_polymarket_live_executor import run_live_readiness_report
    from scripts.polymeteo_2_0_city_trust_radar import run_city_trust_radar
    from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
    from scripts.polymeteo_2_0_herbie_risk_filter import run_herbie_risk_filter
    from scripts.polymeteo_2_0_micro_live_replay import run_micro_live_replay
    from scripts.polymeteo_2_0_morning_strategy_risk_report import run_morning_strategy_risk_report
    from scripts.polymeteo_2_0_no_avoid_closeout import run_no_avoid_closeout
    from scripts.polymeteo_2_0_no_strategy_replay import run_no_strategy_replay
    from scripts.polymeteo_2_0_strategy_scoreboard import run_strategy_scoreboard
    from scripts.polymeteo_2_0_today_desk_replay import run_today_desk_replay
    from scripts.polymeteo_2_0_today_strategy_desk import run_today_strategy_desk
    from scripts.polymeteo_2_0_weatherbot_integration import run_weatherbot_integration
    from scripts.polymeteo_2_0_weatherbot_integration_closeout import run_weatherbot_integration_closeout
    from scripts.polymeteo_2_0_yes_ladder_candidates import run_yes_ladder_candidates
    from scripts.polymeteo_2_0_yes_lr_replay import run_yes_lr_replay

    return [
        Step("herbie_risk_filter", run_herbie_risk_filter),
        Step("weatherbot_integration", run_weatherbot_integration),
        Step("yes_ladder_candidates", run_yes_ladder_candidates),
        Step("yes_lr_replay", run_yes_lr_replay),
        Step("weatherbot_integration_closeout", run_weatherbot_integration_closeout),
        Step("no_avoid_closeout", run_no_avoid_closeout),
        Step("no_strategy_replay", run_no_strategy_replay),
        Step("strategy_scoreboard", run_strategy_scoreboard),
        Step("city_trust_radar", run_city_trust_radar),
        Step("today_strategy_desk", run_today_strategy_desk),
        Step("daily_shortlist", run_daily_shortlist),
        Step("live_readiness", run_live_readiness_report),
        Step("micro_live_replay", run_micro_live_replay),
        Step("auto_trading_bot_live", run_auto_trading_bot_live),
        Step("today_desk_replay", run_today_desk_replay),
        Step("morning_strategy_risk_report", run_morning_strategy_risk_report),
    ]


def live_loop_steps() -> list[Step]:
    """Recurring live loop steps for the small Amsterdam executor.

    The full intraday report is intentionally heavier and remains available for
    manual runs. The systemd autobot loop keeps only the current signal sources
    needed for live selection: refresh city trust/risk context, rebuild today's
    strategy desk, refresh the shortlist, verify live readiness, then let the
    guarded executor decide.
    """
    from project_polymarket_live_executor import run_live_readiness_report
    from scripts.polymeteo_2_0_city_trust_radar import run_city_trust_radar
    from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
    from scripts.polymeteo_2_0_micro_live_replay import run_micro_live_replay
    from scripts.polymeteo_2_0_today_strategy_desk import run_today_strategy_desk

    return [
        Step("city_trust_radar", run_city_trust_radar),
        Step("today_strategy_desk", run_today_strategy_desk),
        Step("daily_shortlist", run_daily_shortlist),
        Step("live_readiness", run_live_readiness_report),
        Step("auto_trading_bot_live", run_auto_trading_bot_live),
        Step("micro_live_replay", run_micro_live_replay),
    ]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Intraday Auto-Bot Live Run",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **explicit live auto-bot**. Real orders remain guarded by live flags, readiness, budgets, and runtime health.",
        "",
        "## Summary",
        "",
        f"- Status: **{summary.get('status')}**",
        f"- Steps: **{summary.get('ok')} ok / {summary.get('errors')} errors / {summary.get('steps')} total**",
        f"- Duration: **{summary.get('duration_s')}s**",
        f"- Failed steps: `{summary.get('failed_steps')}`",
        "",
        "## Steps",
        "",
        "| # | Step | Status | Duration | Key summary |",
        "|---:|---|---|---:|---|",
    ]
    for row in payload.get("steps") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("status") == "ok":
            summary_text = json.dumps(row.get("summary") or {}, ensure_ascii=False, sort_keys=True)
        else:
            summary_text = f"{row.get('error_type')}: {row.get('error')}"
        if len(summary_text) > 220:
            summary_text = summary_text[:217] + "..."
        lines.append(
            f"| {row.get('index')} | {row.get('step')} | {row.get('status')} | "
            f"{row.get('duration_s')}s | `{summary_text}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_intraday_auto_live(
    *,
    steps: Optional[Sequence[Step]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    continue_on_error: bool = True,
) -> Dict[str, Any]:
    rows = run_steps(list(steps) if steps is not None else default_steps(), continue_on_error=continue_on_error)
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "explicit_auto_live_intraday",
        "schema_version": 1,
        "summary": summarize_run(rows),
        "steps": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_intraday_auto_live()
    summary = payload.get("summary") or {}
    print(
        "intraday_auto_live "
        f"status={summary.get('status')} "
        f"ok={summary.get('ok')} "
        f"errors={summary.get('errors')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
