"""Markdown renderers for the weather brain paper simulator.

These helpers are output-only. They do not compute paper permissions, modify
history, send Telegram messages, place orders, change live flags, or alter risk
limits.
"""

from __future__ import annotations

from typing import Any, Mapping


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Paper Trade Simulator",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only simulation gated by weather brain**. No real orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Raw rows before dedup: **{s.get('raw_rows_before_dedup')}**",
        f"- Duplicate paper cases / rows removed: **{s.get('duplicate_paper_cases')} / {s.get('duplicate_rows_removed')}**",
        f"- Weather-supported paper rows: **{s.get('paper_supported_rows')}**",
        f"- Soft-supported paper rows: **{s.get('paper_soft_supported_rows')}**",
        f"- Trial-supported paper rows: **{s.get('paper_trial_supported_rows')}**",
        f"- All tradable paper rows: **{s.get('paper_supported_rows_all')}**",
        f"- All simulated paper rows: **{s.get('paper_simulated_rows_all')}**",
        f"- Closed paper rows: **{s.get('paper_closed_rows')}**",
        f"- Soft-closed paper rows: **{s.get('paper_soft_closed_rows')}**",
        f"- Trial-closed paper rows: **{s.get('paper_trial_closed_rows')}**",
        f"- Pending truth rows: **{s.get('paper_pending_truth_rows')}**",
        f"- Soft pending truth rows: **{s.get('paper_soft_pending_truth_rows')}**",
        f"- Trial pending truth rows: **{s.get('paper_trial_pending_truth_rows')}**",
        f"- Paper wins/losses: **{s.get('paper_wins')} / {s.get('paper_losses')}**",
        f"- Paper PnL: **{s.get('paper_pnl_usd')}**",
        f"- Soft paper PnL: **{s.get('paper_soft_pnl_usd')}**",
        f"- Trial paper PnL: **{s.get('paper_trial_pnl_usd')}**",
        f"- Preflip bucket sources: `{s.get('by_preflip_bucket_used_source')}`",
        f"- Preflip bucket link status: `{s.get('by_preflip_bucket_link_status')}`",
        "",
        "| Permission | Outcome | ICAO | Strategy | Side | Bucket | Gate | Truth | PnL |",
        "|---|---|---:|---|---:|---:|---|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {perm} | {outcome} | `{icao}` | {strategy} | {side} | {bucket} | {gate} | {truth} | {pnl} |".format(
                perm=row.get("paper_permission"),
                outcome=row.get("paper_outcome"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                gate=row.get("weather_brain_gate"),
                truth=row.get("truth_bucket"),
                pnl=row.get("paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"


def render_history_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    strict = s.get("history_strict_performance") if isinstance(s.get("history_strict_performance"), Mapping) else {}
    soft = s.get("history_soft_performance") if isinstance(s.get("history_soft_performance"), Mapping) else {}
    trial = s.get("history_trial_performance") if isinstance(s.get("history_trial_performance"), Mapping) else {}
    lines = [
        "# Weather Brain Paper Trade Simulator History",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **persistent paper simulation history**. This accumulates paper cases across snapshot rebuilds. No real orders, no live flags.",
        "",
        f"- History rows: **{s.get('history_rows')}**",
        f"- Ever strict / soft / trial: **{s.get('history_ever_strict_supported_rows')} / {s.get('history_ever_soft_supported_rows')} / {s.get('history_ever_trial_supported_rows')}**",
        f"- Ever closed rows: **{s.get('history_ever_closed_rows')}**",
        f"- Strict closed W/L/PnL: **{strict.get('wins')} / {strict.get('losses')} / {strict.get('pnl_usd')}**",
        f"- Soft closed W/L/PnL: **{soft.get('wins')} / {soft.get('losses')} / {soft.get('pnl_usd')}**",
        f"- Trial closed W/L/PnL: **{trial.get('wins')} / {trial.get('losses')} / {trial.get('pnl_usd')}**",
        "",
        "| First seen | Last seen | ICAO | Strategy | Side | Bucket | Current permission | Historical outcome | PnL |",
        "|---|---|---:|---|---:|---:|---|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {first} | {last} | `{icao}` | {strategy} | {side} | {bucket} | {perm} | {outcome} | {pnl} |".format(
                first=row.get("first_seen_at_utc"),
                last=row.get("last_seen_at_utc"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                perm=row.get("current_paper_permission"),
                outcome=row.get("historical_paper_outcome"),
                pnl=row.get("historical_paper_pnl_usd"),
            )
        )
    return "\n".join(lines) + "\n"
