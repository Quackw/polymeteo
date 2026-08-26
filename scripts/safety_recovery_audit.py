#!/usr/bin/env python3
"""Read-only recovery audit for Polymeteo live safety gates.

This report explains why live trading is blocked, what would be eligible if
global safety gates were open, and which recovery conditions must be satisfied
before an operator should remove a kill switch or start a new micro campaign.
It never edits live flags, budgets, ledgers, or the kill switch.
"""

from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional


BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from trading.project_auto_trading_bot import (  # noqa: E402
    AUTO_BOT_LEDGER_JSONL,
    AutoBotConfig,
    consecutive_real_loss_streak,
    consecutive_real_loss_streak_from_report,
    live_budget_usage,
    load_auto_bot_config,
    read_jsonl_rows,
)
from project_paths import BASE_DIR as PROJECT_BASE_DIR  # noqa: E402
from scripts.live_corridor_audit import OUTPUT_JSON as LIVE_CORRIDOR_JSON  # noqa: E402
from scripts.live_corridor_audit import run_live_corridor_audit  # noqa: E402


ANALYSIS_DIR = PROJECT_BASE_DIR / "reports" / "analysis"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
LIVE_TRADE_AUTOPSY_JSON = ANALYSIS_DIR / "live_trade_autopsy.json"
AUTO_BOT_JSON = ANALYSIS_DIR / "polymeteo_2_0_auto_bot.json"
AUTONOMOUS_STATUS_JSON = ANALYSIS_DIR / "polymeteo_autonomous_status.json"
OUTPUT_JSON = ANALYSIS_DIR / "safety_recovery_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "safety_recovery_audit.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def load_runtime_env() -> Mapping[str, str]:
    try:
        from scripts.polymeteo_autonomous_status import DEFAULT_ENV_FILE, parse_env_file
    except Exception:
        return dict(os.environ)
    env = dict(parse_env_file(DEFAULT_ENV_FILE))
    env.update(os.environ)
    return env


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def replay_summary(payload: Mapping[str, Any]) -> Dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    real_live = summary.get("real_live") if isinstance(summary.get("real_live"), Mapping) else {}
    open_entries = real_live.get("open_entries") if isinstance(real_live.get("open_entries"), list) else []
    by_outcome = real_live.get("by_outcome") if isinstance(real_live.get("by_outcome"), Mapping) else {}
    return {
        "entries": real_live.get("entries", summary.get("entries", 0)),
        "closed": real_live.get("closed", summary.get("closed", 0)),
        "open": real_live.get("open", summary.get("pending", 0)),
        "filled": real_live.get("filled"),
        "by_outcome": dict(by_outcome),
        "open_entries": open_entries,
        "closed_stake_usd": real_live.get("closed_stake_usd"),
        "open_stake_usd": real_live.get("open_stake_usd"),
    }


def robust_loss_streak_from_replay(path: Path) -> Dict[str, Any]:
    payload = read_json(path, {})
    rows: Any = payload.get("rows") if isinstance(payload, Mapping) else []
    if not isinstance(rows, list):
        rows = []
    summary = payload.get("summary") if isinstance(payload, Mapping) and isinstance(payload.get("summary"), Mapping) else {}
    if not rows:
        recent = summary.get("recent_closed_entries")
        if isinstance(recent, list):
            rows = recent
    if not rows:
        real_live = summary.get("real_live") if isinstance(summary.get("real_live"), Mapping) else {}
        recent = real_live.get("recent_closed_entries")
        if isinstance(recent, list):
            rows = recent
    if rows:
        info = consecutive_real_loss_streak([row for row in rows if isinstance(row, Mapping)])
        info["source"] = str(path)
        return info
    return consecutive_real_loss_streak_from_report(path)


def budget_summary(config: AutoBotConfig, ledger_rows: list[Mapping[str, Any]]) -> Dict[str, Any]:
    usage = live_budget_usage(ledger_rows)
    base_stake = float(config.live_base_stake_usd or config.max_stake_usd or 0.0)
    return {
        **usage,
        "live_daily_budget_usd": config.live_daily_budget_usd,
        "live_total_budget_usd": config.live_total_budget_usd,
        "base_stake_usd": base_stake,
        "daily_remaining_usd": round(float(config.live_daily_budget_usd) - float(usage.get("live_stake_today_usd") or 0.0), 6),
        "total_remaining_usd": round(float(config.live_total_budget_usd) - float(usage.get("live_stake_total_usd") or 0.0), 6),
        "next_base_order_fits_daily": float(usage.get("live_stake_today_usd") or 0.0) + base_stake <= config.live_daily_budget_usd,
        "next_base_order_fits_total": float(usage.get("live_stake_total_usd") or 0.0) + base_stake <= config.live_total_budget_usd,
    }


def recovery_requirements(
    *,
    config: AutoBotConfig,
    loss_streak: Mapping[str, Any],
    replay: Mapping[str, Any],
    budget: Mapping[str, Any],
    corridor: Mapping[str, Any],
) -> tuple[str, list[str], list[str]]:
    blockers: list[str] = []
    next_actions: list[str] = []

    kill_switch_active = config.live_kill_switch_path.exists()
    loss_count = int(loss_streak.get("count") or 0)
    loss_limit = int(loss_streak.get("limit") or config.live_max_consecutive_real_losses or 0)
    open_count = int(replay.get("open") or 0)
    strict_pass = int((corridor.get("summary") or {}).get("strict_pass_budget_free") or 0)

    if kill_switch_active:
        blockers.append(f"kill_switch_active:{config.live_kill_switch_path}")
        next_actions.append("Do not remove the kill switch until loss-streak recovery and budget recovery are both true.")
    if loss_count >= loss_limit > 0:
        blockers.append(f"loss_streak_tripped:{loss_count}>={loss_limit}")
        if open_count:
            next_actions.append("Wait for open live positions to settle; a real win/neutral closeout can reset the trailing loss streak.")
        else:
            next_actions.append("No open position can naturally reset the streak; require explicit operator campaign reset before live resumes.")
    if open_count:
        blockers.append(f"open_live_positions_pending:{open_count}")
        next_actions.append("Closeout pending live positions before widening any live corridor.")
    if not budget.get("next_base_order_fits_daily"):
        blockers.append(
            "daily_budget_exhausted:"
            f"{budget.get('live_stake_today_usd')}+{budget.get('base_stake_usd')}>{budget.get('live_daily_budget_usd')}"
        )
        next_actions.append("Wait for the next trading day or explicitly start a new daily budget.")
    if not budget.get("next_base_order_fits_total"):
        blockers.append(
            "total_budget_exhausted:"
            f"{budget.get('live_stake_total_usd')}+{budget.get('base_stake_usd')}>{budget.get('live_total_budget_usd')}"
        )
        next_actions.append("Explicitly define a new campaign total budget before allowing more live orders.")
    if strict_pass <= 0:
        blockers.append("no_strict_corridor_candidate")
        next_actions.append("Keep collecting shadow rows until a strict corridor candidate appears.")

    if blockers:
        return "hold_live_blocked", blockers, list(dict.fromkeys(next_actions))
    return (
        "eligible_for_manual_recovery",
        [],
        [
            "Operator may remove kill switch only if they accept a new tiny live campaign.",
            "Resume with strict corridor only: NO, edge >= 70pp, price <= 0.05, trust/confidence medium-high.",
        ],
    )


def build_payload(
    *,
    config: Optional[AutoBotConfig] = None,
    generated_at_utc: Optional[str] = None,
    refresh_corridor: bool = True,
) -> Dict[str, Any]:
    cfg = config or load_auto_bot_config(load_runtime_env())
    ledger_rows = read_jsonl_rows(AUTO_BOT_LEDGER_JSONL)
    micro_replay_payload = read_json(MICRO_LIVE_REPLAY_JSON, {})
    autopsy_payload = read_json(LIVE_TRADE_AUTOPSY_JSON, {})
    auto_bot_payload = read_json(AUTO_BOT_JSON, {})
    autonomous_payload = read_json(AUTONOMOUS_STATUS_JSON, {})
    corridor_payload = run_live_corridor_audit() if refresh_corridor else read_json(LIVE_CORRIDOR_JSON, {})

    loss_streak = robust_loss_streak_from_replay(cfg.live_loss_streak_report_path)
    loss_streak["enabled"] = cfg.live_loss_streak_stop_enabled
    loss_streak["limit"] = cfg.live_max_consecutive_real_losses
    loss_streak["tripped"] = bool(
        cfg.live_loss_streak_stop_enabled
        and cfg.live_max_consecutive_real_losses > 0
        and int(loss_streak.get("count") or 0) >= cfg.live_max_consecutive_real_losses
    )
    replay = replay_summary(micro_replay_payload if isinstance(micro_replay_payload, Mapping) else {})
    budget = budget_summary(cfg, ledger_rows)
    verdict, blockers, next_actions = recovery_requirements(
        config=cfg,
        loss_streak=loss_streak,
        replay=replay,
        budget=budget,
        corridor=corridor_payload if isinstance(corridor_payload, Mapping) else {},
    )

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "analysis_only_no_orders_no_flag_changes",
        "source_paths": {
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
            "live_trade_autopsy": str(LIVE_TRADE_AUTOPSY_JSON),
            "auto_bot": str(AUTO_BOT_JSON),
            "autonomous_status": str(AUTONOMOUS_STATUS_JSON),
            "live_corridor_audit": str(LIVE_CORRIDOR_JSON),
            "auto_bot_ledger": str(AUTO_BOT_LEDGER_JSONL),
            "kill_switch": str(cfg.live_kill_switch_path),
        },
        "summary": {
            "verdict": verdict,
            "blockers": blockers,
            "next_actions": next_actions,
            "kill_switch_active": cfg.live_kill_switch_path.exists(),
            "loss_streak_count": loss_streak.get("count"),
            "loss_streak_limit": loss_streak.get("limit"),
            "open_live_positions": replay.get("open"),
            "strict_corridor_pass_budget_free": (corridor_payload.get("summary") or {}).get("strict_pass_budget_free")
            if isinstance(corridor_payload, Mapping)
            else 0,
            "near_miss": (corridor_payload.get("summary") or {}).get("near_miss")
            if isinstance(corridor_payload, Mapping)
            else 0,
        },
        "config_snapshot": {
            "live_trading_enabled": cfg.live_trading_enabled,
            "live_confirm_ok": cfg.live_confirm == "I_ACCEPT_REAL_MONEY_RISK",
            "live_loss_streak_stop_enabled": cfg.live_loss_streak_stop_enabled,
            "live_max_consecutive_real_losses": cfg.live_max_consecutive_real_losses,
            "live_daily_budget_usd": cfg.live_daily_budget_usd,
            "live_total_budget_usd": cfg.live_total_budget_usd,
            "live_base_stake_usd": cfg.live_base_stake_usd,
            "live_max_stake_usd": cfg.live_max_stake_usd,
        },
        "loss_streak": loss_streak,
        "budget": budget,
        "micro_live_replay": replay,
        "autopsy_summary": autopsy_payload.get("summary") if isinstance(autopsy_payload.get("summary"), Mapping) else {},
        "auto_bot_summary": auto_bot_payload.get("summary") if isinstance(auto_bot_payload.get("summary"), Mapping) else {},
        "autonomous_status": {
            "status": autonomous_payload.get("status") if isinstance(autonomous_payload, Mapping) else None,
            "blockers": autonomous_payload.get("blockers") if isinstance(autonomous_payload, Mapping) else [],
        },
        "strict_corridor_candidates": [
            row
            for row in ((corridor_payload.get("rows") or []) if isinstance(corridor_payload, Mapping) else [])
            if isinstance(row, Mapping) and row.get("status") == "strict_pass_budget_free"
        ],
        "near_miss_candidates": [
            row
            for row in ((corridor_payload.get("rows") or []) if isinstance(corridor_payload, Mapping) else [])
            if isinstance(row, Mapping) and row.get("status") == "near_miss"
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    budget = payload.get("budget") if isinstance(payload.get("budget"), Mapping) else {}
    replay = payload.get("micro_live_replay") if isinstance(payload.get("micro_live_replay"), Mapping) else {}
    loss = payload.get("loss_streak") if isinstance(payload.get("loss_streak"), Mapping) else {}
    lines = [
        "# Safety Recovery Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        "- Read-only: no orders, no live flag edits, no kill-switch edits.",
        "",
        "## Verdict",
        "",
        f"- Verdict: **{summary.get('verdict')}**",
        f"- Kill switch active: **{summary.get('kill_switch_active')}**",
        f"- Loss streak: **{summary.get('loss_streak_count')} / {summary.get('loss_streak_limit')}**",
        f"- Open live positions: **{summary.get('open_live_positions')}**",
        f"- Strict corridor pass if budget-free: **{summary.get('strict_corridor_pass_budget_free')}**",
        f"- Near miss: **{summary.get('near_miss')}**",
        "",
        "## Blockers",
    ]
    for blocker in summary.get("blockers") or []:
        lines.append(f"- `{blocker}`")
    if not summary.get("blockers"):
        lines.append("- none")
    lines.extend(["", "## Required Recovery Actions"])
    for action in summary.get("next_actions") or []:
        lines.append(f"- {action}")
    lines.extend(
        [
            "",
            "## Budget",
            "",
            f"- Today: **${safe_float(budget.get('live_stake_today_usd'), 0.0):.2f} / ${safe_float(budget.get('live_daily_budget_usd'), 0.0):.2f}**",
            f"- Campaign total: **${safe_float(budget.get('live_stake_total_usd'), 0.0):.2f} / ${safe_float(budget.get('live_total_budget_usd'), 0.0):.2f}**",
            f"- Next base order fits daily: **{budget.get('next_base_order_fits_daily')}**",
            f"- Next base order fits total: **{budget.get('next_base_order_fits_total')}**",
            "",
            "## Live Replay",
            "",
            f"- Entries: **{replay.get('entries')}**, closed: **{replay.get('closed')}**, open: **{replay.get('open')}**",
            f"- Outcomes: `{replay.get('by_outcome')}`",
            f"- Loss source: `{loss.get('source')}`",
            "",
            "## Strict Corridor Candidates",
            "",
            "| City | Side | Bucket | Price | Edge | Trust | Confidence |",
            "|---|---|---:|---:|---:|---|---|",
        ]
    )
    candidates = payload.get("strict_corridor_candidates") if isinstance(payload.get("strict_corridor_candidates"), list) else []
    if not candidates:
        lines.append("| n/a |  |  |  |  |  |  |")
    for row in candidates:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {city} | {side} | {bucket} | {price:.3f} | {edge} | {trust} | {conf} |".format(
                city=str(row.get("city") or row.get("icao") or "?").replace("|", "/"),
                side=row.get("side") or "",
                bucket=row.get("bucket_c") if row.get("bucket_c") is not None else "",
                price=safe_float(row.get("price"), 0.0) or 0.0,
                edge=row.get("edge_pct") if row.get("edge_pct") is not None else "",
                trust=row.get("trust_level") or "",
                conf=row.get("confidence") or "",
            )
        )
    lines.append("")
    return "\n".join(lines)


def run_safety_recovery_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> Dict[str, Any]:
    payload = build_payload(**kwargs)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_safety_recovery_audit()
    summary = payload.get("summary", {})
    print(
        "safety_recovery_audit "
        f"verdict={summary.get('verdict')} "
        f"loss_streak={summary.get('loss_streak_count')}/{summary.get('loss_streak_limit')} "
        f"open={summary.get('open_live_positions')} "
        f"strict_corridor={summary.get('strict_corridor_pass_budget_free')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
