#!/usr/bin/env python3
"""Read-only source/freshness worklist for strict evidence blockers.

This report narrows the broad source boards to the rows that are already
blocked in the strict evidence-quality board. It does not change source policy,
paper permissions, Telegram, risk, live flags, or trading logic.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EVIDENCE_JSON = ANALYSIS_DIR / "weather_brain_strict_evidence_quality_board.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_source_freshness_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_source_freshness_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_source_freshness_worklist.csv"

CSV_FIELDS = [
    "rank",
    "priority",
    "repair_lane",
    "freshness_state",
    "conflict_state",
    "next_safe_action",
    "unblock_checks",
    "icao",
    "city",
    "local_date",
    "strategy",
    "evidence_status",
    "evidence_gaps",
    "source_status",
    "source_trust",
    "conflict_class",
    "source_flags",
    "issues",
    "freshest_age_min",
    "primary_observed_source",
    "backup_observed_sources",
    "day_max_c",
    "metar_observed_temp_c",
    "pws_observed_temp_c",
    "scanned_strikes",
    "expected_peak_window_local",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def as_float(value: Any) -> float | None:
    if value in (None, "", "n/a", "—"):
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def split_tokens(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        if isinstance(value, list):
            out.update(as_text(item) for item in value if as_text(item))
            continue
        text = as_text(value)
        if not text:
            continue
        out.update(part.strip() for part in text.replace(";", "|").split("|") if part.strip())
    return out


def index_by_icao(source_rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in source_rows:
        icao = as_text(row.get("icao")).upper()
        if icao:
            out[icao] = row
    return out


def freshness_state(age_min: float | None, *, source_flags: set[str], issues: set[str]) -> str:
    if age_min is None:
        return "freshness_missing"
    if age_min > 45 or "obs_signal_stale_over_25m" in source_flags or "obs_signal_stale_over_25m" in issues:
        return "stale_or_too_old"
    if age_min > 20:
        return "borderline_age"
    return "fresh_enough"


def conflict_state(conflict_class: str, source_flags: set[str], issues: set[str]) -> str:
    if conflict_class == "hard_source_conflict" or "source_conflict" in issues:
        return "hard_source_conflict"
    if "nowcast_conflict" in source_flags or "nowcast_conflict_advisory" in issues:
        return "nowcast_conflict_advisory"
    if "consensus_sparse_support" in source_flags:
        return "sparse_consensus_support"
    if conflict_class:
        return conflict_class
    return "no_named_conflict"


def repair_lane(freshness: str, conflict: str, evidence_gaps: set[str]) -> str:
    if freshness == "freshness_missing":
        return "restore_observation_freshness_metadata"
    if conflict in {"hard_source_conflict", "nowcast_conflict_advisory"}:
        return "reconcile_nowcast_vs_observed_trace"
    if "source_warning" in evidence_gaps:
        return "clear_source_warning_before_paper_promotion"
    return "source_watch"


def priority_for(freshness: str, conflict: str, evidence_gaps: set[str]) -> str:
    if freshness == "freshness_missing" and "source_warning" in evidence_gaps:
        return "P1"
    if conflict in {"hard_source_conflict", "nowcast_conflict_advisory"}:
        return "P1"
    if "source_warning" in evidence_gaps:
        return "P2"
    return "P3"


def next_safe_action(lane: str) -> str:
    if lane == "restore_observation_freshness_metadata":
        return "restore freshest observed-source age and current trace before strict paper promotion"
    if lane == "reconcile_nowcast_vs_observed_trace":
        return "compare nowcast with fresh observed heating path before trusting the bucket"
    if lane == "clear_source_warning_before_paper_promotion":
        return "keep review-only until source warning clears on the next strict evidence pass"
    return "keep source under watch; do not change strict gates"


def compact_row(
    evidence: Mapping[str, Any],
    *,
    rank: int,
    conflict_row: Mapping[str, Any] | None,
    reliability_row: Mapping[str, Any] | None,
    response_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    conflict_row = conflict_row or {}
    reliability_row = reliability_row or {}
    response_row = response_row or {}
    source_flags = split_tokens(conflict_row.get("source_flags"), reliability_row.get("source_flags"), response_row.get("source_flags"))
    issues = split_tokens(conflict_row.get("issues"), reliability_row.get("issues"), response_row.get("issues"))
    evidence_gaps = split_tokens(evidence.get("evidence_gaps"))
    age = as_float(
        conflict_row.get("freshest_age_min")
        if conflict_row.get("freshest_age_min") not in (None, "")
        else reliability_row.get("freshest_age_min")
        if reliability_row.get("freshest_age_min") not in (None, "")
        else response_row.get("fastest_obs_age_min")
    )
    conflict_class = as_text(conflict_row.get("conflict_class") or response_row.get("source_conflict_class"))
    fresh = freshness_state(age, source_flags=source_flags, issues=issues)
    conflict = conflict_state(conflict_class, source_flags, issues)
    lane = repair_lane(fresh, conflict, evidence_gaps)

    checks = [
        "fresh observed-source age is present during the entry window",
        "observed trace supports the active bucket instead of only fallback probability",
        "nowcast conflict is absent or explained by observed heating path",
        "strict evidence board no longer reports source_warning for the row",
    ]

    return {
        "rank": rank,
        "priority": priority_for(fresh, conflict, evidence_gaps),
        "repair_lane": lane,
        "freshness_state": fresh,
        "conflict_state": conflict,
        "next_safe_action": next_safe_action(lane),
        "unblock_checks": " | ".join(checks),
        "icao": evidence.get("icao"),
        "city": evidence.get("city") or conflict_row.get("city"),
        "local_date": evidence.get("local_date"),
        "strategy": evidence.get("strategy"),
        "evidence_status": evidence.get("evidence_status"),
        "evidence_gaps": evidence.get("evidence_gaps"),
        "source_status": evidence.get("source_status") or conflict_row.get("status"),
        "source_trust": evidence.get("source_trust"),
        "conflict_class": conflict_class,
        "source_flags": "|".join(sorted(source_flags)),
        "issues": "|".join(sorted(issues)),
        "freshest_age_min": age,
        "primary_observed_source": conflict_row.get("primary_observed_source"),
        "backup_observed_sources": conflict_row.get("backup_observed_sources"),
        "day_max_c": conflict_row.get("day_max_c") or response_row.get("day_max_c"),
        "metar_observed_temp_c": conflict_row.get("metar_observed_temp_c") or response_row.get("metar_observed_temp_c"),
        "pws_observed_temp_c": conflict_row.get("pws_observed_temp_c") or response_row.get("pws_observed_temp_c"),
        "scanned_strikes": conflict_row.get("scanned_strikes"),
        "expected_peak_window_local": conflict_row.get("expected_peak_window_local"),
    }


def build_payload() -> dict[str, Any]:
    evidence_payload = read_json(EVIDENCE_JSON)
    evidence_rows = [
        row
        for row in rows(evidence_payload)
        if "source_warning" in split_tokens(row.get("evidence_gaps"))
        or as_text(row.get("source_status")) == "warning"
    ]
    conflict_by_icao = index_by_icao(rows(read_json(SOURCE_CONFLICT_JSON)))
    reliability_by_icao = index_by_icao(rows(read_json(SOURCE_RELIABILITY_JSON)))
    response_by_icao = index_by_icao(rows(read_json(SOURCE_RESPONSE_JSON)))

    work_rows = []
    for idx, row in enumerate(evidence_rows[:50], start=1):
        icao = as_text(row.get("icao")).upper()
        work_rows.append(
            compact_row(
                row,
                rank=idx,
                conflict_row=conflict_by_icao.get(icao),
                reliability_row=reliability_by_icao.get(icao),
                response_row=response_by_icao.get(icao),
            )
        )

    by_lane = Counter(as_text(row.get("repair_lane")) for row in work_rows)
    by_priority = Counter(as_text(row.get("priority")) for row in work_rows)
    by_freshness = Counter(as_text(row.get("freshness_state")) for row in work_rows)
    by_conflict = Counter(as_text(row.get("conflict_state")) for row in work_rows)
    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_source_freshness_worklist",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "gate_changes": False,
        "source_paths": {
            "evidence": str(EVIDENCE_JSON),
            "source_conflict": str(SOURCE_CONFLICT_JSON),
            "source_reliability": str(SOURCE_RELIABILITY_JSON),
            "source_response": str(SOURCE_RESPONSE_JSON),
        },
        "summary": {
            "evidence_source_generated_at_utc": evidence_payload.get("generated_at_utc"),
            "source_warning_rows": len(work_rows),
            "by_priority": dict(by_priority.most_common()),
            "by_repair_lane": dict(by_lane.most_common()),
            "by_freshness_state": dict(by_freshness.most_common()),
            "by_conflict_state": dict(by_conflict.most_common()),
            "next_action": "repair source freshness/nowcast evidence for these rows before considering strict paper promotion",
        },
        "rows": work_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Source Freshness Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes, no gate changes.",
        "",
        f"- Source warning rows: **{s.get('source_warning_rows')}**",
        f"- Priorities: `{s.get('by_priority')}`",
        f"- Repair lanes: `{s.get('by_repair_lane')}`",
        f"- Freshness: `{s.get('by_freshness_state')}`",
        f"- Conflicts: `{s.get('by_conflict_state')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | Priority | ICAO | Strategy | Lane | Freshness | Conflict | Next action |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {priority} | `{icao}` | {strategy} | {lane} | {fresh} | {conflict} | {action} |".format(
                rank=row.get("rank"),
                priority=row.get("priority"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                lane=row.get("repair_lane"),
                fresh=row.get("freshness_state"),
                conflict=row.get("conflict_state"),
                action=row.get("next_safe_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    s = payload["summary"]
    print(
        "weather_brain_strict_source_freshness_worklist "
        f"rows={s['source_warning_rows']} lanes={s['by_repair_lane']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
