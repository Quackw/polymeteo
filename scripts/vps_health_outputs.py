#!/usr/bin/env python3
"""Output and board snapshot helpers for the VPS health board.

Read-only helpers only. This module does not restart services, change live
flags, change risk limits, or place orders.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from scripts.board_io import read_json, write_outputs as write_board_outputs


def _parse_iso_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def merge_live_status_cycle_state(
    cycle_state: Mapping[str, Any],
    live_status: Mapping[str, Any],
) -> dict[str, Any]:
    merged = dict(cycle_state)
    if bool(merged.get("in_progress")):
        return merged
    cycle_status = str(live_status.get("cycle_status") or "").strip().lower()
    overall_status = str(live_status.get("overall_status") or live_status.get("status") or "").strip().lower()
    if cycle_status in {"running", "in_progress"} and overall_status in {"ok", "healthy", ""}:
        merged["in_progress"] = True
        merged["in_progress_source"] = "live_status"
        merged["cycle_status"] = live_status.get("cycle_status")
        merged["cycle_last_success_at"] = live_status.get("cycle_last_success_at")
        if not isinstance(merged.get("last_start_ts"), datetime):
            merged["last_start_ts"] = _parse_iso_dt(live_status.get("cycle_last_success_at"))
    return merged


def board_statuses(watch_files: Mapping[str, Path]) -> dict[str, Any]:
    live = read_json(watch_files["live_status"])
    evidence = read_json(watch_files["evidence_freshness"])
    tooling = read_json(watch_files["tooling_readiness"])
    go_no_go = read_json(watch_files["go_no_go"])
    signal = read_json(watch_files["strict_paper_signal"])
    return {
        "live_status": {
            "overall_status": live.get("overall_status") or live.get("status"),
            "cycle_status": live.get("cycle_status"),
            "tracebacks_60m": live.get("tracebacks_60m"),
            "error_lines_15m": live.get("error_lines_15m"),
            "non_critical_source_issues": live.get("non_critical_source_issues"),
        },
        "evidence_freshness": evidence.get("summary") or evidence,
        "tooling_readiness": tooling.get("summary") or tooling,
        "go_no_go": (go_no_go.get("summary") or {}),
        "strict_paper_signal": (signal.get("summary") or {}),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    checks = summary.get("checks") if isinstance(summary.get("checks"), Mapping) else {}
    top_cpu = summary.get("top_cpu_processes")
    top_cpu_head = top_cpu[0] if isinstance(top_cpu, list) and top_cpu and isinstance(top_cpu[0], Mapping) else {}
    lines = [
        "# VPS Health Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Overall: **{summary.get('overall_status')}**",
        f"- Disk `/`: **{summary.get('root_disk_used_pct')}% used**, `{summary.get('root_disk_free_gib')} GiB` free",
        f"- Memory available: **{summary.get('mem_available_mib')} MiB**",
        f"- Swap used: **{summary.get('swap_used_mib')} MiB**",
        f"- Load: **{summary.get('load1')}** on `{summary.get('cpu_count')}` CPU",
        f"- Top CPU: `{top_cpu_head.get('pcpu')}`% `{top_cpu_head.get('command')}`",
        f"- Process pressure likely source: **{summary.get('process_pressure_likely_source')}**",
        f"- Process pressure dominant CPU/memory roles: **{summary.get('process_pressure_dominant_cpu_role')}/{summary.get('process_pressure_dominant_memory_role')}**",
        f"- Process pressure by role: `{summary.get('process_pressure_by_role')}`",
        f"- Services down: `{summary.get('services_down')}`",
        f"- Stale/missing files: `{summary.get('stale_or_missing_files')}`",
        f"- Artifact dependency warnings: `{summary.get('artifact_dependency_warnings')}`",
        f"- Journal warning lines 30m: `{summary.get('journal_warning_lines_30m')}`",
        f"- Journal warning classes 30m: `{summary.get('journal_warning_classes_30m')}`",
        f"- Journal actionable warning lines 30m: `{summary.get('journal_actionable_warning_lines_30m')}`",
        f"- Next action: **{summary.get('next_action')}**",
        "",
        "## Checks",
        "",
        "| Check | Status |",
        "|---|---|",
    ]
    for key, value in checks.items():
        lines.append(f"| `{key}` | `{value}` |")
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path) -> None:
    write_board_outputs(payload, output_json=output_json, output_md=output_md, render_markdown=render_markdown)
