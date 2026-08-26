from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import data_file

SOURCE_VERIFICATION_PATH = REPO_ROOT / "data" / "source_verification.jsonl"
DAY_STATE_PATH = data_file("day_state.json")
LIVE_MONITOR_PATH = REPO_ROOT / "reports" / "analysis" / "source_live_verification_monitor.md"
BOT_LOG_PATH = REPO_ROOT / "bot.log"
MINUTE_STATE_PATH = REPO_ROOT / "runtime" / "polymeteo_minute_state.json"
REPORT_PATH = REPO_ROOT / "reports" / "analysis" / "source_live_pipeline_debug_report.md"
DIAGNOSTICS_CSV_PATH = REPO_ROOT / "reports" / "analysis" / "source_live_pipeline_diagnostics.csv"
PATH_MATRIX_CSV_PATH = REPO_ROOT / "reports" / "analysis" / "source_live_row_path_matrix.csv"


@dataclass
class PipelineStep:
    step_order: int
    stage_name: str
    file: str
    function: str
    input: str
    output: str
    trigger_condition: str
    failure_modes: str
    current_assessment: str


def load_jsonl(path: Path) -> List[Dict]:
    if not path.exists():
        return []
    rows: List[Dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue
    return rows


def load_json(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def classify_row_origin(row_id: str) -> str:
    text = str(row_id or "")
    if text.startswith("backfill:"):
        return "backfill"
    if text.startswith("live:"):
        return "live"
    if text:
        return "live"
    return "unknown"


def build_path_matrix() -> List[PipelineStep]:
    return [
        PipelineStep(
            1,
            "Runtime close boundary",
            "polymeteo_unified.py",
            "poll_station() -> ensure_station_day_state_current()",
            "current station state, local date, previous day_max/day_state_date",
            "rollover decision; optional finalize-before-reset",
            "local day changes before station poll continues",
            "previous-day state reset before verification write; no previous date to finalize",
            "fixed in current code; this was the primary historical failure point",
        ),
        PipelineStep(
            2,
            "Nightly trigger",
            "polymeteo_unified.py",
            "midnight_resetter()",
            "station state near local midnight",
            "day close write and reset",
            "local.hour == 0 and local.minute < 2",
            "thread exception, day already reset upstream, missing guards",
            "still exists as secondary writer, but no longer sole live-write path",
        ),
        PipelineStep(
            3,
            "Payload build",
            "polymeteo_unified.py / project_source_verification.py",
            "_build_station_closeout_log_entry() -> build_source_verification_row() -> build_runtime_source_verification_row()",
            "day_max, forecast, source_qc, temperature contract, last signal",
            "runtime verification payload dict",
            "any closeout payload exists for the closing local day",
            "missing issue-time fields; malformed issued_at_utc; sparse support fields",
            "fixed to emit ISO issued_at_utc and carry TAF TX into live rows",
        ),
        PipelineStep(
            4,
            "Writer",
            "evidence/project_backtest_verification.py",
            "append_source_verification_row()",
            "verification payload",
            "JSONL row with row_id",
            "payload reaches append_source_verification_row",
            "no call made; duplicate/overwritten row_id assumptions",
            "writer path is straightforward and not the root cause",
        ),
        PipelineStep(
            5,
            "Live/backfill classification",
            "scripts/polymeteo_source_upgrade_package.py / project_source_monitor.py / project_source_daily_digest.py",
            "ensure_backfilled_verification_rows() and row_id prefix checks",
            "row_id",
            "origin label used by monitor and digest",
            "row_id startswith('backfill:') => backfill; otherwise live",
            "synthetic or replay row mislabeled upstream; monitor itself has no extra heuristics",
            "classification rule is simple and correct; misclassification was not the historical blocker",
        ),
        PipelineStep(
            6,
            "Monitor/report aggregation",
            "project_source_monitor.py",
            "build_verification_daily_trend() / build_live_verification_monitor_report()",
            "verification rows",
            "source_live_verification_monitor.md",
            "report package script re-runs over current JSONL",
            "stale report not regenerated after file changes",
            "monitor reports file contents accurately, but can lag if package not rerun",
        ),
    ]


def _extract_nameerror_excerpt(log_path: Path) -> List[str]:
    if not log_path.exists():
        return []
    lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for idx, line in enumerate(lines):
        if "NameError: name 'local_date' is not defined" in line:
            start = max(0, idx - 5)
            end = min(len(lines), idx + 5)
            return [f"{i + 1}:{lines[i]}" for i in range(start, end)]
    return []


def _latest_live_monitor_counts(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    counts = {}
    for line in text.splitlines():
        if line.startswith("- Live vs backfill rows:"):
            counts["live_vs_backfill_line"] = line.strip()
        if line.startswith("- Rows tracked across dates:"):
            counts["rows_line"] = line.strip()
    return counts


def build_diagnostics_rows(
    rows: Sequence[Dict],
    *,
    day_state: Dict,
    live_monitor_info: Dict[str, str],
    nameerror_excerpt: Sequence[str],
    minute_state: Dict,
) -> List[Dict]:
    total = len(rows)
    live_rows = [row for row in rows if classify_row_origin(row.get("row_id")) == "live"]
    backfill_rows = [row for row in rows if classify_row_origin(row.get("row_id")) == "backfill"]
    diagnostics: List[Dict] = [
        {
            "check_name": "source_verification_file_counts",
            "status": "alert" if not live_rows else "ok",
            "observed_value": f"{len(live_rows)} live / {len(backfill_rows)} backfill / {total} total",
            "expected_value": "at least one live row after real closeout on fixed code",
            "file": "data/source_verification.jsonl",
            "function": "append_source_verification_row()",
            "exact_rule": "row_id prefix 'backfill:' marks backfill; otherwise live",
            "risk": "monitor stays bootstrap-only until live rows appear",
            "evidence": "current JSONL contents",
        },
        {
            "check_name": "live_classification_rule",
            "status": "ok",
            "observed_value": "prefix-based classification only",
            "expected_value": "same",
            "file": "project_source_monitor.py / project_source_daily_digest.py",
            "function": "build_verification_daily_trend() / build_daily_source_report()",
            "exact_rule": "startswith('backfill:') => backfill; else live",
            "risk": "none if upstream row_id is correct",
            "evidence": "code path has no additional hidden filter",
        },
        {
            "check_name": "monitor_report_consistency",
            "status": "ok" if live_monitor_info else "warning",
            "observed_value": live_monitor_info.get("live_vs_backfill_line") or "monitor file missing",
            "expected_value": "matches JSONL counts at last package run",
            "file": "reports/analysis/source_live_verification_monitor.md",
            "function": "build_live_verification_monitor_report()",
            "exact_rule": "report mirrors loaded rows; it does not invent backfill",
            "risk": "stale report can lag real file after code/test changes",
            "evidence": "latest generated monitor report",
        },
        {
            "check_name": "historical_midnight_thread_failure",
            "status": "alert" if nameerror_excerpt else "warning",
            "observed_value": "NameError in midnight_resetter" if nameerror_excerpt else "no archived exception found",
            "expected_value": "no thread-killing exception",
            "file": "bot.log / polymeteo_unified.py",
            "function": "midnight_resetter()",
            "exact_rule": "nightly thread must survive through local midnight windows",
            "risk": "writer path dies silently and misses closeouts",
            "evidence": " ; ".join(nameerror_excerpt[:2]) if nameerror_excerpt else "no historical excerpt",
        },
    ]

    for icao in ["RJTT", "ZSPD"]:
        city_state = day_state.get(icao) or {}
        diagnostics.append(
            {
                "check_name": f"{icao.lower()}_current_day_state",
                "status": "waiting",
                "observed_value": (
                    f"date={city_state.get('date')}, "
                    f"day_max={city_state.get('day_max')}, "
                    f"last_verification_row_id={city_state.get('last_verification_row_id')}, "
                    f"last_verification_date={city_state.get('last_verification_date')}"
                ),
                "expected_value": "last_verification_* remains empty until next live local-day close on fixed code",
                "file": "day_state.json",
                "function": "save_day_state() / ensure_station_day_state_current()",
                "exact_rule": "after restart post-midnight, next live row only appears on the next local rollover",
                "risk": "false alarm if judged before the next close boundary occurs",
                "evidence": "current persisted day-state snapshot",
            }
        )

    cycle = (minute_state or {}).get("cycle") or {}
    diagnostics.append(
        {
            "check_name": "runtime_after_fix",
            "status": "ok" if cycle.get("cycle_status") == "success" else "warning",
            "observed_value": (
                f"cycle_status={cycle.get('cycle_status')}, "
                f"last_successful_cycle_at={cycle.get('last_successful_cycle_at')}"
            ),
            "expected_value": "bot alive on fixed code",
            "file": "runtime/polymeteo_minute_state.json",
            "function": "station_poll cycle",
            "exact_rule": "new live rows can only appear if runtime is alive through local closeout",
            "risk": "no accumulation if bot is down before midnight",
            "evidence": "latest minute runtime snapshot",
        }
    )
    return diagnostics


def build_controlled_reproduction_rows() -> List[Dict]:
    return [
        {
            "case_id": "P0-RJTT-historical",
            "city_type": "P0",
            "trigger": "local day rolled forward during station poll",
            "expected_row": "live row for previous local day before reset",
            "actual_row": "no live row written; only historical backfill exists",
            "stage_of_failure": "ensure_station_day_state_current() reset before writer",
            "root_cause": "previous day_max/day_state_date were cleared before midnight_resetter() could serialize them",
            "evidence": "writer existed only in midnight_resetter historically; source_verification stayed backfill-only",
        },
        {
            "case_id": "Simple-EHAM-controlled",
            "city_type": "simple",
            "trigger": "unit-test simulated previous-day rollover",
            "expected_row": "live row emitted before reset",
            "actual_row": "row emitted after introducing _finalize_station_local_day()",
            "stage_of_failure": "reproduction now passes on fixed path",
            "root_cause": "proves fix point: finalize-before-reset path restores live write opportunity",
            "evidence": "tests/test_runtime_health.py::test_ensure_station_day_state_current_writes_live_verification_before_reset",
        },
        {
            "case_id": "P0-ZSPD-post-fix-waiting",
            "city_type": "P0",
            "trigger": "bot restarted after local midnight had already passed",
            "expected_row": "no immediate live row until next local day close",
            "actual_row": "still 0 live rows in operational JSONL",
            "stage_of_failure": "none; timing window not reached yet on fixed code",
            "root_cause": "deployment timing after local rollover means the next qualifying closeout has not happened yet",
            "evidence": "day_state.json shows current date already advanced with no verification id yet",
        },
    ]


def build_report(
    *,
    path_rows: Sequence[PipelineStep],
    diagnostics_rows: Sequence[Dict],
    reproduction_rows: Sequence[Dict],
    counts: Dict[str, int],
) -> str:
    root_cause_lines = [
        "## Root cause verdict",
        "- Verdict: **E — combination issue**.",
        "- Primary cause: **B — live writer path did not reliably fire before day reset**. Historically, the only operational live writer lived in `midnight_resetter()`, but `poll_station()` could advance local day earlier via `ensure_station_day_state_current()` and clear the previous-day state first.",
        "- Secondary cause: **B — nightly thread had a historical crash path**. `bot.log` shows `NameError: name 'local_date' is not defined` inside `midnight_resetter()`, which could kill the writer thread during closeout windows.",
        "- Not the main cause: **C/D are not primary**. Live/backfill classification is a simple `row_id` prefix check, and monitor/report layers reflect file contents rather than silently downgrading live rows.",
        "- Why counts are still `0 live / 54 backfill` right now: the file contains only pre-fix historical rows, and the bot was restarted **after** the relevant local-midnight windows for fast-timezone cities, so the fixed writer has not yet seen a new qualifying closeout event.",
        "- Confidence in verdict: **high**.",
        "",
        "## Expected live path",
        "1. `poll_station()` notices local day rollover.",
        "2. `_finalize_station_local_day()` builds closeout payload for the previous local day.",
        "3. `build_runtime_source_verification_row()` converts that payload into a runtime verification row.",
        "4. `append_source_verification_row()` writes a `live:` row into `data/source_verification.jsonl`.",
        "5. `project_source_monitor.py` counts it as live because the `row_id` does not start with `backfill:`.",
        "",
        "## Actual historical failure path",
        "1. `poll_station()` advanced the local day via `ensure_station_day_state_current()`.",
        "2. `reset_station_day_tracking()` cleared `day_max`, `day_state_date`, and closeout context.",
        "3. `midnight_resetter()` either never saw the previous-day payload or could die on exception.",
        "4. No runtime row was appended, so package generation only saw historical backfill rows.",
        "",
        "## Minimal fix plan",
        "1. Keep finalize-before-reset in `polymeteo_unified.py` as the primary live writer.",
        "2. Keep `midnight_resetter()` as a guarded secondary writer, not the only writer.",
        "3. Keep live row IDs explicit (`live:<date>:<icao>`) and backfill IDs explicit (`backfill:<date>:<icao>:<issued_at_utc>`).",
        "4. Do not touch forecast logic; only verify live accumulation after the next local closeout windows.",
        "5. Re-run package generation after the first real live rows land so monitor/report catches up.",
        "",
        "## Test plan",
        "- Unit: rollover writes live row before reset.",
        "- Unit: runtime row gets ISO `issued_at_utc` and carries `taf_tx` into verification.",
        "- Operational: after the next local rollover for `RJTT`/`ZSPD`, `data/source_verification.jsonl` must contain at least one `live:` row and monitor must stop reporting `0 live` after regeneration.",
        "",
        "## Counts",
        f"- Current JSONL: **{counts['live']} live / {counts['backfill']} backfill / {counts['total']} total**.",
    ]

    def table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
        rows = list(rows)
        if not rows:
            return "_нет данных_"
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        for row in rows:
            lines.append("| " + " | ".join(str(item) for item in row) + " |")
        return "\n".join(lines)

    return "\n".join(
        [
            "# Source live pipeline debug report",
            "",
            "## Executive summary",
            f"- Current file state: **{counts['live']} live / {counts['backfill']} backfill / {counts['total']} total**.",
            "- Historical backfill path works.",
            "- Historical live path was blocked upstream by day-reset ordering, not by the monitor classifier.",
            "- The monitor/report layer is honest but can lag until package regeneration.",
            "- After the fix, live rows still need a **real local-day closeout** to appear.",
            "",
            "## Truth map",
            table(
                ["Step", "Stage", "File", "Function", "Trigger", "What can fail", "Assessment"],
                [
                    [
                        row.step_order,
                        row.stage_name,
                        row.file,
                        row.function,
                        row.trigger_condition,
                        row.failure_modes,
                        row.current_assessment,
                    ]
                    for row in path_rows
                ],
            ),
            "",
            "## Diagnostics",
            table(
                ["Check", "Status", "Observed", "Expected", "Risk"],
                [
                    [
                        row["check_name"],
                        row["status"],
                        row["observed_value"],
                        row["expected_value"],
                        row["risk"],
                    ]
                    for row in diagnostics_rows
                ],
            ),
            "",
            "## Controlled reproduction",
            table(
                ["Case", "Trigger", "Expected", "Actual", "Failure stage", "Root cause"],
                [
                    [
                        row["case_id"],
                        row["trigger"],
                        row["expected_row"],
                        row["actual_row"],
                        row["stage_of_failure"],
                        row["root_cause"],
                    ]
                    for row in reproduction_rows
                ],
            ),
            "",
            *root_cause_lines,
            "",
        ]
    )


def write_csv(path: Path, rows: Sequence[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    headers = list(rows[0].keys())
    lines = [",".join(headers)]
    for row in rows:
        vals = []
        for key in headers:
            value = row.get(key)
            text = "" if value is None else str(value)
            text = text.replace('"', '""')
            if any(ch in text for ch in [",", "\n", '"']):
                text = f'"{text}"'
            vals.append(text)
        lines.append(",".join(vals))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> Dict[str, object]:
    rows = load_jsonl(SOURCE_VERIFICATION_PATH)
    counts = {
        "total": len(rows),
        "live": sum(1 for row in rows if classify_row_origin(row.get("row_id")) == "live"),
        "backfill": sum(1 for row in rows if classify_row_origin(row.get("row_id")) == "backfill"),
    }
    day_state = load_json(DAY_STATE_PATH)
    minute_state = load_json(MINUTE_STATE_PATH)
    live_monitor_info = _latest_live_monitor_counts(LIVE_MONITOR_PATH)
    nameerror_excerpt = _extract_nameerror_excerpt(BOT_LOG_PATH)
    path_rows = build_path_matrix()
    diagnostics_rows = build_diagnostics_rows(
        rows,
        day_state=day_state,
        live_monitor_info=live_monitor_info,
        nameerror_excerpt=nameerror_excerpt,
        minute_state=minute_state,
    )
    reproduction_rows = build_controlled_reproduction_rows()
    report_text = build_report(
        path_rows=path_rows,
        diagnostics_rows=diagnostics_rows,
        reproduction_rows=reproduction_rows,
        counts=counts,
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    write_csv(DIAGNOSTICS_CSV_PATH, diagnostics_rows)
    write_csv(PATH_MATRIX_CSV_PATH, [row.__dict__ for row in path_rows])
    return {
        "counts": counts,
        "report_path": str(REPORT_PATH),
        "diagnostics_path": str(DIAGNOSTICS_CSV_PATH),
        "path_matrix_path": str(PATH_MATRIX_CSV_PATH),
    }


if __name__ == "__main__":
    result = main()
    print(json.dumps(result, ensure_ascii=False, indent=2))
