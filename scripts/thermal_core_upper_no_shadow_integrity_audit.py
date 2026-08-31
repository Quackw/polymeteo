#!/usr/bin/env python3
"""Integrity audit for upper-bucket NO early shadow rows.

Read-only. This report separates the stored shadow scoreboard from stricter
"ecological" subsets that require timely exits and fresh enough quote evidence.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import local_dt  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_shadow_integrity_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_shadow_integrity_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_shadow_integrity_audit.csv"

CURRENT_MICRO_LIVE_CAP = 0.08
FRESH_QUOTE_MAX_AGE_MIN = 120.0
WARN_QUOTE_MAX_AGE_MIN = 30.0
TARGET_STOP_STATUSES = {"target_hit", "stop_hit"}
POST_PEAK_MIN_LOCAL_HOUR = 12.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def row_id(row: Mapping[str, Any]) -> str:
    return str(
        row.get("order_key")
        or "|".join(
            str(row.get(key) or "")
            for key in ("timestamp_utc", "icao", "thermal_core_label", "side", "entry_price")
        )
    )


def row_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def row_pnl(row: Mapping[str, Any]) -> float:
    return safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0


def row_win(row: Mapping[str, Any]) -> Optional[bool]:
    if not row.get("is_closed"):
        return None
    return row_pnl(row) > 0


def is_after_deadline(row: Mapping[str, Any]) -> bool:
    status = str(row.get("exit_status") or "")
    if status not in TARGET_STOP_STATUSES:
        return False
    exit_dt = parse_dt(row.get("exit_timestamp_utc"))
    deadline_dt = parse_dt(row.get("deadline_utc"))
    return bool(exit_dt and deadline_dt and exit_dt > deadline_dt)


def entry_local_hour(row: Mapping[str, Any]) -> Optional[float]:
    entry_dt = parse_dt(row.get("timestamp_utc"))
    if not entry_dt:
        return None
    local = local_dt(row.get("icao"), entry_dt)
    return local.hour + local.minute / 60.0 + local.second / 3600.0


def is_post_peak_too_early(row: Mapping[str, Any]) -> bool:
    if str(row.get("thermal_core_label") or "") != "post_peak_upper_NO":
        return False
    hour = entry_local_hour(row)
    return bool(hour is not None and hour < POST_PEAK_MIN_LOCAL_HOUR)


def issue_rows(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    order_counts = Counter(row_id(row) for row in rows)
    issues: list[Dict[str, Any]] = []
    for row in rows:
        key = row_id(row)
        status = str(row.get("exit_status") or "unknown")
        age = safe_float(row.get("quote_snapshot_age_min"))
        sequence_count = safe_float(row.get("quote_sequence_count"), 0.0) or 0.0
        exit_dt = parse_dt(row.get("exit_timestamp_utc"))
        entry_dt = parse_dt(row.get("timestamp_utc"))
        deadline_dt = parse_dt(row.get("deadline_utc"))
        pnl = row_pnl(row)

        row_issues: list[str] = []
        if order_counts[key] > 1:
            row_issues.append("duplicate_order_key")
        if row.get("quote_found") is not True:
            row_issues.append("quote_not_found")
        if sequence_count <= 0:
            row_issues.append("quote_sequence_empty")
        if age is None:
            row_issues.append("quote_age_missing")
        elif age > FRESH_QUOTE_MAX_AGE_MIN:
            row_issues.append("quote_age_over_120m")
        elif age > WARN_QUOTE_MAX_AGE_MIN:
            row_issues.append("quote_age_over_30m")
        if row.get("is_closed") and not exit_dt:
            row_issues.append("closed_missing_exit_timestamp")
        if exit_dt and entry_dt and exit_dt < entry_dt:
            row_issues.append("exit_before_entry")
        if status in TARGET_STOP_STATUSES and exit_dt and deadline_dt and exit_dt > deadline_dt:
            row_issues.append("target_or_stop_after_deadline")
        if is_post_peak_too_early(row):
            row_issues.append("post_peak_upper_no_entry_too_early_local")
        if status == "stop_hit" and pnl > 0:
            row_issues.append("stop_hit_positive_pnl")
        if status == "target_hit" and pnl <= 0:
            row_issues.append("target_hit_nonpositive_pnl")

        if row_issues:
            issues.append(
                {
                    "order_key": key,
                    "icao": row.get("icao"),
                    "city": row.get("city"),
                    "local_date": row.get("local_date"),
                    "label": row.get("thermal_core_label"),
                    "entry_price": row_price(row),
                    "exit_status": status,
                    "exit_timestamp_utc": row.get("exit_timestamp_utc"),
                    "deadline_utc": row.get("deadline_utc"),
                    "quote_snapshot_age_min": age,
                    "entry_local_hour": entry_local_hour(row),
                    "paper_pnl_usd": pnl,
                    "issues": row_issues,
                }
            )
    return issues


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if row_win(row) is True]
    losses = [row for row in closed if row_win(row) is False]
    pending = [row for row in rows if not row.get("is_closed")]
    by_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_label = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    by_icao = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    return {
        "rows": len(rows),
        "closed": len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": len(pending),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(row_pnl(row) for row in closed), 4),
        "by_exit_status": dict(sorted(by_status.items())),
        "by_label": dict(sorted(by_label.items())),
        "by_icao": dict(sorted(by_icao.items())),
    }


def summarize_by_issue(issues: Sequence[Mapping[str, Any]]) -> Dict[str, int]:
    counter: Counter[str] = Counter()
    for issue in issues:
        for code in issue.get("issues") or []:
            counter[str(code)] += 1
    return dict(sorted(counter.items()))


def strict_rows(rows: Sequence[Mapping[str, Any]], *, require_fresh: bool = False) -> list[Mapping[str, Any]]:
    kept: list[Mapping[str, Any]] = []
    for row in rows:
        if is_after_deadline(row):
            continue
        if is_post_peak_too_early(row):
            continue
        if str(row.get("exit_status") or "") == "stop_hit" and row_pnl(row) > 0:
            continue
        if require_fresh:
            age = safe_float(row.get("quote_snapshot_age_min"))
            if age is None or age > FRESH_QUOTE_MAX_AGE_MIN:
                continue
        kept.append(row)
    return kept


def cap_rows(rows: Sequence[Mapping[str, Any]], cap: float = CURRENT_MICRO_LIVE_CAP) -> list[Mapping[str, Any]]:
    return [row for row in rows if (row_price(row) is not None and (row_price(row) or 0.0) <= cap)]


def representative_issues(issues: Sequence[Mapping[str, Any]], limit: int = 12) -> list[Mapping[str, Any]]:
    severity = {
        "duplicate_order_key": 0,
        "target_or_stop_after_deadline": 1,
        "stop_hit_positive_pnl": 2,
        "quote_age_over_120m": 3,
        "quote_age_over_30m": 4,
    }

    def score(issue: Mapping[str, Any]) -> tuple[int, str]:
        codes = [str(code) for code in issue.get("issues") or []]
        best = min((severity.get(code, 9) for code in codes), default=9)
        return best, str(issue.get("order_key") or "")

    return sorted(issues, key=score)[:limit]


def build_payload(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_monitor_json, {})
    source_rows = payload_rows(exit_payload if isinstance(exit_payload, Mapping) else {})
    issues = issue_rows(source_rows)
    deadline_rows = strict_rows(source_rows, require_fresh=False)
    ecological_rows = strict_rows(source_rows, require_fresh=True)
    cap_raw_rows = cap_rows(source_rows)
    cap_deadline_rows = cap_rows(deadline_rows)
    cap_ecological_rows = cap_rows(ecological_rows)

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_shadow_integrity_audit",
        "read_only": True,
        "real_money_enabled": False,
        "source_paths": {"upper_no_early_exit_monitor": str(exit_monitor_json)},
        "input_summary": exit_payload.get("summary") if isinstance(exit_payload, Mapping) else {},
        "quality_policy": {
            "current_micro_live_cap": CURRENT_MICRO_LIVE_CAP,
            "fresh_quote_max_age_min": FRESH_QUOTE_MAX_AGE_MIN,
            "warn_quote_max_age_min": WARN_QUOTE_MAX_AGE_MIN,
            "deadline_rule": "target/stop exits after deadline are excluded from strict subsets",
            "positive_stop_rule": "stop_hit with positive PnL is treated as an exit-classification artifact",
            "post_peak_local_time_rule": (
                f"post_peak_upper_NO entries before local hour {POST_PEAK_MIN_LOCAL_HOUR:g} "
                "are excluded from strict subsets"
            ),
        },
        "raw_shadow_summary": summarize(source_rows),
        "deadline_strict_summary": summarize(deadline_rows),
        "ecological_strict_fresh_summary": summarize(ecological_rows),
        "cap_0_08_raw_summary": summarize(cap_raw_rows),
        "cap_0_08_deadline_strict_summary": summarize(cap_deadline_rows),
        "cap_0_08_ecological_strict_fresh_summary": summarize(cap_ecological_rows),
        "issue_summary": summarize_by_issue(issues),
        "issue_rows": issues,
        "representative_issue_rows": representative_issues(issues),
        "verdict": {
            "raw_42_2_is_stored_not_duplicate_artifact": not any(
                "duplicate_order_key" in (issue.get("issues") or []) for issue in issues
            ),
            "raw_42_2_is_fully_ecological": False if issues else True,
            "main_risk": "late target/stop exits and stale quote snapshots inflate the raw scoreboard",
            "micro_live_cap_0_08_still_clean_under_strict_fresh_subset": (
                summarize(cap_ecological_rows).get("losses_or_flat") == 0
                and summarize(cap_ecological_rows).get("rows", 0) > 0
            ),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    raw = payload.get("raw_shadow_summary") if isinstance(payload.get("raw_shadow_summary"), Mapping) else {}
    deadline = (
        payload.get("deadline_strict_summary")
        if isinstance(payload.get("deadline_strict_summary"), Mapping)
        else {}
    )
    eco = (
        payload.get("ecological_strict_fresh_summary")
        if isinstance(payload.get("ecological_strict_fresh_summary"), Mapping)
        else {}
    )
    cap_raw = (
        payload.get("cap_0_08_raw_summary")
        if isinstance(payload.get("cap_0_08_raw_summary"), Mapping)
        else {}
    )
    cap_deadline = (
        payload.get("cap_0_08_deadline_strict_summary")
        if isinstance(payload.get("cap_0_08_deadline_strict_summary"), Mapping)
        else {}
    )
    cap_eco = (
        payload.get("cap_0_08_ecological_strict_fresh_summary")
        if isinstance(payload.get("cap_0_08_ecological_strict_fresh_summary"), Mapping)
        else {}
    )
    issues = payload.get("issue_summary") if isinstance(payload.get("issue_summary"), Mapping) else {}
    representatives = payload.get("representative_issue_rows")
    reps = representatives if isinstance(representatives, list) else []

    def line(label: str, summary: Mapping[str, Any]) -> str:
        return (
            f"| {label} | {summary.get('rows')} | {summary.get('wins')} | "
            f"{summary.get('losses_or_flat')} | {summary.get('pending')} | "
            f"{summary.get('win_rate_closed')} | {summary.get('paper_pnl_usd')} |"
        )

    lines = [
        "# Upper NO Shadow Integrity Audit",
        "",
        "Read-only audit. Real-money flags stay off.",
        "",
        "## Scoreboards",
        "",
        "| subset | rows | wins | losses/flat | pending | win rate | paper pnl |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        line("raw shadow", raw),
        line("deadline strict", deadline),
        line("deadline strict + quote age <= 120m", eco),
        line("cap 0.08 raw", cap_raw),
        line("cap 0.08 deadline strict", cap_deadline),
        line("cap 0.08 strict + quote age <= 120m", cap_eco),
        "",
        "## Issue Summary",
        "",
    ]
    if issues:
        lines.extend(f"- {key}: {value}" for key, value in issues.items())
    else:
        lines.append("- no integrity issues detected")
    lines.extend(["", "## Representative Rows", ""])
    if reps:
        lines.append("| icao | label | entry | status | pnl | quote age min | issues |")
        lines.append("| --- | --- | ---: | --- | ---: | ---: | --- |")
        for row in reps:
            lines.append(
                f"| {row.get('icao')} | {row.get('label')} | {row.get('entry_price')} | "
                f"{row.get('exit_status')} | {row.get('paper_pnl_usd')} | "
                f"{row.get('quote_snapshot_age_min')} | {', '.join(row.get('issues') or [])} |"
            )
    else:
        lines.append("- none")
    verdict = payload.get("verdict") if isinstance(payload.get("verdict"), Mapping) else {}
    lines.extend(
        [
            "",
            "## Verdict",
            "",
            f"- raw_42_2_is_stored_not_duplicate_artifact: {verdict.get('raw_42_2_is_stored_not_duplicate_artifact')}",
            f"- raw_42_2_is_fully_ecological: {verdict.get('raw_42_2_is_fully_ecological')}",
            f"- main_risk: {verdict.get('main_risk')}",
            f"- cap_0_08_strict_fresh_clean: {verdict.get('micro_live_cap_0_08_still_clean_under_strict_fresh_subset')}",
        ]
    )
    return "\n".join(lines) + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "order_key",
        "icao",
        "city",
        "local_date",
        "label",
        "entry_price",
        "exit_status",
        "exit_timestamp_utc",
        "deadline_utc",
        "quote_snapshot_age_min",
        "paper_pnl_usd",
        "issues",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["issues"] = ",".join(str(code) for code in row.get("issues") or [])
            writer.writerow(output)


def run_thermal_core_upper_no_shadow_integrity_audit(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_monitor_json=exit_monitor_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    issue_rows_value = payload.get("issue_rows")
    write_csv(output_csv, issue_rows_value if isinstance(issue_rows_value, list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_shadow_integrity_audit()
    raw = payload["raw_shadow_summary"]
    eco = payload["cap_0_08_ecological_strict_fresh_summary"]
    print(
        "thermal_core_upper_no_shadow_integrity_audit "
        f"raw={raw['wins']}/{raw['losses_or_flat']} "
        f"cap0.08_strict_fresh={eco['wins']}/{eco['losses_or_flat']} "
        f"issues={len(payload['issue_rows'])} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
