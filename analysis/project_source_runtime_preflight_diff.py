# ARCH_TAG: analysis

from __future__ import annotations

import sys
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR


ROOT = BASE_DIR
REPORTS_DIR = ROOT / "reports" / "analysis"
RUNTIME_DIR = ROOT / "runtime"


PREFLIGHT_MATRIX = REPORTS_DIR / "source_preflight_matrix.csv"
RUNTIME_STATE = RUNTIME_DIR / "polymeteo_minute_state.json"
RUNTIME_REPORT = REPORTS_DIR / "runtime_source_status_report.md"
RUNTIME_SNAPSHOT_MD = REPORTS_DIR / "runtime_source_status_snapshot.md"
RUNTIME_HIDDEN_ISSUES = REPORTS_DIR / "runtime_hidden_source_issues.csv"
OUT_MD = REPORTS_DIR / "source_runtime_preflight_diff.md"


def display_path(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except Exception:
        return path.as_posix()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: str) -> Optional[datetime]:
    value = (value or "").strip()
    if not value:
        return None
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except Exception:
        return None


def age_minutes(now: datetime, when: Optional[datetime]) -> Optional[float]:
    if not when:
        return None
    return max(0.0, (now - when).total_seconds() / 60.0)


def read_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def runtime_report_generated_at(path: Path) -> Optional[datetime]:
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"- generated_at:\s*`([^`]+)`", text)
    if not match:
        return None
    return parse_iso(match.group(1))


def preflight_status_counts(rows: List[Dict[str, str]]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in rows:
        status = str(row.get("status") or "").strip().upper() or "UNKNOWN"
        counts[status] = counts.get(status, 0) + 1
    return counts


def compact_minutes(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f} min"


def compact_age_seconds(value: Optional[float]) -> str:
    if value is None:
        return "n/a"
    if value < 120:
        return f"{int(value)}s"
    minutes = int(value // 60)
    if minutes < 180:
        return f"{minutes}m"
    hours = minutes / 60.0
    if hours < 72:
        return f"{hours:.1f}h"
    return f"{hours/24.0:.1f}d"


def derived_hidden_rows_from_runtime_state(runtime_state: Dict) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    runtime_sources: Dict[str, Dict] = runtime_state.get("sources") or {}
    for key, info in sorted(runtime_sources.items(), key=lambda item: item[0]):
        status = str(info.get("status") or "").strip()
        health = str(info.get("health_state") or "").strip()
        last_error = str(info.get("last_error") or "").strip()
        mode = str(info.get("current_mode") or "").strip()
        publish_eligible = info.get("publish_eligible")
        is_problem = status not in {"fresh", "aging"} or health not in {"", "healthy", "degraded"} or bool(last_error)
        if not is_problem:
            continue
        if status == "standby" and not last_error and health in {"", "n/a"}:
            continue
        warning_bits = [f"derived from minute-state: status={status or 'n/a'}"]
        if health:
            warning_bits.append(f"health={health}")
        if mode:
            warning_bits.append(f"mode={mode}")
        if publish_eligible is not None:
            warning_bits.append(f"publish_eligible={publish_eligible}")
        rows.append(
            {
                "source": key,
                "status": status.upper() if status else "UNKNOWN",
                "hidden_degraded_source": "true",
                "operator_visible_warning": ", ".join(warning_bits),
                "last_success_at": str(info.get("last_success_at") or "n/a"),
                "last_error": last_error or "n/a",
            }
        )
    return rows


def hidden_rows_for_report(hidden_rows: List[Dict[str, str]], runtime_state: Dict) -> Tuple[List[Dict[str, str]], bool]:
    explicit_rows = [
        row for row in hidden_rows if str(row.get("hidden_degraded_source") or "").strip().lower() == "true"
    ]
    if explicit_rows:
        return explicit_rows, False
    return derived_hidden_rows_from_runtime_state(runtime_state), True


def render_runtime_snapshot(
    now: datetime,
    *,
    runtime_state: Dict,
    hidden_rows: List[Dict[str, str]],
) -> str:
    runtime_generated_at = parse_iso(str(runtime_state.get("generated_at") or ""))
    runtime_state_age_minutes = age_minutes(now, runtime_generated_at)
    overall_status = str(runtime_state.get("overall_status") or "unknown")

    cycle = runtime_state.get("cycle") or {}
    cycle_id = str(cycle.get("cycle_id") or "")
    cycle_status = str(cycle.get("status") or "")
    cycle_note = str(cycle.get("note") or "")

    runtime_sources: Dict[str, Dict] = runtime_state.get("sources") or {}
    sorted_sources = sorted(runtime_sources.items(), key=lambda item: item[0])

    warning_rows = []
    for key, info in sorted_sources:
        status = str(info.get("status") or "")
        health = str(info.get("health_state") or "")
        last_error = info.get("last_error")
        if status != "fresh" or (health and health != "healthy") or last_error:
            warning_rows.append(
                (
                    key,
                    status,
                    health,
                    str(info.get("current_mode") or ""),
                    str(info.get("last_success_at") or ""),
                    str(last_error) if last_error else "n/a",
                )
            )

    hidden_degraded, hidden_rows_fallback = hidden_rows_for_report(hidden_rows, runtime_state)

    lines: List[str] = []
    lines.append("# Runtime Source Status Snapshot (Minute-State)")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{now.isoformat()}`")
    lines.append(f"- Runtime minute-state: `{RUNTIME_STATE.as_posix()}` (age ~{compact_minutes(runtime_state_age_minutes)})")
    lines.append(f"- Runtime minute-state generated_at: `{runtime_generated_at.isoformat() if runtime_generated_at else 'n/a'}`")
    lines.append(f"- Overall status: `{overall_status}`")
    if cycle_id or cycle_status or cycle_note:
        lines.append(f"- Cycle: `{cycle_id or 'n/a'}` `{cycle_status or ''}` {cycle_note}".rstrip())
    lines.append("")

    if hidden_degraded:
        lines.append("## Hidden-Degraded Rows (Operator-Visible Warnings)")
        lines.append("")
        if hidden_rows_fallback:
            lines.append("- Hidden-issue CSV was empty/unavailable at render time; rows below are derived from minute-state.")
            lines.append("")
        lines.append("| Source | Status | Last success | Last error |")
        lines.append("| --- | --- | --- | --- |")
        for row in hidden_degraded[:50]:
            lines.append(
                f"| `{row.get('source')}` | {row.get('status')} | {row.get('last_success_at')} | {row.get('last_error')} |"
            )
        if len(hidden_degraded) > 50:
            lines.append("")
            lines.append(f"_Truncated to first 50; total `{len(hidden_degraded)}` hidden-degraded rows._")
        lines.append("")

    lines.append("## Current Runtime Sources")
    lines.append("")
    if not sorted_sources:
        lines.append("_none_")
        return "\n".join(lines).rstrip() + "\n"
    lines.append("| Source | Status | Health | Mode | Publish eligible | Age | Last success | Last error |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for key, info in sorted_sources:
        status = str(info.get("status") or "n/a")
        health = str(info.get("health_state") or "n/a")
        mode = str(info.get("current_mode") or "n/a")
        publish_eligible = info.get("publish_eligible")
        age_s = info.get("age_seconds")
        last_success = str(info.get("last_success_at") or "n/a")
        last_error = info.get("last_error")
        last_error_text = str(last_error) if last_error else "n/a"
        lines.append(
            "| "
            + " | ".join(
                [
                    f"`{key}`",
                    f"`{status}`",
                    f"`{health}`",
                    f"`{mode}`",
                    f"`{publish_eligible if publish_eligible is not None else 'n/a'}`",
                    f"`{compact_age_seconds(float(age_s)) if age_s is not None else 'n/a'}`",
                    f"`{last_success}`",
                    f"`{last_error_text}`",
                ]
            )
            + " |"
        )
    lines.append("")

    if warning_rows:
        lines.append("## Operator Flags")
        lines.append("")
        lines.append("- Sources are flagged here when `status != fresh`, `health_state != healthy`, or `last_error` is set.")
        lines.append("")
        for key, status, health, mode, last_success, last_error in warning_rows[:25]:
            lines.append(
                f"- `{key}`: status `{status or 'n/a'}`, health `{health or 'n/a'}`, mode `{mode or 'n/a'}`, last_success `{last_success or 'n/a'}`, last_error `{last_error or 'n/a'}`"
            )
        if len(warning_rows) > 25:
            lines.append(f"- _Truncated to first 25; total `{len(warning_rows)}` flagged sources._")
        lines.append("")

    lines.append("## Notes")
    lines.append("")
    lines.append(
        f"- This snapshot is derived directly from runtime minute-state JSON and should be considered the freshest runtime-health view (age ~{compact_minutes(runtime_state_age_minutes)})."
    )
    lines.append(f"- The long-form runtime report `{RUNTIME_REPORT.name}` may be stale; see `{OUT_MD.name}` for staleness warnings.")
    lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render(now: datetime) -> str:
    preflight_rows = read_csv(PREFLIGHT_MATRIX)
    runtime_state = read_json(RUNTIME_STATE)
    hidden_rows = read_csv(RUNTIME_HIDDEN_ISSUES)

    runtime_generated_at = parse_iso(str(runtime_state.get("generated_at") or ""))
    runtime_report_at = runtime_report_generated_at(RUNTIME_REPORT)

    runtime_state_age = age_minutes(now, runtime_generated_at)
    runtime_report_age = age_minutes(now, runtime_report_at)

    counts = preflight_status_counts(preflight_rows)
    down_or_partial = [
        row
        for row in preflight_rows
        if str(row.get("status") or "").strip().upper() in {"DOWN", "PARTIAL", "DEGRADED", "TOKEN_MISSING"}
    ]
    down_or_partial.sort(key=lambda row: (str(row.get("status") or ""), str(row.get("source") or "")))

    runtime_sources: Dict[str, Dict] = runtime_state.get("sources") or {}
    runtime_degraded = []
    for key, info in runtime_sources.items():
        status = str(info.get("status") or "")
        health = str(info.get("health_state") or "")
        if status not in {"fresh", "aging"} or health not in {"healthy", "degraded"}:
            runtime_degraded.append((key, status, health, str(info.get("current_mode") or "")))
    runtime_degraded.sort(key=lambda item: item[0])

    hidden_degraded, hidden_rows_fallback = hidden_rows_for_report(hidden_rows, runtime_state)

    lines: List[str] = []
    lines.append("# Runtime vs Preflight Source Diff")
    lines.append("")
    lines.append(f"- Generated at (UTC): `{now.isoformat()}`")
    lines.append(f"- Preflight matrix: `{display_path(PREFLIGHT_MATRIX)}`")
    lines.append(f"- Runtime state: `{display_path(RUNTIME_STATE)}` (age ~{compact_minutes(runtime_state_age)})")
    lines.append(f"- Runtime snapshot: `{display_path(RUNTIME_SNAPSHOT_MD)}` (derived from minute-state JSON)")
    if runtime_report_at:
        lines.append(
            f"- Runtime report: `{display_path(RUNTIME_REPORT)}` (generated_at {runtime_report_at.isoformat()}; age ~{compact_minutes(runtime_report_age)})"
        )
    else:
        lines.append(f"- Runtime report: `{display_path(RUNTIME_REPORT)}` (missing or unparseable generated_at)")
    lines.append("")

    lines.append("## Preflight Status Counts")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("| --- | ---: |")
    for status in sorted(counts.keys()):
        lines.append(f"| {status} | {counts[status]} |")
    lines.append("")

    lines.append("## Preflight Sources With Issues")
    lines.append("")
    if not down_or_partial:
        lines.append("_none_")
    else:
        lines.append("| Source | Status | Auth | Runtime | Settlement | Trading evidence | Notes |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for row in down_or_partial:
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"`{row.get('source')}`",
                        f"`{row.get('status')}`",
                        str(row.get("auth_status") or ""),
                        str(row.get("usable_for_runtime") or ""),
                        str(row.get("usable_for_settlement") or ""),
                        str(row.get("usable_for_trading_evidence") or ""),
                        str(row.get("notes") or ""),
                    ]
                )
                + " |"
            )
    lines.append("")

    lines.append("## Runtime Issues Not Obvious From Preflight")
    lines.append("")
    if not hidden_degraded:
        lines.append("_none_")
    else:
        if hidden_rows_fallback:
            lines.append("_Derived from runtime minute-state because `runtime_hidden_source_issues.csv` was empty or unavailable at render time._")
            lines.append("")
        lines.append("| Runtime source | Status | Operator warning | Last success | Last error |")
        lines.append("| --- | --- | --- | --- | --- |")
        for row in hidden_degraded[:50]:
            lines.append(
                f"| `{row.get('source')}` | {row.get('status')} | {row.get('operator_visible_warning')} | {row.get('last_success_at')} | {row.get('last_error')} |"
            )
        if len(hidden_degraded) > 50:
            lines.append("")
            lines.append(f"_Truncated to first 50; total `{len(hidden_degraded)}` hidden-degraded rows._")
    lines.append("")

    lines.append("## Runtime State Sources With Non-Fresh/Non-Healthy State")
    lines.append("")
    if not runtime_degraded:
        lines.append("_none_")
    else:
        lines.append("| Source | Status | Health | Mode |")
        lines.append("| --- | --- | --- | --- |")
        for key, status, health, mode in runtime_degraded:
            lines.append(f"| `{key}` | `{status}` | `{health}` | `{mode}` |")
    lines.append("")

    lines.append("## Notes")
    lines.append("")
    if runtime_report_age is not None and runtime_report_age > 30:
        lines.append(
            "- Runtime source report is stale (>30m). Treat it as informational only; prefer preflight + minute-state JSON for current health."
        )
    lines.append("- Preflight probes may fail in sandboxed environments with DNS restrictions; treat DOWN as 'unverified' unless corroborated by live logs.")
    lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    now = utc_now()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    runtime_state = read_json(RUNTIME_STATE)
    hidden_rows = read_csv(RUNTIME_HIDDEN_ISSUES)
    RUNTIME_SNAPSHOT_MD.write_text(
        render_runtime_snapshot(now, runtime_state=runtime_state, hidden_rows=hidden_rows),
        encoding="utf-8",
    )
    OUT_MD.write_text(render(now), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
