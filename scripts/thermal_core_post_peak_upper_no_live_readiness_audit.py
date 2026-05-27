#!/usr/bin/env python3
"""Read-only readiness audit for the post-peak upper-bucket NO class.

This report is deliberately not an executor.  It answers the operator question:
"is post_peak_upper_NO mature enough for micro-live review, and what blocks it
right now?"  The live bot still needs its own flags, budgets, corridor gate, and
execution safeguards before any order can happen.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_closeout_monitor.json"
LIVE_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
SOURCE_THERMAL_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
SOURCE_INTEGRITY_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
ACTIVE_WINDOW_JSON = ANALYSIS_DIR / "thermal_core_active_window_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_live_readiness_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_live_readiness_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_live_readiness_audit.csv"

TARGET_LABEL = "post_peak_upper_NO"
TARGET_SOURCE_OPPORTUNITY = "post_peak_upper_NO_candidate"
MIN_CLASS_CLOSED = 8
MIN_CLASS_WIN_RATE = 0.65
MAX_CLASS_PENDING_RATIO = 0.75
MIN_CITY_CLOSED = 2
MIN_CITY_WIN_RATE = 0.65

CRITICAL_SOURCE_MARKERS = (
    "actual_bucket_not_scanned",
    "market_topology_unavailable",
    "source_conflict",
    "weak_source_grade_D_live_block",
    "weak_source_grade_F_live_block",
    "missing_actual_bucket",
)


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload


def rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def pct(value: Optional[float]) -> Optional[float]:
    if value is None:
        return None
    return round(value * 100.0, 1)


def normalize_icao(value: Any) -> str:
    return str(value or "").strip().upper()


def unique_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    out: list[Mapping[str, Any]] = []
    for row in rows:
        key = (
            normalize_icao(row.get("icao")),
            str(row.get("local_date") or ""),
            str(row.get("bucket_c") or row.get("actual_bucket") or ""),
            str(row.get("side") or row.get("shadow_closeout_side") or ""),
            str(row.get("label") or row.get("thermal_core_label") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def class_summary(closeout_rows: Sequence[Mapping[str, Any]], label: str = TARGET_LABEL) -> dict[str, Any]:
    rows = unique_rows([row for row in closeout_rows if row.get("label") == label])
    status_counts = Counter(str(row.get("status") or "unknown") for row in rows)
    outcome_counts = Counter(str(row.get("outcome") or "pending") for row in rows)
    wins = int(status_counts.get("win", 0))
    losses = int(status_counts.get("loss", 0))
    pending = int(status_counts.get("pending_closeout", 0))
    closed = wins + losses
    total = len(rows)
    win_rate = wins / closed if closed else None
    pending_ratio = pending / total if total else None
    if closed >= MIN_CLASS_CLOSED and (win_rate or 0.0) >= MIN_CLASS_WIN_RATE:
        if pending_ratio is not None and pending_ratio > MAX_CLASS_PENDING_RATIO:
            verdict = "shadow_priority_pending_heavy"
        else:
            verdict = "prepare_micro_live_review_not_auto_live"
    elif closed >= 5 and (win_rate or 0.0) >= 0.60:
        verdict = "shadow_priority_collect_more_closeout"
    else:
        verdict = "shadow_only_collect_more_closeout"
    return {
        "label": label,
        "rows": total,
        "closed": closed,
        "wins": wins,
        "losses": losses,
        "pending": pending,
        "win_rate": round(win_rate, 4) if win_rate is not None else None,
        "win_rate_pct": pct(win_rate),
        "pending_ratio": round(pending_ratio, 4) if pending_ratio is not None else None,
        "pending_ratio_pct": pct(pending_ratio),
        "by_status": dict(sorted(status_counts.items())),
        "by_outcome": dict(sorted(outcome_counts.items())),
        "class_verdict": verdict,
    }


def city_closeout_stats(closeout_rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in closeout_rows:
        if row.get("label") != TARGET_LABEL:
            continue
        icao = normalize_icao(row.get("icao"))
        if icao:
            grouped[icao].append(row)
    output: dict[str, dict[str, Any]] = {}
    for icao, rows in grouped.items():
        unique = unique_rows(rows)
        status_counts = Counter(str(row.get("status") or "unknown") for row in unique)
        wins = int(status_counts.get("win", 0))
        losses = int(status_counts.get("loss", 0))
        pending = int(status_counts.get("pending_closeout", 0))
        closed = wins + losses
        win_rate = wins / closed if closed else None
        first = unique[0] if unique else {}
        output[icao] = {
            "icao": icao,
            "city": first.get("city"),
            "closed": closed,
            "wins": wins,
            "losses": losses,
            "pending": pending,
            "rows": len(unique),
            "win_rate": round(win_rate, 4) if win_rate is not None else None,
            "win_rate_pct": pct(win_rate),
        }
    return output


def index_rows(rows: Sequence[Mapping[str, Any]], *, key_name: str = "icao") -> dict[str, Mapping[str, Any]]:
    indexed: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = normalize_icao(row.get(key_name))
        if key:
            indexed[key] = row
    return indexed


def source_blockers(
    source_row: Optional[Mapping[str, Any]],
    integrity_row: Optional[Mapping[str, Any]],
) -> tuple[list[str], list[str]]:
    blockers: list[str] = []
    warnings: list[str] = []
    for prefix, row in (("thermal", source_row), ("integrity", integrity_row)):
        if not isinstance(row, Mapping):
            blockers.append(f"{prefix}_row_missing")
            continue
        if row.get("actual_bucket_scanned") is False:
            blockers.append(f"{prefix}:actual_bucket_not_scanned")
        issues = row.get("issues")
        if isinstance(issues, str):
            issues_iter: Iterable[Any] = [issues]
        elif isinstance(issues, Iterable):
            issues_iter = issues
        else:
            issues_iter = []
        for issue in issues_iter:
            issue_text = str(issue or "")
            # The integrity audit can pack "source_conflict_or_closeout_flag"
            # together with preview notes.  Treat that as a warning here unless
            # the thermal movement layer itself reports a concrete conflict.
            critical_markers = CRITICAL_SOURCE_MARKERS
            if prefix == "integrity":
                critical_markers = tuple(
                    marker for marker in CRITICAL_SOURCE_MARKERS if marker != "source_conflict"
                )
            if any(marker in issue_text for marker in critical_markers):
                blockers.append(f"{prefix}:{issue_text}")
            elif issue_text:
                warnings.append(f"{prefix}:{issue_text}")
    return sorted(set(blockers)), sorted(set(warnings))


def current_corridor_row(rows: Sequence[Mapping[str, Any]], icao: str) -> Optional[Mapping[str, Any]]:
    matches = [
        row
        for row in rows
        if normalize_icao(row.get("icao")) == icao and str(row.get("thermal_core_label") or "") == TARGET_LABEL
    ]
    if not matches:
        return None
    matches.sort(
        key=lambda row: (
            str(row.get("thermal_core_corridor_decision") or ""),
            safe_float(row.get("thermal_core_corridor_score")) or -999.0,
        ),
        reverse=True,
    )
    return matches[0]


def classify_city(
    *,
    class_stats: Mapping[str, Any],
    closeout: Mapping[str, Any],
    source_row: Optional[Mapping[str, Any]],
    integrity_row: Optional[Mapping[str, Any]],
    corridor_row: Optional[Mapping[str, Any]],
) -> tuple[str, str]:
    blockers, _warnings = source_blockers(source_row, integrity_row)
    if blockers:
        return "blocked_source_or_scan", "fix source freshness/topology before any live review"

    corridor_decision = str((corridor_row or {}).get("thermal_core_corridor_decision") or "")
    if corridor_decision == "pass_live_corridor":
        return "current_live_review_candidate", "inspect live quote, size, budget, and manual operator approval"
    if corridor_row is not None:
        return "blocked_current_corridor", "current signal exists but live corridor blocked it"

    opportunity = str((source_row or {}).get("opportunity_class") or "")
    if opportunity == TARGET_SOURCE_OPPORTUNITY:
        return "current_source_candidate_needs_quote_gate", "source sees post-peak NO; wait for quote/corridor confirmation"

    city_closed = int(closeout.get("closed") or 0)
    city_win_rate = safe_float(closeout.get("win_rate")) or 0.0
    class_ready = class_stats.get("class_verdict") in {
        "prepare_micro_live_review_not_auto_live",
        "shadow_priority_pending_heavy",
    }
    if city_closed >= MIN_CITY_CLOSED and city_win_rate >= MIN_CITY_WIN_RATE:
        return "city_micro_review_candidate", "city has enough closed wins; wait for a clean current candidate"
    if class_ready:
        return "class_ready_city_collecting", "class looks promising; collect city-specific closeout"
    return "collect_more_closeout", "not enough closed class evidence yet"


def build_payload(
    *,
    closeout_payload: Mapping[str, Any],
    corridor_payload: Mapping[str, Any],
    source_thermal_payload: Mapping[str, Any],
    source_integrity_payload: Mapping[str, Any],
    active_window_payload: Mapping[str, Any],
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    closeout_rows = rows_from_payload(closeout_payload)
    corridor_rows = rows_from_payload(corridor_payload)
    source_rows = rows_from_payload(source_thermal_payload)
    integrity_rows = rows_from_payload(source_integrity_payload)
    active_rows = rows_from_payload(active_window_payload)

    stats = class_summary(closeout_rows)
    city_stats = city_closeout_stats(closeout_rows)
    source_index = index_rows(source_rows)
    integrity_index = index_rows(integrity_rows)
    active_index = index_rows(active_rows)
    all_icaos = sorted(set(source_index) | set(integrity_index) | set(active_index) | set(city_stats))

    rows: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    current_source_candidates = 0
    current_corridor_candidates = 0
    live_ready_rows = 0
    source_blocked_rows = 0
    for icao in all_icaos:
        source_row = source_index.get(icao)
        integrity_row = integrity_index.get(icao)
        active_row = active_index.get(icao)
        closeout = city_stats.get(icao, {"closed": 0, "wins": 0, "losses": 0, "pending": 0, "rows": 0})
        corridor_row = current_corridor_row(corridor_rows, icao)
        blockers, warnings = source_blockers(source_row, integrity_row)
        status, next_action = classify_city(
            class_stats=stats,
            closeout=closeout,
            source_row=source_row,
            integrity_row=integrity_row,
            corridor_row=corridor_row,
        )
        opportunity = str((source_row or {}).get("opportunity_class") or "")
        if opportunity == TARGET_SOURCE_OPPORTUNITY:
            current_source_candidates += 1
        if corridor_row is not None:
            current_corridor_candidates += 1
        if status == "current_live_review_candidate":
            live_ready_rows += 1
        if status == "blocked_source_or_scan":
            source_blocked_rows += 1
        status_counts[status] += 1
        row = {
            "icao": icao,
            "city": (source_row or integrity_row or active_row or closeout).get("city"),
            "readiness_status": status,
            "next_action": next_action,
            "source_blockers": blockers,
            "source_warnings": warnings,
            "source_opportunity_class": opportunity or None,
            "actual_bucket_scanned": (source_row or integrity_row or {}).get("actual_bucket_scanned"),
            "actual_bucket": (source_row or {}).get("actual_bucket") or (integrity_row or {}).get("actual_bucket"),
            "day_max_c": (source_row or integrity_row or {}).get("day_max_c"),
            "metar_age_min": (source_row or integrity_row or {}).get("metar_age_min"),
            "fastest_obs_age_min": (integrity_row or {}).get("fastest_obs_age_min"),
            "source_grade": (source_row or {}).get("source_grade"),
            "source_integrity_status": (integrity_row or {}).get("status"),
            "active_warm_window_local": (active_row or {}).get("active_warm_window_local"),
            "post_peak_review_window_local": (active_row or {}).get("best_post_peak_no_checkpoint")
            or (source_row or {}).get("thermal_core_post_peak_review_window_local"),
            "active_window_confidence": (active_row or {}).get("confidence"),
            "city_closed": closeout.get("closed", 0),
            "city_wins": closeout.get("wins", 0),
            "city_losses": closeout.get("losses", 0),
            "city_pending": closeout.get("pending", 0),
            "city_win_rate_pct": closeout.get("win_rate_pct"),
            "current_corridor_decision": (corridor_row or {}).get("thermal_core_corridor_decision"),
            "current_corridor_permission": (corridor_row or {}).get("thermal_core_corridor_permission"),
            "current_corridor_price": (corridor_row or {}).get("thermal_core_corridor_price"),
            "current_corridor_score": (corridor_row or {}).get("thermal_core_corridor_score"),
            "current_corridor_blockers": (corridor_row or {}).get("thermal_core_corridor_blockers"),
            "current_corridor_warnings": (corridor_row or {}).get("thermal_core_corridor_warnings"),
        }
        rows.append(row)

    rows.sort(
        key=lambda row: (
            {
                "current_live_review_candidate": 0,
                "current_source_candidate_needs_quote_gate": 1,
                "city_micro_review_candidate": 2,
                "blocked_current_corridor": 3,
                "class_ready_city_collecting": 4,
                "blocked_source_or_scan": 5,
                "collect_more_closeout": 6,
            }.get(str(row.get("readiness_status")), 99),
            normalize_icao(row.get("icao")),
        )
    )
    summary = {
        **stats,
        "cities": len(rows),
        "readiness_counts": dict(sorted(status_counts.items())),
        "current_source_candidates": current_source_candidates,
        "current_corridor_candidates": current_corridor_candidates,
        "live_ready_rows": live_ready_rows,
        "source_blocked_rows": source_blocked_rows,
        "operator_verdict": operator_verdict(stats, live_ready_rows, source_blocked_rows),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_post_peak_upper_no_live_readiness_audit_read_only",
        "target_label": TARGET_LABEL,
        "source_paths": {
            "thermal_core_closeout_monitor": str(CLOSEOUT_JSON),
            "thermal_core_live_corridor": str(LIVE_CORRIDOR_JSON),
            "source_thermal_movement_audit": str(SOURCE_THERMAL_JSON),
            "source_response_integrity_audit": str(SOURCE_INTEGRITY_JSON),
            "thermal_core_active_window_audit": str(ACTIVE_WINDOW_JSON),
        },
        "policy": {
            "min_class_closed": MIN_CLASS_CLOSED,
            "min_class_win_rate": MIN_CLASS_WIN_RATE,
            "max_class_pending_ratio": MAX_CLASS_PENDING_RATIO,
            "min_city_closed": MIN_CITY_CLOSED,
            "min_city_win_rate": MIN_CITY_WIN_RATE,
        },
        "summary": summary,
        "rows": rows,
    }


def operator_verdict(class_stats: Mapping[str, Any], live_ready_rows: int, source_blocked_rows: int) -> str:
    class_verdict = str(class_stats.get("class_verdict") or "")
    if live_ready_rows > 0:
        return "ready_for_manual_micro_live_review"
    if class_verdict == "prepare_micro_live_review_not_auto_live":
        return "class_ready_waiting_for_clean_current_signal"
    if class_verdict == "shadow_priority_pending_heavy":
        return "class_promising_but_pending_heavy"
    if source_blocked_rows:
        return "fix_source_blockers_before_live_review"
    return "shadow_only_collect_more_evidence"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal-Core Post-Peak Upper NO Live Readiness Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: this report does not place orders and does not change live flags.",
        "",
        "## Class Summary",
        "",
        f"- Label: `{payload.get('target_label')}`",
        f"- Verdict: **{summary.get('operator_verdict')}**",
        f"- Class gate: `{summary.get('class_verdict')}`",
        f"- Closed: **{summary.get('closed')}** = {summary.get('wins')} win / {summary.get('losses')} loss",
        f"- Win rate: **{summary.get('win_rate_pct')}%**",
        f"- Pending: **{summary.get('pending')}** ({summary.get('pending_ratio_pct')}%)",
        f"- Current source candidates: **{summary.get('current_source_candidates')}**",
        f"- Current corridor candidates: **{summary.get('current_corridor_candidates')}**",
        f"- Live-ready rows: **{summary.get('live_ready_rows')}**",
        "",
        "## Readiness Counts",
        "",
    ]
    for status, count in (summary.get("readiness_counts") or {}).items():
        lines.append(f"- `{status}`: **{count}**")
    lines.extend(
        [
            "",
            "## City Rows",
            "",
            "| City | ICAO | Status | Closed | W/L/P | Current | Blockers | Next action |",
            "|---|---|---|---:|---|---|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in (row.get("source_blockers") or [])) or "—"
        current = row.get("current_corridor_decision") or row.get("source_opportunity_class") or "—"
        lines.append(
            "| "
            f"{row.get('city') or row.get('icao')} | "
            f"`{row.get('icao')}` | "
            f"`{row.get('readiness_status')}` | "
            f"{row.get('city_closed')} | "
            f"{row.get('city_wins')}/{row.get('city_losses')}/{row.get('city_pending')} | "
            f"`{current}` | "
            f"{blockers} | "
            f"{row.get('next_action')} |"
        )
    lines.append("")
    return "\n".join(lines)


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    fieldnames = [
        "icao",
        "city",
        "readiness_status",
        "next_action",
        "source_opportunity_class",
        "actual_bucket_scanned",
        "actual_bucket",
        "day_max_c",
        "metar_age_min",
        "fastest_obs_age_min",
        "source_grade",
        "source_integrity_status",
        "active_warm_window_local",
        "post_peak_review_window_local",
        "active_window_confidence",
        "city_closed",
        "city_wins",
        "city_losses",
        "city_pending",
        "city_win_rate_pct",
        "current_corridor_decision",
        "current_corridor_permission",
        "current_corridor_price",
        "current_corridor_score",
        "source_blockers",
        "source_warnings",
        "current_corridor_blockers",
        "current_corridor_warnings",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(row.get(key), ensure_ascii=False)
                    if isinstance(row.get(key), (list, dict))
                    else row.get(key)
                    for key in fieldnames
                }
            )


def run_thermal_core_post_peak_upper_no_live_readiness_audit(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    live_corridor_json: Path = LIVE_CORRIDOR_JSON,
    source_thermal_json: Path = SOURCE_THERMAL_JSON,
    source_integrity_json: Path = SOURCE_INTEGRITY_JSON,
    active_window_json: Path = ACTIVE_WINDOW_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        closeout_payload=read_json(closeout_json, {}),
        corridor_payload=read_json(live_corridor_json, {}),
        source_thermal_payload=read_json(source_thermal_json, {}),
        source_integrity_payload=read_json(source_integrity_json, {}),
        active_window_payload=read_json(active_window_json, {}),
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_thermal_core_post_peak_upper_no_live_readiness_audit()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_post_peak_upper_no_live_readiness_audit "
        f"verdict={summary.get('operator_verdict')} "
        f"closed={summary.get('closed')} "
        f"wins={summary.get('wins')} "
        f"losses={summary.get('losses')} "
        f"pending={summary.get('pending')} "
        f"live_ready={summary.get('live_ready_rows')} "
        f"source_candidates={summary.get('current_source_candidates')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
