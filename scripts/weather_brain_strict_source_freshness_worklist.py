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
from core.project_thermal_core import infer_market_unit, market_bucket_for_c  # noqa: E402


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
    "observed_bucket",
    "strategy_bucket",
    "observed_vs_strategy_bucket_delta",
    "observed_trace_state",
    "nowcast_replay_readiness",
    "nowcast_replay_verdict",
    "nowcast_replay_target_bucket",
    "nowcast_replay_next_check",
    "primary_observed_source",
    "backup_observed_sources",
    "actual_bucket_unit",
    "day_max_c",
    "day_max_bucket",
    "day_max_vs_strategy_bucket_delta",
    "day_max_vs_observed_bucket_delta",
    "nowcast_replay_posture",
    "metar_observed_temp_c",
    "wu_observed_temp_c",
    "pws_observed_temp_c",
    "temperature_phase",
    "thermal_movement",
    "warm60_c_h",
    "source_consistency_score",
    "observation_trust_score",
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


def observed_temp_from_key(value: Any) -> float | None:
    text = as_text(value)
    if "|" not in text:
        return None
    return as_float(text.rsplit("|", 1)[-1])


def as_int(value: Any) -> int | None:
    parsed = as_float(value)
    return int(parsed) if parsed is not None else None


def market_unit_for_row(*, icao: str, observed_bucket: int | None, row: Mapping[str, Any]) -> str:
    raw_unit = row.get("actual_bucket_unit") or row.get("unit") or row.get("market_unit") or row.get("bucket_unit")
    unit = str(raw_unit or "").strip().upper()
    if unit:
        return unit
    return str(infer_market_unit(icao, observed_bucket) or "C").upper()


def nearest_market_bucket(value: float | None, unit: str) -> int | None:
    if value is None:
        return None
    return int(market_bucket_for_c(value, unit or "C"))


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


def observed_trace_state(
    *,
    observed_bucket: int | None,
    strategy_bucket: int | None,
    metar_temp: float | None,
    wu_temp: float | None,
    pws_temp: float | None,
    thermal_movement: str,
) -> str:
    if observed_bucket is None:
        return "observed_bucket_missing"
    if strategy_bucket is not None and observed_bucket < strategy_bucket:
        return "observed_bucket_below_strategy_bucket"
    if strategy_bucket is not None and observed_bucket > strategy_bucket:
        return "observed_bucket_above_strategy_bucket"
    if metar_temp is None and wu_temp is None and pws_temp is None:
        return "observed_temperature_trace_missing"
    if thermal_movement in {"fast_warm", "warming"}:
        return "observed_trace_warming"
    if thermal_movement in {"post_peak_or_stalling", "stalling"}:
        return "observed_trace_stalling"
    return "observed_bucket_matches_strategy_bucket"


def nowcast_replay_readiness(*, trace_state: str, conflict: str, source_flags: set[str]) -> str:
    if conflict != "nowcast_conflict_advisory":
        return "no_nowcast_replay_needed"
    if trace_state in {"observed_bucket_missing", "observed_temperature_trace_missing"}:
        return "needs_observed_trace_before_replay"
    if trace_state in {"observed_bucket_below_strategy_bucket", "observed_bucket_above_strategy_bucket"}:
        return "nowcast_replay_blocks_strategy_bucket"
    if "consensus_sparse_support" in source_flags:
        return "needs_consensus_support_before_replay_clear"
    return "ready_for_direct_nowcast_replay"


def nowcast_replay_verdict(
    *,
    replay_readiness: str,
    observed_bucket: int | None,
    strategy_bucket: int | None,
) -> str:
    if replay_readiness == "needs_observed_trace_before_replay":
        return "blocked_missing_observed_trace"
    if replay_readiness == "needs_consensus_support_before_replay_clear":
        return "blocked_sparse_consensus_support"
    if replay_readiness == "nowcast_replay_blocks_strategy_bucket":
        if observed_bucket is not None and strategy_bucket is not None and observed_bucket < strategy_bucket:
            return "observed_trace_blocks_hotter_strategy_bucket"
        if observed_bucket is not None and strategy_bucket is not None and observed_bucket > strategy_bucket:
            return "observed_trace_blocks_cooler_strategy_bucket"
        return "observed_trace_blocks_strategy_bucket"
    if replay_readiness == "ready_for_direct_nowcast_replay":
        return "ready_to_compare_nowcast_with_observed_trace"
    return "no_nowcast_replay_needed"


def nowcast_replay_next_check(verdict: str) -> str:
    if verdict == "observed_trace_blocks_hotter_strategy_bucket":
        return "keep strategy bucket blocked and replay nowcast around the observed lower bucket"
    if verdict == "observed_trace_blocks_cooler_strategy_bucket":
        return "keep strategy bucket blocked and replay nowcast around the observed higher bucket"
    if verdict == "observed_trace_blocks_strategy_bucket":
        return "keep strategy bucket blocked until replay explains the observed trace"
    if verdict == "blocked_missing_observed_trace":
        return "restore observed trace before replay"
    if verdict == "blocked_sparse_consensus_support":
        return "collect stronger consensus support before replay clear"
    if verdict == "ready_to_compare_nowcast_with_observed_trace":
        return "compare nowcast and observed trace before paper review"
    return "no replay action needed"


def nowcast_replay_posture(
    *,
    verdict: str,
    day_max_bucket: int | None,
    observed_bucket: int | None,
    strategy_bucket: int | None,
) -> str:
    if verdict != "observed_trace_blocks_hotter_strategy_bucket":
        return verdict
    if day_max_bucket is None or observed_bucket is None or strategy_bucket is None:
        return "hotter_strategy_blocked_trace_inputs_incomplete"
    if day_max_bucket < 45 and (observed_bucket >= 50 or strategy_bucket >= 50):
        return "hotter_strategy_blocked_by_bucket_scale_mismatch"
    if day_max_bucket < strategy_bucket and observed_bucket < strategy_bucket:
        if day_max_bucket != observed_bucket:
            return "hotter_strategy_blocked_but_observed_bucket_needs_daymax_recheck"
        return "hotter_strategy_blocked_by_daymax_and_observed_trace"
    if observed_bucket < strategy_bucket:
        return "hotter_strategy_blocked_by_observed_bucket_only"
    return "hotter_strategy_replay_watch"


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
    observed_bucket = as_int(response_row.get("actual_bucket") or conflict_row.get("actual_bucket"))
    strategy_bucket = as_int(evidence.get("strategy_bucket"))
    metar_temp = (
        observed_temp_from_key(response_row.get("metar_observation_key"))
        if observed_temp_from_key(response_row.get("metar_observation_key")) is not None
        else as_float(conflict_row.get("metar_observed_temp_c") or response_row.get("metar_observed_temp_c"))
    )
    wu_temp = (
        observed_temp_from_key(response_row.get("wu_observation_key"))
        if observed_temp_from_key(response_row.get("wu_observation_key")) is not None
        else as_float(response_row.get("wu_observed_temp_c"))
    )
    pws_temp = (
        observed_temp_from_key(response_row.get("pws_observation_key"))
        if observed_temp_from_key(response_row.get("pws_observation_key")) is not None
        else as_float(conflict_row.get("pws_observed_temp_c") or response_row.get("pws_observed_temp_c"))
    )
    thermal_movement = as_text(response_row.get("thermal_movement"))
    trace_state = observed_trace_state(
        observed_bucket=observed_bucket,
        strategy_bucket=strategy_bucket,
        metar_temp=metar_temp,
        wu_temp=wu_temp,
        pws_temp=pws_temp,
        thermal_movement=thermal_movement,
    )
    replay_readiness = nowcast_replay_readiness(
        trace_state=trace_state,
        conflict=conflict,
        source_flags=source_flags,
    )
    replay_verdict = nowcast_replay_verdict(
        replay_readiness=replay_readiness,
        observed_bucket=observed_bucket,
        strategy_bucket=strategy_bucket,
    )
    day_max_c = as_float(conflict_row.get("day_max_c") or response_row.get("day_max_c"))
    actual_bucket_unit = market_unit_for_row(
        icao=str(evidence.get("icao") or ""),
        observed_bucket=observed_bucket,
        row={**response_row, **conflict_row},
    )
    day_max_bucket = nearest_market_bucket(day_max_c, actual_bucket_unit)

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
        "observed_bucket": observed_bucket,
        "strategy_bucket": strategy_bucket,
        "observed_vs_strategy_bucket_delta": (
            observed_bucket - strategy_bucket if observed_bucket is not None and strategy_bucket is not None else None
        ),
        "observed_trace_state": trace_state,
        "nowcast_replay_readiness": replay_readiness,
        "nowcast_replay_verdict": replay_verdict,
        "nowcast_replay_target_bucket": observed_bucket if replay_verdict.startswith("observed_trace_blocks_") else None,
        "nowcast_replay_next_check": nowcast_replay_next_check(replay_verdict),
        "primary_observed_source": conflict_row.get("primary_observed_source"),
        "backup_observed_sources": conflict_row.get("backup_observed_sources"),
        "actual_bucket_unit": actual_bucket_unit,
        "day_max_c": day_max_c,
        "day_max_bucket": day_max_bucket,
        "day_max_vs_strategy_bucket_delta": (
            day_max_bucket - strategy_bucket
            if day_max_bucket is not None and strategy_bucket is not None
            else None
        ),
        "day_max_vs_observed_bucket_delta": (
            day_max_bucket - observed_bucket
            if day_max_bucket is not None and observed_bucket is not None
            else None
        ),
        "nowcast_replay_posture": nowcast_replay_posture(
            verdict=replay_verdict,
            day_max_bucket=day_max_bucket,
            observed_bucket=observed_bucket,
            strategy_bucket=strategy_bucket,
        ),
        "metar_observed_temp_c": metar_temp,
        "wu_observed_temp_c": wu_temp,
        "pws_observed_temp_c": pws_temp,
        "temperature_phase": response_row.get("temperature_phase"),
        "thermal_movement": thermal_movement,
        "warm60_c_h": as_float(response_row.get("warm60_c_h")),
        "source_consistency_score": as_float(response_row.get("source_consistency_score")),
        "observation_trust_score": as_float(response_row.get("observation_trust_score")),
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
    by_trace = Counter(as_text(row.get("observed_trace_state")) for row in work_rows)
    by_replay = Counter(as_text(row.get("nowcast_replay_readiness")) for row in work_rows)
    by_replay_verdict = Counter(as_text(row.get("nowcast_replay_verdict")) for row in work_rows)
    by_replay_posture = Counter(as_text(row.get("nowcast_replay_posture")) for row in work_rows)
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
            "by_observed_trace_state": dict(by_trace.most_common()),
            "by_nowcast_replay_readiness": dict(by_replay.most_common()),
            "by_nowcast_replay_verdict": dict(by_replay_verdict.most_common()),
            "by_nowcast_replay_posture": dict(by_replay_posture.most_common()),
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
        f"- Observed trace: `{s.get('by_observed_trace_state')}`",
        f"- Nowcast replay readiness: `{s.get('by_nowcast_replay_readiness')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | Priority | ICAO | Strategy | Lane | Trace | Replay | Next action |",
        "|---:|---|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {priority} | `{icao}` | {strategy} | {lane} | {trace} | {replay} | {action} |".format(
                rank=row.get("rank"),
                priority=row.get("priority"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                lane=row.get("repair_lane"),
                trace=row.get("observed_trace_state"),
                replay=row.get("nowcast_replay_readiness"),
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
