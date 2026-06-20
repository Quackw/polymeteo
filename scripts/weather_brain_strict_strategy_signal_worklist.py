#!/usr/bin/env python3
"""Read-only strategy/pre-signal worklist for strict paper blockers.

This report joins the strict evidence, source, probability, strategy-alignment,
and pre-flip boards to explain why a row wants a bucket that the current weather
brain should not promote yet. It writes diagnostics only and never changes
Telegram, live flags, risk, gates, paper permissions, or order logic.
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
SOURCE_FRESHNESS_JSON = ANALYSIS_DIR / "weather_brain_strict_source_freshness_worklist.json"
PROBABILITY_JSON = ANALYSIS_DIR / "weather_brain_strict_probability_surface_worklist.json"
ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_strategy_signal_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_strategy_signal_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_strategy_signal_worklist.csv"

CSV_FIELDS = [
    "rank",
    "priority",
    "strategy_signal_lane",
    "next_safe_action",
    "unblock_checks",
    "icao",
    "city",
    "local_date",
    "strategy",
    "evidence_status",
    "evidence_gaps",
    "strategy_decision",
    "strategy_decision_reason",
    "strategy_blockers",
    "weather_brain_gate",
    "strategy_bucket",
    "recommended_reanchor_bucket",
    "reanchor_delta_from_strategy",
    "reanchor_basis",
    "reanchor_guardrail",
    "reanchor_confirmation_state",
    "reanchor_next_check",
    "brain_primary_bucket",
    "brain_runner_buckets",
    "brain_bucket_floor",
    "brain_bucket_ceiling",
    "observed_vs_brain_floor_delta",
    "strategy_vs_brain_primary_delta",
    "strategy_vs_brain_floor_delta",
    "bucket_repair_state",
    "brain_band_issue",
    "brain_band_repair_lane",
    "probability_method",
    "herbie_surface_status",
    "best_bucket",
    "actual_bucket_unit",
    "day_max_c",
    "day_max_bucket",
    "day_max_vs_strategy_bucket_delta",
    "day_max_vs_observed_bucket_delta",
    "nowcast_replay_posture",
    "source_flags",
    "source_issues",
    "brain_verdict",
    "observed_bucket",
    "observed_vs_strategy_bucket_delta",
    "observed_trace_state",
    "nowcast_replay_readiness",
    "probability_surface_state",
    "surface_repair_lane",
    "preflip_alert_status",
    "preflip_entry_timing_state",
    "preflip_signal_status",
    "preflip_signal_reasons",
    "preflip_blockers",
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


def as_int(value: Any) -> int | None:
    parsed = as_float(value)
    return int(round(parsed)) if parsed is not None else None


def as_int_list(value: Any) -> list[int]:
    if isinstance(value, list):
        out = []
        for item in value:
            parsed = as_int(item)
            if parsed is not None:
                out.append(parsed)
        return out
    text = as_text(value)
    if not text:
        return []
    out = []
    for part in text.replace("[", "").replace("]", "").replace(",", "|").split("|"):
        parsed = as_int(part.strip())
        if parsed is not None:
            out.append(parsed)
    return out


def split_tokens(*values: Any) -> set[str]:
    out: set[str] = set()
    for value in values:
        if isinstance(value, (list, set, tuple)):
            out.update(as_text(item) for item in value if as_text(item))
            continue
        text = as_text(value)
        if not text:
            continue
        normalized = text.replace(";", "|").replace(",", "|")
        out.update(part.strip() for part in normalized.split("|") if part.strip())
    return out


def row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (as_text(row.get("icao")).upper(), as_text(row.get("local_date")))


def strategy_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (*row_key(row), as_text(row.get("strategy")))


def index_latest(source_rows: Iterable[Mapping[str, Any]], *, by_strategy: bool = False) -> dict[tuple[str, ...], Mapping[str, Any]]:
    out: dict[tuple[str, ...], Mapping[str, Any]] = {}
    for row in source_rows:
        key = strategy_key(row) if by_strategy else row_key(row)
        if key[0] and key[1]:
            out[key] = row
    return out


def signal_status(pre_flip_row: Mapping[str, Any]) -> str:
    value = pre_flip_row.get("signal_state")
    if isinstance(value, Mapping):
        return as_text(value.get("status"))
    return as_text(value)


def signal_reasons(pre_flip_row: Mapping[str, Any]) -> str:
    value = pre_flip_row.get("signal_state")
    if isinstance(value, Mapping):
        return "|".join(sorted(split_tokens(value.get("reasons"))))
    return ""


def compact_tokens(values: Iterable[Any]) -> str:
    return "|".join(sorted(split_tokens(*values)))


def strategy_signal_lane(
    *,
    evidence_gaps: set[str],
    weather_brain_gate: str,
    brain_verdict: str,
    strategy_decision: str,
    observed_delta: int | None,
    observed_trace_state: str,
    replay_readiness: str,
    preflip_status: str,
    strategy_blockers: set[str],
    surface_lane: str,
) -> str:
    if observed_trace_state == "observed_bucket_below_strategy_bucket" or (
        observed_delta is not None and observed_delta < 0
    ):
        return "reselect_strategy_bucket_from_observed_trace"
    if weather_brain_gate == "strategy_contradicts_weather_brain":
        return "block_or_reprice_strategy_bucket_against_weather_brain"
    if "missing_current_pre_helicopter_signal" in strategy_blockers or "missing_current_pre_helicopter_signal" in evidence_gaps:
        return "wait_for_current_pre_helicopter_signal"
    if preflip_status == "cancelled":
        return "discard_cancelled_preflip_shape"
    if weather_brain_gate == "runner_visible_but_brain_uncertain" or brain_verdict == "brain_uncertain":
        return "keep_runner_context_review_only"
    if surface_lane == "observed_trace_blocks_strategy_probability":
        return "keep_probability_blocked_by_observed_trace"
    if strategy_decision in {"lesson_only", "blocked_by_strategy_rule", "watch_only"}:
        return "keep_strategy_non_promotable"
    return "strategy_signal_watch"


def priority_for(lane: str) -> str:
    if lane in {
        "reselect_strategy_bucket_from_observed_trace",
        "block_or_reprice_strategy_bucket_against_weather_brain",
        "wait_for_current_pre_helicopter_signal",
    }:
        return "P1"
    if lane in {"discard_cancelled_preflip_shape", "keep_runner_context_review_only"}:
        return "P2"
    return "P3"


def next_safe_action(lane: str) -> str:
    if lane == "reselect_strategy_bucket_from_observed_trace":
        return "keep strict blocked and rebuild the strategy bucket from the fresh observed trace"
    if lane == "block_or_reprice_strategy_bucket_against_weather_brain":
        return "keep strategy blocked until the bucket agrees with the weather brain"
    if lane == "wait_for_current_pre_helicopter_signal":
        return "wait for a fresh current pre-helicopter signal before paper promotion"
    if lane == "discard_cancelled_preflip_shape":
        return "treat the pre-flip shape as cancelled and keep it out of paper candidacy"
    if lane == "keep_runner_context_review_only":
        return "keep runner context as learning evidence until brain uncertainty clears"
    if lane == "keep_probability_blocked_by_observed_trace":
        return "keep probability repair blocked until observed trace supports the bucket"
    return "keep row diagnostic-only; do not change strict gates"


def unblock_checks(lane: str) -> str:
    common = [
        "brain verdict is no longer uncertain",
        "source warning is clear",
        "probability surface is not fallback-only",
    ]
    if lane == "reselect_strategy_bucket_from_observed_trace":
        common.insert(0, "observed bucket supports the strategy bucket")
    if lane == "wait_for_current_pre_helicopter_signal":
        common.insert(0, "current pre-helicopter signal is active")
    if lane == "discard_cancelled_preflip_shape":
        common.insert(0, "pre-flip signal is active instead of cancelled")
    return " | ".join(common)


def brain_bucket_band(primary_bucket: int | None, runner_buckets: list[int]) -> tuple[int | None, int | None]:
    values = list(runner_buckets)
    if primary_bucket is not None:
        values.append(primary_bucket)
    return (min(values), max(values)) if values else (None, None)


def bucket_repair_state(
    *,
    observed_bucket: int | None,
    strategy_bucket: int | None,
    brain_floor: int | None,
    brain_ceiling: int | None,
) -> str:
    if observed_bucket is None:
        return "observed_bucket_missing"
    if strategy_bucket is None:
        return "strategy_bucket_missing"
    if brain_floor is None or brain_ceiling is None:
        return "weather_brain_bucket_band_missing"
    observed_below = observed_bucket < brain_floor
    observed_above = observed_bucket > brain_ceiling
    strategy_below = strategy_bucket < brain_floor
    strategy_above = strategy_bucket > brain_ceiling
    if observed_below and strategy_above:
        return "observed_below_and_strategy_above_weather_brain_band"
    if observed_below and strategy_below:
        return "observed_and_strategy_below_weather_brain_floor"
    if observed_above and strategy_below:
        return "observed_above_and_strategy_below_weather_brain_band"
    if observed_above and strategy_above:
        return "observed_and_strategy_above_weather_brain_ceiling"
    if observed_below:
        return "observed_below_weather_brain_floor"
    if observed_above:
        return "observed_above_weather_brain_ceiling"
    if strategy_below:
        return "strategy_below_weather_brain_floor"
    if strategy_above:
        return "strategy_above_weather_brain_ceiling"
    return "observed_and_strategy_inside_weather_brain_band"


def brain_band_issue(
    *,
    observed_bucket: int | None,
    brain_floor: int | None,
    probability_method: str,
    herbie_status: str,
    source_flags: set[str],
    source_issues: set[str],
) -> str:
    if observed_bucket is None:
        return "observed_bucket_missing"
    if brain_floor is None:
        return "weather_brain_bucket_band_missing"
    if observed_bucket >= brain_floor:
        return "observed_trace_not_below_brain_floor"
    if probability_method.startswith("fallback_") and herbie_status == "stale_local_date_available":
        return "fallback_stale_probability_band_above_observed_trace"
    if "nowcast_conflict_advisory" in source_issues or "nowcast_conflict" in source_flags:
        return "nowcast_conflict_band_above_observed_trace"
    if source_flags.intersection({"consensus_sparse_support", "stale_metar", "nearby_all_stale", "nearby_partly_stale"}):
        return "low_trust_source_band_above_observed_trace"
    return "brain_band_above_observed_trace"


def brain_band_repair_lane(issue: str) -> str:
    if issue == "fallback_stale_probability_band_above_observed_trace":
        return "refresh_current_probability_surface_then_reanchor_brain_band"
    if issue == "nowcast_conflict_band_above_observed_trace":
        return "replay_nowcast_against_observed_trace_before_band_promotion"
    if issue == "low_trust_source_band_above_observed_trace":
        return "clear_source_trust_before_band_promotion"
    if issue in {"observed_bucket_missing", "weather_brain_bucket_band_missing"}:
        return "restore_required_band_inputs"
    if issue == "observed_trace_not_below_brain_floor":
        return "keep_brain_band_under_watch"
    return "reanchor_brain_band_to_observed_trace"


def recommended_reanchor_bucket(
    *,
    lane: str,
    observed_bucket: int | None,
    strategy_bucket: int | None,
    best_bucket: int | None,
) -> int | None:
    if lane != "reselect_strategy_bucket_from_observed_trace":
        return None
    if observed_bucket is not None:
        return observed_bucket
    if best_bucket is not None and strategy_bucket is not None and best_bucket < strategy_bucket:
        return best_bucket
    return None


def reanchor_basis(*, lane: str, observed_bucket: int | None, best_bucket: int | None) -> str:
    if lane != "reselect_strategy_bucket_from_observed_trace":
        return ""
    if observed_bucket is not None:
        return "fresh_observed_trace_bucket"
    if best_bucket is not None:
        return "probability_surface_best_bucket_fallback"
    return "missing_reanchor_basis"


def reanchor_guardrail(lane: str) -> str:
    if lane == "reselect_strategy_bucket_from_observed_trace":
        return "diagnostic_only_keep_strict_blocked_until_brain_source_probability_confirm"
    if lane == "block_or_reprice_strategy_bucket_against_weather_brain":
        return "diagnostic_only_keep_strict_blocked_until_strategy_and_brain_agree"
    return "diagnostic_only_no_gate_change"


def reanchor_confirmation_state(
    *,
    lane: str,
    observed_bucket: int | None,
    brain_floor: int | None,
    brain_ceiling: int | None,
    band_issue: str,
) -> str:
    if observed_bucket is None:
        return "blocked_missing_observed_bucket"
    if lane != "reselect_strategy_bucket_from_observed_trace":
        return "not_reanchor_lane"
    if band_issue == "nowcast_conflict_band_above_observed_trace":
        return "blocked_by_nowcast_conflict"
    if band_issue == "low_trust_source_band_above_observed_trace":
        return "blocked_by_source_trust"
    if brain_floor is not None and observed_bucket < brain_floor:
        return "blocked_by_brain_band_above_reanchor"
    if brain_ceiling is not None and observed_bucket > brain_ceiling:
        return "blocked_by_brain_band_below_reanchor"
    return "reanchor_bucket_inside_brain_band_watch"


def reanchor_next_check(state: str) -> str:
    if state == "blocked_missing_observed_bucket":
        return "restore observed bucket before reanchor review"
    if state == "blocked_by_nowcast_conflict":
        return "replay nowcast against observed trace before paper review"
    if state == "blocked_by_source_trust":
        return "clear stale/sparse source trust before paper review"
    if state == "blocked_by_brain_band_above_reanchor":
        return "rebuild weather-brain band around observed trace before paper review"
    if state == "blocked_by_brain_band_below_reanchor":
        return "check observed trace overshoot before paper review"
    if state == "reanchor_bucket_inside_brain_band_watch":
        return "watch for brain/source/probability confirmation before paper review"
    return "keep diagnostic-only"


def compact_row(
    evidence: Mapping[str, Any],
    *,
    rank: int,
    source_row: Mapping[str, Any] | None,
    probability_row: Mapping[str, Any] | None,
    alignment_row: Mapping[str, Any] | None,
    pre_flip_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    source_row = source_row or {}
    probability_row = probability_row or {}
    alignment_row = alignment_row or {}
    pre_flip_row = pre_flip_row or {}

    evidence_gaps = split_tokens(evidence.get("evidence_gaps"))
    strategy_blockers = split_tokens(evidence.get("strategy_blockers"), alignment_row.get("strategy_blockers"))
    preflip_blockers = split_tokens(pre_flip_row.get("blockers"))
    source_flags = split_tokens(source_row.get("source_flags"))
    source_issues = split_tokens(source_row.get("issues"))
    observed_delta = as_int(source_row.get("observed_vs_strategy_bucket_delta"))
    observed_trace = as_text(source_row.get("observed_trace_state"))
    weather_brain_gate = as_text(evidence.get("weather_brain_gate") or alignment_row.get("weather_brain_gate"))
    brain_verdict = as_text(evidence.get("brain_verdict") or alignment_row.get("brain_verdict") or pre_flip_row.get("brain_verdict"))
    strategy_decision = as_text(evidence.get("strategy_decision") or alignment_row.get("strategy_decision"))
    strategy_bucket = as_int(evidence.get("strategy_bucket") or alignment_row.get("strategy_bucket"))
    brain_primary_bucket = as_int(evidence.get("brain_primary_bucket") or alignment_row.get("brain_primary_bucket"))
    brain_runner_buckets = as_int_list(evidence.get("brain_runner_buckets") or alignment_row.get("brain_runner_buckets"))
    brain_floor, brain_ceiling = brain_bucket_band(brain_primary_bucket, brain_runner_buckets)
    observed_bucket = as_int(source_row.get("observed_bucket"))
    preflip_status = signal_status(pre_flip_row)
    surface_lane = as_text(probability_row.get("surface_repair_lane"))
    probability_method = as_text(probability_row.get("probability_method"))
    herbie_status = as_text(probability_row.get("herbie_surface_status"))
    best_bucket = as_int(probability_row.get("best_bucket"))
    replay_readiness = as_text(source_row.get("nowcast_replay_readiness"))
    band_issue = brain_band_issue(
        observed_bucket=observed_bucket,
        brain_floor=brain_floor,
        probability_method=probability_method,
        herbie_status=herbie_status,
        source_flags=source_flags,
        source_issues=source_issues,
    )
    lane = strategy_signal_lane(
        evidence_gaps=evidence_gaps,
        weather_brain_gate=weather_brain_gate,
        brain_verdict=brain_verdict,
        strategy_decision=strategy_decision,
        observed_delta=observed_delta,
        observed_trace_state=observed_trace,
        replay_readiness=replay_readiness,
        preflip_status=preflip_status,
        strategy_blockers=strategy_blockers,
        surface_lane=surface_lane,
    )
    reanchor_bucket = recommended_reanchor_bucket(
        lane=lane,
        observed_bucket=observed_bucket,
        strategy_bucket=strategy_bucket,
        best_bucket=best_bucket,
    )
    reanchor_state = reanchor_confirmation_state(
        lane=lane,
        observed_bucket=observed_bucket,
        brain_floor=brain_floor,
        brain_ceiling=brain_ceiling,
        band_issue=band_issue,
    )

    return {
        "rank": rank,
        "priority": priority_for(lane),
        "strategy_signal_lane": lane,
        "next_safe_action": next_safe_action(lane),
        "unblock_checks": unblock_checks(lane),
        "icao": evidence.get("icao"),
        "city": evidence.get("city") or alignment_row.get("city") or pre_flip_row.get("city"),
        "local_date": evidence.get("local_date"),
        "strategy": evidence.get("strategy"),
        "evidence_status": evidence.get("evidence_status"),
        "evidence_gaps": evidence.get("evidence_gaps"),
        "strategy_decision": strategy_decision,
        "strategy_decision_reason": alignment_row.get("strategy_decision_reason"),
        "strategy_blockers": compact_tokens([strategy_blockers]),
        "weather_brain_gate": weather_brain_gate,
        "strategy_bucket": strategy_bucket,
        "recommended_reanchor_bucket": reanchor_bucket,
        "reanchor_delta_from_strategy": (
            None if reanchor_bucket is None or strategy_bucket is None else reanchor_bucket - strategy_bucket
        ),
        "reanchor_basis": reanchor_basis(lane=lane, observed_bucket=observed_bucket, best_bucket=best_bucket),
        "reanchor_guardrail": reanchor_guardrail(lane),
        "reanchor_confirmation_state": reanchor_state,
        "reanchor_next_check": reanchor_next_check(reanchor_state),
        "brain_primary_bucket": brain_primary_bucket,
        "brain_runner_buckets": brain_runner_buckets,
        "brain_bucket_floor": brain_floor,
        "brain_bucket_ceiling": brain_ceiling,
        "observed_vs_brain_floor_delta": (
            None if observed_bucket is None or brain_floor is None else observed_bucket - brain_floor
        ),
        "strategy_vs_brain_primary_delta": (
            None if strategy_bucket is None or brain_primary_bucket is None else strategy_bucket - brain_primary_bucket
        ),
        "strategy_vs_brain_floor_delta": (
            None if strategy_bucket is None or brain_floor is None else strategy_bucket - brain_floor
        ),
        "bucket_repair_state": bucket_repair_state(
            observed_bucket=observed_bucket,
            strategy_bucket=strategy_bucket,
            brain_floor=brain_floor,
            brain_ceiling=brain_ceiling,
        ),
        "brain_band_issue": band_issue,
        "brain_band_repair_lane": brain_band_repair_lane(band_issue),
        "probability_method": probability_method,
        "herbie_surface_status": herbie_status,
        "best_bucket": best_bucket,
        "actual_bucket_unit": source_row.get("actual_bucket_unit"),
        "day_max_c": source_row.get("day_max_c"),
        "day_max_bucket": source_row.get("day_max_bucket"),
        "day_max_vs_strategy_bucket_delta": source_row.get("day_max_vs_strategy_bucket_delta"),
        "day_max_vs_observed_bucket_delta": source_row.get("day_max_vs_observed_bucket_delta"),
        "nowcast_replay_posture": source_row.get("nowcast_replay_posture"),
        "source_flags": compact_tokens(source_flags),
        "source_issues": compact_tokens(source_issues),
        "brain_verdict": brain_verdict,
        "observed_bucket": observed_bucket,
        "observed_vs_strategy_bucket_delta": observed_delta,
        "observed_trace_state": observed_trace,
        "nowcast_replay_readiness": replay_readiness,
        "probability_surface_state": probability_row.get("probability_surface_state"),
        "surface_repair_lane": surface_lane,
        "preflip_alert_status": pre_flip_row.get("alert_status"),
        "preflip_entry_timing_state": pre_flip_row.get("entry_timing_state"),
        "preflip_signal_status": preflip_status,
        "preflip_signal_reasons": signal_reasons(pre_flip_row),
        "preflip_blockers": compact_tokens([preflip_blockers]),
    }


def build_payload() -> dict[str, Any]:
    evidence_payload = read_json(EVIDENCE_JSON)
    source_payload = read_json(SOURCE_FRESHNESS_JSON)
    probability_payload = read_json(PROBABILITY_JSON)
    alignment_payload = read_json(ALIGNMENT_JSON)
    pre_flip_payload = read_json(PRE_FLIP_JSON)

    evidence_rows = [
        row
        for row in rows(evidence_payload)
        if split_tokens(row.get("evidence_gaps")).intersection(
            {
                "brain_uncertain",
                "missing_current_pre_helicopter_signal",
                "strategy_contradicts_weather_brain",
                "strategy_not_selected",
                "runner_visible_but_brain_uncertain",
            }
        )
    ]
    source_by_strategy = index_latest(rows(source_payload), by_strategy=True)
    probability_by_strategy = index_latest(rows(probability_payload), by_strategy=True)
    alignment_by_strategy = index_latest(rows(alignment_payload), by_strategy=True)
    pre_flip_by_key = index_latest(rows(pre_flip_payload))

    work_rows = []
    for idx, row in enumerate(evidence_rows[:50], start=1):
        key = row_key(row)
        skey = strategy_key(row)
        work_rows.append(
            compact_row(
                row,
                rank=idx,
                source_row=source_by_strategy.get(skey),
                probability_row=probability_by_strategy.get(skey),
                alignment_row=alignment_by_strategy.get(skey),
                pre_flip_row=pre_flip_by_key.get(key),
            )
        )

    by_lane = Counter(as_text(row.get("strategy_signal_lane")) for row in work_rows)
    by_priority = Counter(as_text(row.get("priority")) for row in work_rows)
    by_gate = Counter(as_text(row.get("weather_brain_gate")) for row in work_rows)
    by_bucket_repair = Counter(as_text(row.get("bucket_repair_state")) for row in work_rows)
    by_brain_band_issue = Counter(as_text(row.get("brain_band_issue")) for row in work_rows)
    by_brain_band_repair = Counter(as_text(row.get("brain_band_repair_lane")) for row in work_rows)
    by_reanchor_state = Counter(as_text(row.get("reanchor_confirmation_state")) for row in work_rows)
    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_strategy_signal_worklist",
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
            "source_freshness": str(SOURCE_FRESHNESS_JSON),
            "probability_surface": str(PROBABILITY_JSON),
            "strategy_alignment": str(ALIGNMENT_JSON),
            "pre_flip": str(PRE_FLIP_JSON),
        },
        "summary": {
            "evidence_source_generated_at_utc": evidence_payload.get("generated_at_utc"),
            "strategy_signal_rows": len(work_rows),
            "by_priority": dict(by_priority.most_common()),
            "by_strategy_signal_lane": dict(by_lane.most_common()),
            "by_weather_brain_gate": dict(by_gate.most_common()),
            "by_bucket_repair_state": dict(by_bucket_repair.most_common()),
            "by_brain_band_issue": dict(by_brain_band_issue.most_common()),
            "by_brain_band_repair_lane": dict(by_brain_band_repair.most_common()),
            "by_reanchor_confirmation_state": dict(by_reanchor_state.most_common()),
            "next_action": "repair strategy bucket selection and current pre-signal evidence before strict paper promotion",
        },
        "rows": work_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Strategy Signal Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes, no gate changes.",
        "",
        f"- Strategy/signal rows: **{s.get('strategy_signal_rows')}**",
        f"- Priorities: `{s.get('by_priority')}`",
        f"- Lanes: `{s.get('by_strategy_signal_lane')}`",
        f"- Weather-brain gates: `{s.get('by_weather_brain_gate')}`",
        f"- Bucket repair states: `{s.get('by_bucket_repair_state')}`",
        f"- Brain band issues: `{s.get('by_brain_band_issue')}`",
        f"- Brain band repair lanes: `{s.get('by_brain_band_repair_lane')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | Priority | ICAO | Strategy | Lane | Bucket state | Brain-band issue | Gate | Observed delta | Pre-signal | Next action |",
        "|---:|---|---|---|---|---|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {priority} | `{icao}` | {strategy} | {lane} | {bucket_state} | {band_issue} | {gate} | {delta} | {signal} | {action} |".format(
                rank=row.get("rank"),
                priority=row.get("priority"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                lane=row.get("strategy_signal_lane"),
                bucket_state=row.get("bucket_repair_state"),
                band_issue=row.get("brain_band_issue"),
                gate=row.get("weather_brain_gate"),
                delta=row.get("observed_vs_strategy_bucket_delta"),
                signal=row.get("preflip_signal_status"),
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
        "weather_brain_strict_strategy_signal_worklist "
        f"rows={s['strategy_signal_rows']} lanes={s['by_strategy_signal_lane']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
