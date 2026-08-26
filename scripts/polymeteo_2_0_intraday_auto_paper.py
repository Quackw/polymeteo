#!/usr/bin/env python3
"""Run the intraday shadow automatic-bot loop for Polymeteo 2.0.

This is the daytime counterpart to the nightly Strategy/Risk run. It refreshes
the current desk, runs the official bot in guarded paper mode, and updates
replay artifacts. It never places real orders and never changes live BUY/WAIT/NO.
"""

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

from project_paths import BASE_DIR, log_file  # noqa: E402
from scripts.polymeteo_2_0_strategy_risk_nightly import Step, run_steps, summarize_run  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_paper_run.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_intraday_auto_paper_run.md"
LOOP_JSONL = log_file("intraday_auto_paper_loop.jsonl")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def paper_auto_bot_config():
    from trading.project_auto_trading_bot import load_auto_bot_config

    cfg = load_auto_bot_config()
    return replace(
        cfg,
        mode="paper",
        live_trading_enabled=False,
        live_confirm="",
    )


def run_auto_trading_bot_paper() -> Mapping[str, Any]:
    from trading.project_auto_trading_bot import run_auto_trading_bot

    return run_auto_trading_bot(config=paper_auto_bot_config())


def default_steps() -> list[Step]:
    from trading.project_polymarket_live_executor import run_live_readiness_report
    from scripts.live_trade_autopsy import run_live_trade_autopsy
    from scripts.polymarket_account_position_importer import run_import as run_account_position_import
    from scripts.polymarket_position_signal_join import run_position_signal_join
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
    from scripts.decision_coverage_audit import run_decision_coverage_audit
    from scripts.edge_radar_closeout_monitor import run_edge_radar_closeout_monitor
    from scripts.edge_radar_regime_miner import main as run_edge_radar_regime_miner
    from scripts.edge_radar_watchlist_candidates import run_edge_radar_watchlist_candidates
    from scripts.no_candidate_feed_watchdog import run_no_candidate_feed_watchdog
    from scripts.polymarket_weather_topology_watchdog import run_polymarket_weather_topology_watchdog
    from scripts.polymeteo_shadow_learning_firehose import run_shadow_learning_firehose
    from scripts.promotion_matrix_live_gate_audit import run_promotion_matrix_live_gate_audit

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
        Step("edge_radar_regime_miner", run_edge_radar_regime_miner),
        Step("edge_radar_watchlist_candidates", run_edge_radar_watchlist_candidates),
        Step("daily_shortlist", run_daily_shortlist),
        Step("promotion_matrix_live_gate_audit", run_promotion_matrix_live_gate_audit),
        Step("polymarket_weather_topology_watchdog", run_polymarket_weather_topology_watchdog),
        Step("no_candidate_feed_watchdog", run_no_candidate_feed_watchdog),
        Step("live_readiness", run_live_readiness_report),
        Step("micro_live_replay", run_micro_live_replay),
        Step("polymarket_account_position_import", run_account_position_import),
        Step("live_trade_autopsy", run_live_trade_autopsy),
        Step("position_signal_join", run_position_signal_join),
        Step("auto_trading_bot_paper", run_auto_trading_bot_paper),
        Step("shadow_learning_firehose", run_shadow_learning_firehose),
        Step("edge_radar_closeout_monitor", run_edge_radar_closeout_monitor),
        Step("decision_coverage_audit", run_decision_coverage_audit),
        Step("today_desk_replay", run_today_desk_replay),
        Step("morning_strategy_risk_report", run_morning_strategy_risk_report),
    ]


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Intraday Auto-Bot Paper Run",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only auto-bot paper**. No live orders, no sizing, no BUY/WAIT/NO promotion.",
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


def run_intraday_auto_paper(
    *,
    steps: Optional[Sequence[Step]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    loop_jsonl: Path = LOOP_JSONL,
    continue_on_error: bool = True,
) -> Dict[str, Any]:
    started_at = now_utc()
    rows = run_steps(list(steps) if steps is not None else default_steps(), continue_on_error=continue_on_error)
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only_auto_paper_intraday",
        "schema_version": 1,
        "summary": summarize_run(rows),
        "steps": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    summary = payload.get("summary") or {}
    loop_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with loop_jsonl.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "timestamp_utc": payload.get("generated_at_utc"),
                    "started_at_utc": started_at,
                    "finished_at_utc": payload.get("generated_at_utc"),
                    "status": summary.get("status"),
                    "duration_s": summary.get("duration_s"),
                    "summary": summary,
                    "mode": payload.get("mode"),
                    "report": str(output_md),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            + "\n"
        )
    return payload


def main() -> int:
    payload = run_intraday_auto_paper()
    summary = payload.get("summary") or {}
    print(
        "intraday_auto_paper "
        f"status={summary.get('status')} "
        f"ok={summary.get('ok')} "
        f"errors={summary.get('errors')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
