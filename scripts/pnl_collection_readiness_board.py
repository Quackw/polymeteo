#!/usr/bin/env python3
"""Read-only readiness board for lightweight PnL evidence collection.

This board is intentionally narrower than the generic VPS health board. It
answers one operator question: are the safe paper/passport observers and core
paper artifacts fresh enough to keep collecting PnL evidence? Legacy diagnostic
artifacts are shown separately so old research files do not hide active errors
or create false alarms.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.board_io import read_json, safe_float, write_outputs  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MONITORING_DIR = BASE_DIR / "monitoring"

OUTPUT_JSON = ANALYSIS_DIR / "pnl_collection_readiness_board.json"
OUTPUT_MD = ANALYSIS_DIR / "pnl_collection_readiness_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "pnl_collection_readiness_board.csv"

REQUIRED_SCREENS = ("paper_outcome_watcher", "strict_window_observer")
OPTIONAL_SCREENS = ("market_inertia_asian_preopen_wait",)

ACTIVE_ARTIFACTS: dict[str, tuple[Path, int, int]] = {
    "go_no_go": (ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json", 45 * 60, 90 * 60),
    "strict_paper_signal": (ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json", 60 * 60, 120 * 60),
    "paper_trade_simulator": (ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json", 60 * 60, 120 * 60),
    "paper_outcome_watcher": (ANALYSIS_DIR / "weather_brain_paper_outcome_watcher.json", 30 * 60, 60 * 60),
    "strict_window_observer": (ANALYSIS_DIR / "weather_brain_strict_window_observer.json", 30 * 60, 60 * 60),
    "deal_passport": (ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.json", 6 * 3600, 24 * 3600),
    "deal_passport_journal": (ANALYSIS_DIR / "weather_market_inertia_deal_passport_journal.json", 6 * 3600, 24 * 3600),
    "bucket_hold_passport": (ANALYSIS_DIR / "weather_market_inertia_bucket_hold_passport_board.json", 6 * 3600, 24 * 3600),
    "self_deception_guard": (ANALYSIS_DIR / "weather_market_inertia_self_deception_guard_board.json", 6 * 3600, 24 * 3600),
}

ADVISORY_ARTIFACTS: dict[str, tuple[Path, int, int]] = {
    # `live_status` belongs to the heavy collector runtime. In lightweight PnL
    # mode that runtime may be intentionally stopped, so stale live status is
    # useful context but must not block paper/passport evidence collection.
    "live_status": (MONITORING_DIR / "live_status.json", 15 * 60, 30 * 60),
}

LEGACY_DIAGNOSTIC_ARTIFACTS: dict[str, tuple[Path, int, int]] = {
    "tooling_readiness": (ANALYSIS_DIR / "polymeteo_2_0_tooling_readiness.json", 24 * 3600, 72 * 3600),
    "source_runtime_repair_worklist": (ANALYSIS_DIR / "source_runtime_repair_worklist.json", 24 * 3600, 72 * 3600),
    "source_runtime_repair_progress": (ANALYSIS_DIR / "source_runtime_repair_progress.json", 24 * 3600, 72 * 3600),
    "source_runtime_repair_clearance": (ANALYSIS_DIR / "source_runtime_repair_clearance_review.json", 24 * 3600, 72 * 3600),
    "source_reliability": (ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json", 45 * 60, 90 * 60),
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def run_cmd(args: Sequence[str], *, timeout: int = 5) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    except Exception as exc:
        return 127, "", str(exc)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def screen_text() -> str:
    _rc, out, err = run_cmd(["screen", "-ls"], timeout=5)
    return "\n".join(part for part in (out, err) if part)


def top_process_rows() -> list[dict[str, Any]]:
    rc, out, _err = run_cmd(["ps", "-eo", "pid,ppid,etime,pcpu,pmem,args", "--sort=-pcpu"], timeout=5)
    if rc != 0:
        return []
    rows: list[dict[str, Any]] = []
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 5)
        if len(parts) < 6:
            continue
        pid, ppid, etime, pcpu, pmem, command = parts
        if not any(marker in command for marker in ("polymeteo", "weather_brain", "market_inertia")):
            continue
        rows.append(
            {
                "pid": int(safe_float(pid, 0) or 0),
                "ppid": int(safe_float(ppid, 0) or 0),
                "etime": etime,
                "pcpu": safe_float(pcpu, 0.0),
                "pmem": safe_float(pmem, 0.0),
                "command": command,
            }
        )
    return rows


def classify_age(age_sec: int | None, warn_sec: int, critical_sec: int) -> str:
    if age_sec is None:
        return "critical"
    if age_sec >= critical_sec:
        return "critical"
    if age_sec >= warn_sec:
        return "warning"
    return "ok"


def artifact_row(name: str, path: Path, warn_sec: int, critical_sec: int, *, now_ts: float, kind: str) -> dict[str, Any]:
    if not path.exists():
        return {
            "name": name,
            "kind": kind,
            "path": str(path),
            "exists": False,
            "age_sec": None,
            "status": "critical",
        }
    stat = path.stat()
    age_sec = max(0, int(now_ts - stat.st_mtime))
    return {
        "name": name,
        "kind": kind,
        "path": str(path),
        "exists": True,
        "age_sec": age_sec,
        "mtime_utc": datetime.fromtimestamp(stat.st_mtime, timezone.utc).replace(microsecond=0).isoformat(),
        "size_mb": round(stat.st_size / (1024**2), 3),
        "status": classify_age(age_sec, warn_sec, critical_sec),
    }


def screen_summary(raw: str) -> dict[str, Any]:
    found = sorted({name for name in (*REQUIRED_SCREENS, *OPTIONAL_SCREENS) if name in raw})
    missing_required = [name for name in REQUIRED_SCREENS if name not in found]
    return {
        "required": list(REQUIRED_SCREENS),
        "optional": list(OPTIONAL_SCREENS),
        "found": found,
        "missing_required": missing_required,
        "status": "ok" if not missing_required else "critical",
    }


def gate_summary() -> dict[str, Any]:
    telegram = read_json(ANALYSIS_DIR / "weather_brain_strict_paper_telegram_watcher.json")
    go = read_json(ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json")
    live = read_json(MONITORING_DIR / "live_status.json")
    telegram_summary = telegram.get("summary") if isinstance(telegram.get("summary"), Mapping) else telegram
    go_summary = go.get("summary") if isinstance(go.get("summary"), Mapping) else go
    selected = int(safe_float(telegram_summary.get("selected", telegram_summary.get("alerts_selected")), 0) or 0)
    sent = int(safe_float(telegram_summary.get("sent", telegram_summary.get("alerts_sent")), 0) or 0)
    outbound_enabled = bool(
        telegram_summary.get("telegram_outbound_enabled")
        or telegram_summary.get("outbound_enabled")
        or telegram_summary.get("alerts_enabled")
    )
    go_verdict = str(go_summary.get("go_no_go_verdict") or go_summary.get("automation_verdict") or go.get("go_no_go_verdict") or "")
    live_status = str(live.get("overall_status") or live.get("status") or "")
    gates_closed = selected == 0 and sent == 0 and not outbound_enabled
    return {
        "telegram_selected": selected,
        "telegram_sent": sent,
        "telegram_outbound_enabled": outbound_enabled,
        "telegram_closed": gates_closed,
        "go_no_go_verdict": go_verdict,
        "live_status": live_status,
        "status": "ok" if gates_closed and go_verdict in {"wait_supported_rows", "wait_more_supported_closes", ""} else "warning",
    }


def process_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    heavy_rows = [
        dict(row)
        for row in rows
        if "polymeteo_unified.py" in str(row.get("command") or "")
    ]
    high_cpu_rows = [row for row in rows if (safe_float(row.get("pcpu"), 0.0) or 0.0) >= 80.0]
    by_role = Counter()
    for row in rows:
        command = str(row.get("command") or "")
        if "polymeteo_unified.py" in command:
            by_role["heavy_core_runtime"] += 1
        elif "weather_brain_paper_outcome_watcher.py" in command:
            by_role["paper_outcome_watcher"] += 1
        elif "weather_brain_strict_window_observer.py" in command or "strict_window_observer" in command:
            by_role["strict_window_observer"] += 1
        elif "weather_market_inertia_early_capture_loop.sh" in command:
            by_role["market_inertia_preopen_wait"] += 1
        else:
            by_role["other_project"] += 1
    return {
        "project_process_rows": len(rows),
        "by_role": dict(by_role),
        "heavy_core_runtime_rows": len(heavy_rows),
        "high_cpu_rows": len(high_cpu_rows),
        "heavy_core_runtime_active": bool(heavy_rows),
        "top_rows": list(rows[:10]),
    }


def build_payload(
    *,
    generated_at_utc: str | None = None,
    now_ts: float | None = None,
    screen_raw: str | None = None,
    process_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    ts = time.time() if now_ts is None else now_ts
    active_rows = [
        artifact_row(name, path, warn, critical, now_ts=ts, kind="active")
        for name, (path, warn, critical) in ACTIVE_ARTIFACTS.items()
    ]
    legacy_rows = [
        artifact_row(name, path, warn, critical, now_ts=ts, kind="legacy_diagnostic")
        for name, (path, warn, critical) in LEGACY_DIAGNOSTIC_ARTIFACTS.items()
    ]
    advisory_rows = [
        artifact_row(name, path, warn, critical, now_ts=ts, kind="advisory")
        for name, (path, warn, critical) in ADVISORY_ARTIFACTS.items()
    ]
    screens = screen_summary(screen_text() if screen_raw is None else screen_raw)
    gates = gate_summary()
    processes = process_summary(top_process_rows() if process_rows is None else process_rows)
    active_bad = [row for row in active_rows if row["status"] == "critical"]
    active_warning = [row for row in active_rows if row["status"] == "warning"]
    legacy_bad = [row for row in legacy_rows if row["status"] != "ok"]
    advisory_bad = [row for row in advisory_rows if row["status"] != "ok"]

    blockers: list[str] = []
    warnings: list[str] = []
    if screens["missing_required"]:
        blockers.append("required_light_observers_missing")
    if active_bad:
        blockers.append("active_pnl_artifacts_stale_or_missing")
    if gates["status"] != "ok":
        warnings.append("gates_not_in_expected_wait_state")
    if processes["heavy_core_runtime_active"]:
        warnings.append("heavy_core_runtime_active")
    if active_warning:
        warnings.append("active_pnl_artifacts_warning")
    if advisory_bad:
        warnings.append("advisory_artifacts_stale")
    if legacy_bad:
        warnings.append("legacy_diagnostics_stale")

    status = "ready" if not blockers else "not_collecting"
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "pnl_collection_readiness_board",
        "read_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_sent": 0,
        "summary": {
            "status": status,
            "blockers": blockers,
            "warnings": warnings,
            "required_light_observers_found": len(REQUIRED_SCREENS) - len(screens["missing_required"]),
            "required_light_observers_total": len(REQUIRED_SCREENS),
            "missing_required_light_observers": screens["missing_required"],
            "active_artifact_critical_rows": len(active_bad),
            "active_artifact_warning_rows": len(active_warning),
            "legacy_stale_rows": len(legacy_bad),
            "advisory_stale_rows": len(advisory_bad),
            "telegram_closed": gates["telegram_closed"],
            "go_no_go_verdict": gates["go_no_go_verdict"],
            "live_status": gates["live_status"],
            "heavy_core_runtime_active": processes["heavy_core_runtime_active"],
            "project_process_rows": processes["project_process_rows"],
            "next_action": (
                "keep lightweight observers running and review new passports"
                if status == "ready"
                else "refresh active paper/passport artifacts before judging PnL movement"
                if "active_pnl_artifacts_stale_or_missing" in blockers
                else "start missing read-only lightweight observers before judging PnL movement"
            ),
        },
        "screens": screens,
        "gates": gates,
        "processes": processes,
        "rows": [*active_rows, *advisory_rows, *legacy_rows],
        "policy": {
            "diagnostic_only": True,
            "legacy_diagnostics_do_not_block_pnl_collection": True,
            "requires_live_trading": False,
            "promotion_allowed_by_this_board": False,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# PnL Collection Readiness Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only lightweight PnL collection readiness**. No live flags, no risk changes, no orders.",
        "",
        f"- Status: **{s.get('status')}**",
        f"- Required observers: **{s.get('required_light_observers_found')}/{s.get('required_light_observers_total')}**",
        f"- Missing observers: `{s.get('missing_required_light_observers')}`",
        f"- Active artifact critical/warning: **{s.get('active_artifact_critical_rows')}/{s.get('active_artifact_warning_rows')}**",
        f"- Advisory stale rows: **{s.get('advisory_stale_rows')}**",
        f"- Legacy stale rows: **{s.get('legacy_stale_rows')}**",
        f"- Telegram closed: **{s.get('telegram_closed')}**",
        f"- Go/no-go: **{s.get('go_no_go_verdict')}**",
        f"- Heavy core runtime active: **{s.get('heavy_core_runtime_active')}**",
        f"- Project process rows: **{s.get('project_process_rows')}**",
        f"- Blockers: `{s.get('blockers')}`",
        f"- Warnings: `{s.get('warnings')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Kind | Name | Status | Age sec | Path |",
        "|---|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('kind')} | `{row.get('name')}` | {row.get('status')} | "
            f"{row.get('age_sec')} | `{row.get('path')}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = ["kind", "name", "status", "age_sec", "mtime_utc", "path"]


def run_pnl_collection_readiness_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_outputs(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        render_markdown=render_markdown,
        csv_fieldnames=CSV_FIELDS,
    )
    return payload


def main() -> int:
    payload = run_pnl_collection_readiness_board()
    s = payload.get("summary") or {}
    print(
        "pnl_collection_readiness_board "
        f"status={s.get('status')} observers={s.get('required_light_observers_found')}/{s.get('required_light_observers_total')} "
        f"active_critical={s.get('active_artifact_critical_rows')} legacy_stale={s.get('legacy_stale_rows')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
