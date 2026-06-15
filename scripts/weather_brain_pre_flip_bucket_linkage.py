"""Bucket-linkage provenance helpers for pre-flip diagnostics.

Pure diagnostic helpers only: they do not change gates, Telegram behavior,
paper permissions, live flags, risk limits, or orders.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


UPPER_NO_DIRECTIONAL_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
UPPER_NO_LINKAGE_GATES = {
    "runner_visible_but_brain_uncertain",
    "primary_visible_but_brain_uncertain",
    "profile_supports_upper_no_caution",
}


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _bucket_int(value: Any) -> int | None:
    parsed = _safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def linkage_strategy_alignment(
    *,
    strategy_rows: Sequence[Mapping[str, Any]],
    primary_bucket: int | None,
    raw_candidate_bucket: int | None,
    local_date: Any,
) -> dict[str, Any]:
    """Pick a strategy row for diagnostics when the strict gate did not align one."""

    rows_ = [row for row in strategy_rows if isinstance(row, Mapping)]
    local_date_str = str(local_date or "").strip()
    if local_date_str:
        current_rows = [
            row
            for row in rows_
            if not str(row.get("local_date") or "").strip()
            or str(row.get("local_date") or "").strip() == local_date_str
        ]
        rows_ = current_rows or rows_

    def score(row: Mapping[str, Any]) -> tuple[int, int, int]:
        return (
            int(row.get("alignment_score") or 0),
            int(row.get("strategy_score") or row.get("decision_score") or 0),
            0 if str(row.get("source_board") or "") == "strategy_decision_board" else -1,
        )

    def is_decision_blocked(row: Mapping[str, Any]) -> bool:
        return str(row.get("strategy_decision") or row.get("decision") or "") in {
            "blocked_by_filter",
            "blocked_by_strategy_rule",
        }

    if raw_candidate_bucket is None and primary_bucket is not None:
        directional_rows = [
            row
            for row in rows_
            if str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
            and str(row.get("side") or "").upper() == "NO"
            and _bucket_int(row.get("strategy_bucket")) is not None
            and _bucket_int(row.get("strategy_bucket")) > primary_bucket
            and str(row.get("weather_brain_gate") or "") in UPPER_NO_LINKAGE_GATES
            and not is_decision_blocked(row)
        ]
        directional_rows.sort(
            key=lambda row: (
                _bucket_int(row.get("strategy_bucket")) - primary_bucket,
                -score(row)[0],
                -score(row)[1],
                score(row)[2],
            )
        )
        if directional_rows:
            return dict(directional_rows[0])

        primary_rows = [
            row
            for row in rows_
            if _bucket_int(row.get("strategy_bucket")) == primary_bucket
            and str(row.get("strategy") or "")
            not in {"thermal_observation", "source_conflict_block"}
        ]
        primary_rows.sort(key=score, reverse=True)
        if primary_rows:
            return dict(primary_rows[0])

        diagnostic_directional_rows = [
            row
            for row in rows_
            if str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
            and str(row.get("side") or "").upper() == "NO"
            and _bucket_int(row.get("strategy_bucket")) is not None
            and not is_decision_blocked(row)
        ]
        diagnostic_directional_rows.sort(
            key=lambda row: (
                abs((_bucket_int(row.get("strategy_bucket")) or primary_bucket) - primary_bucket),
                -score(row)[0],
                -score(row)[1],
                score(row)[2],
            )
        )
        if diagnostic_directional_rows:
            return dict(diagnostic_directional_rows[0])

    if raw_candidate_bucket is not None:
        exact_rows = [
            row
            for row in rows_
            if _bucket_int(row.get("strategy_bucket")) == raw_candidate_bucket
            and not is_decision_blocked(row)
        ]
        exact_rows.sort(key=score, reverse=True)
        if exact_rows:
            return dict(exact_rows[0])

        directional_rows = [
            row
            for row in rows_
            if str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
            and str(row.get("side") or "").upper() == "NO"
            and _bucket_int(row.get("strategy_bucket")) is not None
            and _bucket_int(row.get("strategy_bucket")) > raw_candidate_bucket
            and not is_decision_blocked(row)
        ]
        directional_rows.sort(
            key=lambda row: (
                _bucket_int(row.get("strategy_bucket")) - raw_candidate_bucket,
                -score(row)[0],
                -score(row)[1],
                -score(row)[2],
            )
        )
        if directional_rows:
            return dict(directional_rows[0])

        fallback_rows = [
            row
            for row in rows_
            if _bucket_int(row.get("strategy_bucket")) is not None
            and str(row.get("strategy") or "") not in {"thermal_observation", "source_conflict_block"}
            and not is_decision_blocked(row)
        ]
        fallback_rows.sort(
            key=lambda row: (
                abs((_bucket_int(row.get("strategy_bucket")) or raw_candidate_bucket) - raw_candidate_bucket),
                0
                if (
                    str(row.get("strategy") or "") in UPPER_NO_DIRECTIONAL_STRATEGIES
                    and str(row.get("side") or "").upper() == "NO"
                )
                else 1,
                0 if str(row.get("source_board") or "") == "strategy_decision_board" else 1,
                -score(row)[0],
                -score(row)[1],
            )
        )
        if fallback_rows:
            return dict(fallback_rows[0])

    return {}


def bucket_linkage_detail(
    *,
    status: str,
    primary_bucket: int | None,
    raw_candidate_bucket: int | None,
    strategy_gate: Mapping[str, Any],
    strategy_rows: Sequence[Mapping[str, Any]] | None = None,
    local_date: Any = None,
) -> dict[str, Any]:
    alignment = strategy_gate.get("strategy_alignment")
    alignment = alignment if isinstance(alignment, Mapping) else {}
    if not _bucket_int(alignment.get("strategy_bucket")) and strategy_rows:
        alignment = linkage_strategy_alignment(
            strategy_rows=strategy_rows,
            primary_bucket=primary_bucket,
            raw_candidate_bucket=raw_candidate_bucket,
            local_date=local_date,
        ) or alignment
    strategy_bucket = _bucket_int(alignment.get("strategy_bucket"))
    strategy = str(alignment.get("strategy") or "")
    side = str(alignment.get("side") or "").upper()
    gate = str(alignment.get("weather_brain_gate") or "")
    reasons = [str(item) for item in strategy_gate.get("strategy_core_reasons") or []]

    intentional_directional = (
        raw_candidate_bucket is None
        and strategy_bucket is not None
        and strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
        and side == "NO"
        and any(
            reason.startswith("directional_upper_no_strategy:")
            or reason.startswith("entry_window_upper_no_above_runner:")
            for reason in reasons
        )
        or (
            raw_candidate_bucket is None
            and strategy_bucket is not None
            and primary_bucket is not None
            and strategy_bucket > primary_bucket
            and strategy in UPPER_NO_DIRECTIONAL_STRATEGIES
            and side == "NO"
            and (
                str(strategy_gate.get("strategy_core_gate") or "") in {"strategy_entry_window_watch", "strategy_core_ready"}
                or gate in UPPER_NO_LINKAGE_GATES
            )
        )
    )
    if raw_candidate_bucket is not None:
        candidate_bucket = raw_candidate_bucket
        source = "bucket_hold_primary" if status.startswith("bucket_hold") else "runner_next"
    elif intentional_directional:
        candidate_bucket = strategy_bucket
        source = "directional_strategy_bucket"
    else:
        candidate_bucket = None
        source = "missing_candidate"

    if strategy_bucket is None:
        link_status = "missing_strategy_bucket"
    elif candidate_bucket is not None and candidate_bucket == strategy_bucket:
        link_status = "candidate_aligned"
    elif raw_candidate_bucket is not None and strategy_bucket > raw_candidate_bucket:
        link_status = "strategy_above_candidate"
    elif raw_candidate_bucket is not None:
        link_status = "primary_fallback_mismatch"
    elif primary_bucket is not None and primary_bucket == strategy_bucket:
        link_status = "primary_fallback_aligned"
    elif primary_bucket is not None:
        link_status = "primary_fallback_mismatch"
    else:
        link_status = "missing_candidate"

    return {
        "candidate_next_bucket": candidate_bucket,
        "raw_candidate_next_bucket": raw_candidate_bucket,
        "candidate_bucket_source": source,
        "candidate_bucket_link_status": link_status,
        "strategy_alignment_bucket": strategy_bucket,
    }


def hydrate_strategy_alignment(
    *,
    strategy_gate: Mapping[str, Any],
    inferred_alignment: Mapping[str, Any],
    bucket_linkage: Mapping[str, Any],
) -> dict[str, Any]:
    """Keep strategy-core diagnostics consistent with inferred bucket linkage."""

    alignment = strategy_gate.get("strategy_alignment")
    has_alignment = isinstance(alignment, Mapping) and bool(alignment)
    if has_alignment or not inferred_alignment:
        return dict(strategy_gate)

    candidate_bucket = bucket_linkage.get("candidate_next_bucket")
    strategy_alignment_bucket = bucket_linkage.get("strategy_alignment_bucket")
    if (
        candidate_bucket not in (None, "")
        and strategy_alignment_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_alignment_bucket)
    ):
        return dict(strategy_gate)

    hydrated = dict(strategy_gate)
    hydrated["strategy_alignment"] = {
        "icao": inferred_alignment.get("icao"),
        "source_board": inferred_alignment.get("source_board"),
        "strategy": inferred_alignment.get("strategy"),
        "side": inferred_alignment.get("side"),
        "strategy_bucket": inferred_alignment.get("strategy_bucket"),
        "weather_brain_gate": inferred_alignment.get("weather_brain_gate"),
        "alignment_score": inferred_alignment.get("alignment_score"),
        "alignment_reason": inferred_alignment.get("alignment_reason"),
    }

    blockers = [str(item) for item in strategy_gate.get("strategy_core_blockers") or []]
    if bucket_linkage.get("strategy_alignment_bucket") not in (None, ""):
        blockers = [item for item in blockers if item != "no_strategy_bucket_alignment"]
    hydrated["strategy_core_blockers"] = blockers
    return hydrated
