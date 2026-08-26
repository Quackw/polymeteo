#!/usr/bin/env python3
"""Run the Polymeteo 2.0 Strategy/Risk shadow pipeline.

This orchestrator keeps the nightly Strategy/Risk layer reproducible: it
refreshes Herbie trust inputs, NO/avoid candidate history, closeout, replay,
radar, and the morning report in one conservative pass. It is shadow-only and
does not place orders or alter live BUY/WAIT/NO strength.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_risk_nightly_run.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_risk_nightly_run.md"


Runner = Callable[[], Mapping[str, Any]]


@dataclass(frozen=True)
class Step:
    name: str
    runner: Runner


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def compact_summary(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, Mapping):
        return {"return_type": type(payload).__name__}
    summary = payload.get("summary")
    if isinstance(summary, Mapping):
        return dict(summary)
    keys = [
        "status",
        "rows",
        "weight_rows",
        "json_path",
        "md_path",
        "report",
        "generated_at_utc",
    ]
    return {key: payload.get(key) for key in keys if key in payload}


def run_steps(
    steps: Sequence[Step],
    *,
    continue_on_error: bool = True,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for index, step in enumerate(steps, start=1):
        started = time.perf_counter()
        try:
            payload = step.runner()
        except Exception as exc:  # pragma: no cover - exercised by smoke tests.
            duration = round(time.perf_counter() - started, 3)
            rows.append(
                {
                    "index": index,
                    "step": step.name,
                    "status": "error",
                    "duration_s": duration,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                    "traceback_tail": traceback.format_exc().splitlines()[-8:],
                }
            )
            if not continue_on_error:
                break
            continue
        duration = round(time.perf_counter() - started, 3)
        rows.append(
            {
                "index": index,
                "step": step.name,
                "status": "ok",
                "duration_s": duration,
                "summary": compact_summary(payload),
            }
        )
    return rows


def default_steps() -> List[Step]:
    from scripts.live_trade_autopsy import run_live_trade_autopsy
    from scripts.polymarket_account_position_importer import run_import as run_account_position_import
    from scripts.polymarket_position_signal_join import run_position_signal_join
    from scripts.polymeteo_2_0_anti_bad_yes_performance import run_anti_bad_yes_performance
    from scripts.polymeteo_2_0_bma_lite_weights import run_bma_lite_weights
    from scripts.polymeteo_2_0_city_trust_radar import run_city_trust_radar
    from scripts.polymeteo_2_0_herbie_bias_correction import run_bias_correction
    from scripts.polymeteo_2_0_herbie_bias_matrix import run_herbie_bias_matrix
    from scripts.polymeteo_2_0_herbie_model_compare import run_model_compare
    from scripts.polymeteo_2_0_herbie_risk_filter import run_herbie_risk_filter
    from scripts.polymeteo_2_0_herbie_t_window_scoreboard import DEFAULT_JSON_PATH as T_WINDOW_JSON
    from scripts.polymeteo_2_0_herbie_t_window_scoreboard import run_t_window_scoreboard
    from scripts.polymeteo_2_0_herbie_trust_table import run_trust_table
    from scripts.polymeteo_2_0_daily_shortlist import run_daily_shortlist
    from scripts.polymeteo_2_0_micro_live_replay import run_micro_live_replay
    from scripts.polymeteo_2_0_morning_strategy_risk_report import run_morning_strategy_risk_report
    from scripts.polymeteo_2_0_historical_no_avoid_miner import run_historical_no_avoid_miner
    from scripts.polymeteo_2_0_historical_no_avoid_validation import run_historical_no_avoid_validation
    from scripts.polymeteo_2_0_no_avoid_candidate_history import run_candidate_history
    from scripts.polymeteo_2_0_no_avoid_closeout import run_no_avoid_closeout
    from scripts.polymeteo_2_0_no_avoid_regime_repetition import run_no_avoid_regime_repetition
    from scripts.polymeteo_2_0_no_avoid_replay import run_no_avoid_replay
    from scripts.polymeteo_2_0_no_case_studies import run_no_case_studies
    from scripts.polymeteo_2_0_no_strategy_replay import run_no_strategy_replay
    from scripts.polymeteo_2_0_strategy_branch_report import run_strategy_branch_report
    from scripts.polymeteo_2_0_strategy_scoreboard import run_strategy_scoreboard
    from scripts.polymeteo_2_0_strategy_risk_consistency import run_strategy_risk_consistency
    from scripts.polymeteo_2_0_today_desk_replay import run_today_desk_replay
    from scripts.polymeteo_2_0_today_strategy_desk import run_today_strategy_desk
    from scripts.polymeteo_2_0_weatherbot_integration import run_weatherbot_integration
    from scripts.polymeteo_2_0_weatherbot_integration_closeout import run_weatherbot_integration_closeout
    from trading.project_auto_trading_bot import run_auto_trading_bot
    from trading.project_polymarket_live_executor import run_live_readiness_report

    return [
        Step("herbie_t_window_scoreboard", run_t_window_scoreboard),
        Step("herbie_bias_matrix", run_herbie_bias_matrix),
        Step("herbie_bias_correction", lambda: run_bias_correction(t_window_json=T_WINDOW_JSON)),
        Step("herbie_trust_table", lambda: run_trust_table(t_window_json=T_WINDOW_JSON)),
        Step("bma_lite_weights", run_bma_lite_weights),
        Step("herbie_model_compare", run_model_compare),
        Step("strategy_branch_report", run_strategy_branch_report),
        Step("herbie_risk_filter", run_herbie_risk_filter),
        Step("weatherbot_integration", run_weatherbot_integration),
        Step("weatherbot_integration_closeout", run_weatherbot_integration_closeout),
        Step("no_avoid_candidate_history", run_candidate_history),
        Step("no_avoid_closeout", run_no_avoid_closeout),
        Step("no_avoid_replay", run_no_avoid_replay),
        Step("no_strategy_replay", run_no_strategy_replay),
        Step("strategy_scoreboard", run_strategy_scoreboard),
        Step("no_avoid_regime_repetition", run_no_avoid_regime_repetition),
        Step("historical_no_avoid_miner", run_historical_no_avoid_miner),
        Step("historical_no_avoid_validation", run_historical_no_avoid_validation),
        Step("anti_bad_yes_performance", run_anti_bad_yes_performance),
        Step("strategy_risk_consistency", run_strategy_risk_consistency),
        Step("no_case_studies", run_no_case_studies),
        Step("city_trust_radar", run_city_trust_radar),
        Step("today_strategy_desk", run_today_strategy_desk),
        Step("daily_shortlist", run_daily_shortlist),
        Step("live_readiness", run_live_readiness_report),
        Step("auto_trading_bot", run_auto_trading_bot),
        Step("today_desk_replay", run_today_desk_replay),
        Step("micro_live_replay", run_micro_live_replay),
        Step("polymarket_account_position_import", run_account_position_import),
        Step("live_trade_autopsy", run_live_trade_autopsy),
        Step("position_signal_join", run_position_signal_join),
        Step("morning_strategy_risk_report", run_morning_strategy_risk_report),
    ]


def summarize_run(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    ok = [row for row in rows if row.get("status") == "ok"]
    errors = [row for row in rows if row.get("status") != "ok"]
    return {
        "steps": len(rows),
        "ok": len(ok),
        "errors": len(errors),
        "status": "ok" if not errors else "partial",
        "failed_steps": [row.get("step") for row in errors],
        "duration_s": round(sum(float(row.get("duration_s") or 0.0) for row in rows), 3),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Strategy/Risk Nightly Run",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. No live trading, sizing, or BUY/WAIT/NO strength changes.",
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


def run_strategy_risk_nightly(
    *,
    steps: Optional[Sequence[Step]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    continue_on_error: bool = True,
) -> Dict[str, Any]:
    rows = run_steps(list(steps) if steps is not None else default_steps(), continue_on_error=continue_on_error)
    payload: Dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "summary": summarize_run(rows),
        "steps": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_strategy_risk_nightly()
    summary = payload.get("summary") or {}
    print(
        "strategy_risk_nightly "
        f"status={summary.get('status')} "
        f"ok={summary.get('ok')} "
        f"errors={summary.get('errors')} "
        f"report={OUTPUT_MD}"
    )
    return 0 if summary.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
