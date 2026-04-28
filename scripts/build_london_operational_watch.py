from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


from scripts import build_london_truth_path_root_cause as root_cause  # noqa: E402


STATION_ICAO = "EGLC"
GUARD_DEPLOYED_LOCAL_DATE = "2026-04-25"
TARGET_CLEAN_GUARDED_CLOSEOUTS = 7

WATCH_REPORT_PATH = Path("reports/analysis/london_operational_watch.md")
WATCH_MATRIX_PATH = Path("reports/analysis/london_operational_watch.csv")
PROMOTION_GATE_PATH = Path("reports/analysis/london_promotion_gate.md")
ERROR_REGISTER_PATH = Path("reports/analysis/london_error_register.md")


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _safe_float(value: Any) -> float | None:
    text = _clean(value)
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: List[Dict[str, Any]] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def discover_london_dates(root: Path) -> List[str]:
    dates: set[str] = set()
    for row in _read_csv_rows(root / root_cause.DAILY_RECONSTRUCTION_PATH):
        if _clean(row.get("local_date")):
            dates.add(_clean(row.get("local_date")))
    for row in _read_csv_rows(root / root_cause.SETTLEMENT_CROSSCHECK_PATH):
        if _clean(row.get("local_date")):
            dates.add(_clean(row.get("local_date")))
    for row in _load_jsonl(root / root_cause.SOURCE_VERIFICATION_PATH):
        if _clean(row.get("icao")).upper() == STATION_ICAO and _clean(row.get("date_local")):
            dates.add(_clean(row.get("date_local")))
    for row in _load_jsonl(root / root_cause.SOURCE_CLOSEOUT_AUDIT_PATH):
        if _clean(row.get("icao")).upper() == STATION_ICAO and _clean(row.get("date_local")):
            dates.add(_clean(row.get("date_local")))
    return sorted(dates)


def _severity_for_case(row: Dict[str, Any]) -> str:
    classification = _clean(row.get("classification"))
    audit_status = _clean(row.get("closeout_audit_status"))
    if classification == "runtime_closeout_used_reset_day_max":
        return "critical"
    if classification in {"truth_path_loss_without_snapshot_reset", "non_monotonic_day_max_reset_detected"}:
        return "high"
    if audit_status == "blocked_truth_path_loss":
        return "high_guarded"
    if classification == "archive_wu_divergent":
        return "medium"
    return "low"


def _is_clean_case(row: Dict[str, Any]) -> bool:
    return _clean(row.get("classification")) == "no_root_cause_mismatch_detected" and _clean(
        row.get("closeout_audit_status")
    ) in {"", "finalized"}


def _clean_streak(rows: Sequence[Dict[str, Any]], *, after_or_on: str | None = None) -> int:
    streak = 0
    for row in reversed(sorted(rows, key=lambda item: _clean(item.get("local_date")))):
        local_date = _clean(row.get("local_date"))
        if after_or_on and local_date < after_or_on:
            continue
        if not _is_clean_case(row):
            break
        streak += 1
    return streak


def _post_guard_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [row for row in rows if _clean(row.get("local_date")) >= GUARD_DEPLOYED_LOCAL_DATE]


def classify_operational_status(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    risky = [row for row in rows if _severity_for_case(row) in {"critical", "high", "high_guarded"}]
    critical = [row for row in rows if _severity_for_case(row) == "critical"]
    post_guard = _post_guard_rows(rows)
    post_guard_clean = _clean_streak(rows, after_or_on=GUARD_DEPLOYED_LOCAL_DATE)
    any_post_guard_block = any(_clean(row.get("closeout_audit_status")) == "blocked_truth_path_loss" for row in post_guard)
    latest = sorted(rows, key=lambda item: _clean(item.get("local_date")))[-1] if rows else {}

    if any_post_guard_block:
        status = "guard_working_hold"
        recommendation = "hold: guard caught a fresh truth-path loss; inspect before promotion"
    elif len(post_guard) == 0:
        status = "wait_for_guarded_closeouts"
        recommendation = "do not just wait passively: collect fresh guarded closeouts before promotion review"
    elif post_guard_clean >= TARGET_CLEAN_GUARDED_CLOSEOUTS:
        status = "watch_review_candidate"
        recommendation = "eligible for manual WATCH review; still not automatic trading approval"
    else:
        status = "hold_for_clean_streak"
        recommendation = (
            f"need {TARGET_CLEAN_GUARDED_CLOSEOUTS - post_guard_clean} more clean guarded closeout(s) before WATCH review"
        )

    return {
        "status": status,
        "recommendation": recommendation,
        "latest_date": latest.get("local_date", ""),
        "latest_classification": latest.get("classification", ""),
        "latest_runtime_actual_daymax_c": latest.get("runtime_actual_daymax_c", ""),
        "latest_wu_summary_max_c": latest.get("wu_summary_max_c", ""),
        "latest_archive_raw_max_c": latest.get("archive_raw_max_c", ""),
        "total_cases": len(rows),
        "critical_cases": len(critical),
        "risky_cases": len(risky),
        "post_guard_cases": len(post_guard),
        "post_guard_clean_streak": post_guard_clean,
        "target_clean_guarded_closeouts": TARGET_CLEAN_GUARDED_CLOSEOUTS,
    }


def build_watch_rows(root: Path, dates: Iterable[str]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for target_date in sorted(set(dates)):
        case = root_cause.build_case(root, target_date)
        archive = _safe_float(case.get("archive_raw_max_c"))
        wu = _safe_float(case.get("wu_summary_max_c"))
        runtime = _safe_float(case.get("runtime_actual_daymax_c"))
        market_ref = _safe_float(case.get("snapshot_latest_market_reference_max_c"))
        evidence = max([value for value in (archive, wu, market_ref) if value is not None], default=None)
        delta_vs_evidence = "" if evidence is None or runtime is None else f"{evidence - runtime:.1f}"
        case.update(
            {
                "severity": _severity_for_case(case),
                "runtime_delta_vs_best_evidence_c": delta_vs_evidence,
                "guard_generation": "post_guard" if target_date >= GUARD_DEPLOYED_LOCAL_DATE else "pre_guard",
                "promotion_effect": "blocks_promotion"
                if _severity_for_case(case) in {"critical", "high", "high_guarded"}
                else "supports_monitoring",
            }
        )
        rows.append(case)
    return rows


def render_watch_report(rows: Sequence[Dict[str, Any]], status: Dict[str, Any]) -> str:
    lines = [
        "# London Operational Watch",
        "",
        "Scope: `EGLC` London. This is a shadow/audit operator surface; it does not change live truth, alerts, thresholds, or trading routes.",
        "",
        "## Verdict",
        "",
        f"- Current status: `{status['status']}`.",
        f"- Recommendation: {status['recommendation']}.",
        f"- Latest case: `{status['latest_date']}` / `{status['latest_classification']}` / runtime `{status['latest_runtime_actual_daymax_c']}°C`, WU `{status['latest_wu_summary_max_c']}°C`, archive `{status['latest_archive_raw_max_c']}°C`.",
        f"- Critical historical cases: `{status['critical_cases']}`; post-guard clean streak: `{status['post_guard_clean_streak']}/{status['target_clean_guarded_closeouts']}`.",
        "",
        "## What We Still Need To Do",
        "",
        "- Keep London in `shadow / do_not_touch` until fresh guarded closeouts prove the path is stable.",
        "- Treat `2026-04-22` and `2026-04-23` as bad calibration rows unless manually reconciled.",
        "- Watch for `blocked_truth_path_loss`: that is not a new failure to trade, it is the guard protecting the system from writing false truth.",
        "- If the guard blocks again, inspect the snapshot timeline before any promotion discussion.",
        "",
        "## Case Matrix",
        "",
        "| Date | Runtime | WU | Archive | Market ref | Delta vs evidence | Severity | Classification | Promotion effect |",
        "| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['local_date']}` | {row.get('runtime_actual_daymax_c') or 'n/a'} | {row.get('wu_summary_max_c') or 'n/a'} "
            f"| {row.get('archive_raw_max_c') or 'n/a'} | {row.get('snapshot_latest_market_reference_max_c') or 'n/a'} "
            f"| {row.get('runtime_delta_vs_best_evidence_c') or '0.0'} | `{row.get('severity')}` "
            f"| `{row.get('classification')}` | `{row.get('promotion_effect')}` |"
        )
    lines.append("")
    return "\n".join(lines)


def render_promotion_gate(status: Dict[str, Any]) -> str:
    remaining = max(TARGET_CLEAN_GUARDED_CLOSEOUTS - int(status["post_guard_clean_streak"]), 0)
    return "\n".join(
        [
            "# London Promotion Gate",
            "",
            "London is not waiting blindly. It has an explicit route out of `do_not_touch`, but the route is evidence-gated.",
            "",
            "## Gate To WATCH",
            "",
            f"- Need `{TARGET_CLEAN_GUARDED_CLOSEOUTS}` clean post-guard closeouts.",
            f"- Current post-guard clean streak: `{status['post_guard_clean_streak']}`.",
            f"- Remaining clean closeouts needed: `{remaining}`.",
            "- No `blocked_truth_path_loss` in the promotion window.",
            "- No runtime closeout more than `1.0°C` below WU / market reference / archive evidence.",
            "- No non-monotonic `day_max` reset that survives into closeout.",
            "",
            "## Gate To TRADING",
            "",
            "- Out of scope for this cycle.",
            "- Requires separate market timing, alert latency, settlement agreement, and card-confidence review after WATCH is earned.",
            "",
        ]
    )


def render_error_register(rows: Sequence[Dict[str, Any]]) -> str:
    bad_rows = [row for row in rows if row.get("severity") in {"critical", "high", "high_guarded", "medium"}]
    lines = [
        "# London Error Register",
        "",
        "Persistent register for London truth-path issues. Do not use these rows for calibration promotion unless manually reconciled.",
        "",
    ]
    if not bad_rows:
        lines.append("- No material London errors in the selected window.")
        return "\n".join(lines) + "\n"
    for row in bad_rows:
        lines.append(
            f"- `{row['local_date']}`: severity `{row['severity']}`, classification `{row['classification']}`. "
            f"Runtime `{row.get('runtime_actual_daymax_c') or 'n/a'}°C`; WU `{row.get('wu_summary_max_c') or 'n/a'}°C`; "
            f"archive `{row.get('archive_raw_max_c') or 'n/a'}°C`; action `{row.get('action')}`."
        )
    lines.append("")
    return "\n".join(lines)


def build_outputs(root: Path, dates: Sequence[str] | None = None) -> Dict[str, Any]:
    all_dates = list(dates) if dates else discover_london_dates(root)[-14:]
    rows = build_watch_rows(root, all_dates)
    status = classify_operational_status(rows)
    _write_csv_rows(root / WATCH_MATRIX_PATH, rows)
    _write_text(root / WATCH_REPORT_PATH, render_watch_report(rows, status))
    _write_text(root / PROMOTION_GATE_PATH, render_promotion_gate(status))
    _write_text(root / ERROR_REGISTER_PATH, render_error_register(rows))
    return {
        "station": STATION_ICAO,
        "dates": all_dates,
        "status": status,
        "paths": [
            str(root / WATCH_REPORT_PATH),
            str(root / WATCH_MATRIX_PATH),
            str(root / PROMOTION_GATE_PATH),
            str(root / ERROR_REGISTER_PATH),
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build London operational watch artifacts.")
    parser.add_argument("--dates", nargs="*", default=None, help="Local dates to analyze; default: latest 14 known dates.")
    args = parser.parse_args()
    outputs = build_outputs(REPO_ROOT, dates=args.dates)
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
