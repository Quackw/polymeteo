"""Strict flow repair worklist helpers.

Pure helpers extracted from the strict paper signal board. They turn
already-built diagnostic rows into an operator worklist only; they do not
change paper permissions, Telegram readiness, live gates, or source policy.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Mapping

from scripts.weather_brain_strict_repair_classes import (
    NON_ACTIONABLE_CITY_QUARANTINE,
    NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
    NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
    NON_ACTIONABLE_REPAIR_FOCUS_DECISION,
    NON_ACTIONABLE_RESEARCH_STRATEGY,
    NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
)


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def sample_icaos(
    rows_: list[Mapping[str, Any]],
    *,
    limit: int = 8,
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for row in rows_:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in seen:
            continue
        seen.add(icao)
        out.append(icao)
        if len(out) >= limit:
            break
    return out


def bucket_repair_context(row: Mapping[str, Any]) -> dict[str, Any]:
    """Return operator-only bucket alignment context for repair boards."""

    strategy_bucket = row.get("price_context_strategy_alignment_bucket")
    if strategy_bucket in (None, ""):
        strategy_bucket = row.get("strategy_bucket")
    candidate_bucket = row.get("price_context_candidate_bucket")
    if candidate_bucket in (None, ""):
        candidate_bucket = row.get("preflip_candidate_next_bucket")
    primary_bucket = row.get("price_context_primary_bucket")
    if primary_bucket in (None, ""):
        primary_bucket = row.get("preflip_primary_bucket")

    context: dict[str, Any] = {}
    for key, value in {
        "icao": str(row.get("icao") or "").strip().upper(),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": strategy_bucket,
        "candidate_bucket": candidate_bucket,
        "primary_bucket": primary_bucket,
        "bucket_delta": row.get("price_context_bucket_delta"),
        "primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
        "candidate_bucket_link_status": row.get("price_context_candidate_bucket_link_status"),
        "market_status": row.get("price_context_market_status"),
        "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
        "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
    }.items():
        if value not in (None, "", [], {}):
            context[key] = value

    if strategy_bucket not in (None, "") and candidate_bucket not in (None, ""):
        context["bucket_path"] = f"{strategy_bucket}->{candidate_bucket}"
    return context


def repair_worklist_item(
    *,
    priority: str,
    repair_class: str,
    rows_count: int,
    affected_icaos: list[str],
    gap: str,
    meaning: str,
    next_action: str,
    bucket_contexts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    item = {
        "priority": priority,
        "repair_class": repair_class,
        "rows": rows_count,
        "affected_icaos": affected_icaos,
        "gap": gap,
        "meaning": meaning,
        "next_action": next_action,
        "tg_policy": "keep_suppressed_until_clean_strict_candidate",
    }
    if bucket_contexts:
        item["bucket_contexts"] = bucket_contexts
    return item


def active_effective_flow_repair_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    effective = str(row.get("effective_flow_blocker_class") or "unknown").strip() or "unknown"
    timing_failure_class = str(row.get("timing_allowed_failure_class") or "").strip()
    timing_core_repair_class = str(row.get("timing_allowed_core_repair_class") or "").strip()
    timing_next_repair = str(row.get("timing_allowed_next_repair") or "").strip()
    bucket_context = bucket_repair_context(row)

    if effective in {"brain", "bucket_alignment", "core_market"} and (
        timing_failure_class == "candidate_bucket_mismatch"
        or timing_core_repair_class == "repair_bucket_alignment_before_core_confirmation"
    ):
        primary_delta = _safe_float(row.get("price_context_primary_bucket_delta"))
        candidate_delta = _safe_float(row.get("price_context_bucket_delta"))
        if primary_delta == 0 and candidate_delta not in {None, 0}:
            return {
                "priority": "P1",
                "repair_class": "candidate_bucket_mismatch_current",
                "gap": "candidate_bucket_mismatch_current",
                "meaning": "This current strict row already matches the primary bucket, but the runner/current candidate differs; resolve primary-vs-runner candidate selection before core-market confirmation can matter.",
                "next_action": "resolve primary-vs-runner candidate selection before strict review; strategy already matches primary bucket, but current runner candidate differs",
                "bucket_context": bucket_context,
            }
        return {
            "priority": "P1",
            "repair_class": "candidate_bucket_mismatch_current",
            "gap": "candidate_bucket_mismatch_current",
            "meaning": "This current strict row is still blocked by bucket alignment before core-market confirmation becomes actionable.",
            "next_action": timing_next_repair
            or "keep review-only until paper strategy bucket matches the current preflip candidate bucket before strict review",
            "bucket_context": bucket_context,
        }

    price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
    if effective == "core_market" and price_context_repair_class == "strategy_above_candidate_quote_missing_current":
        missing_bucket = row.get("price_context_missing_quote_bucket")
        quoted_bucket = row.get("price_context_quoted_candidate_bucket")
        bucket_detail = (
            f" Strategy bucket {missing_bucket} is missing quote coverage while runner candidate bucket "
            f"{quoted_bucket} is quoted."
            if missing_bucket not in (None, "") and quoted_bucket not in (None, "")
            else ""
        )
        return {
            "priority": "P1",
            "repair_class": "strategy_above_candidate_quote_missing_current",
            "gap": "strategy_above_candidate_quote_missing_current",
            "meaning": (
                "This current strict row is reported as a core/market blocker, but the actionable first "
                f"repair is missing quote coverage for the selected strategy bucket above the runner candidate.{bucket_detail}"
            ),
            "next_action": (
                "restore quote coverage for the selected strategy bucket above the quoted runner candidate "
                "before strict review"
            ),
            "bucket_context": bucket_context,
        }

    if effective == "core_market" and (
        timing_failure_class == "core_probability_too_low"
        or timing_core_repair_class == "core_probability_repair_needed"
    ):
        return {
            "priority": "P1",
            "repair_class": "core_probability_too_low",
            "gap": "core_probability_too_low",
            "meaning": "This current strict row is blocked by weak core/market probability confirmation, not by timing or source runtime.",
            "next_action": timing_next_repair
            or "improve core/market confirmation before strict review; do not weaken TG gate",
            "bucket_context": bucket_context,
        }

    if effective == NON_ACTIONABLE_CITY_QUARANTINE:
        return {
            "priority": "P2",
            "repair_class": NON_ACTIONABLE_CITY_QUARANTINE,
            "gap": NON_ACTIONABLE_CITY_QUARANTINE,
            "meaning": "This row reached the current strict frontier only as a quarantined/non-actionable city shadow row; it must not be treated as a repair-to-strict candidate.",
            "next_action": "keep the city quarantined and remove it from active strict repair focus until the city quarantine/shadow reason clears in upstream policy boards",
            "bucket_context": bucket_context,
        }

    return {
        "priority": "P1",
        "repair_class": effective,
        "gap": effective,
        "meaning": "This is a current non-timing blocker after the board removes late/preheat/history noise.",
        "next_action": "repair this class before treating timing or price as the main bottleneck",
        "bucket_context": bucket_context,
    }


def timing_masked_watch_repair_detail(row: Mapping[str, Any]) -> dict[str, str] | None:
    blockers = {
        str(blocker).strip()
        for blocker in (row.get("timing_masked_post_window_blockers") or [])
        if str(blocker).strip()
    }
    if not blockers:
        return None

    model_quality_only = bool(
        row.get("telegram_model_quality_only")
        or row.get("telegram_model_quality_only_upstream")
        or row.get("preflip_model_quality_only")
    )
    model_quality_repair_context = model_quality_only and (
        "fallback_probability_surface" in blockers or "candidate_core_not_ready" in blockers
    )
    source_runtime_flow_block_type = str(row.get("source_runtime_flow_block_type") or "").strip()
    source_runtime_resolution_class = str(row.get("source_runtime_resolution_class") or "").strip()
    source_runtime_recommended_action = str(row.get("source_runtime_recommended_action") or "").strip()
    price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()

    if (
        source_runtime_flow_block_type == "source_context_replay"
        and source_runtime_resolution_class == "policy_or_shadow_wait"
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:source_policy_shadow_wait_after_window",
            "gap": "source_policy_shadow_wait_after_window",
            "meaning": "This row is timing-masked now, but after the window opens it is still waiting on source-policy/shadow replay clearance before strict review.",
            "next_action": source_runtime_recommended_action
            or "keep the city shadow/review-only until policy coverage and replayed nowcast agreement allow strict review",
        }
    if source_runtime_flow_block_type == "source_context_replay" or (
        "source_context_replay" in blockers
        and source_runtime_flow_block_type == "regime_replay_with_timing_context"
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:source_context_replay_after_window",
            "gap": "source_context_replay_after_window",
            "meaning": "This row is timing-masked now, but after the window opens it is still blocked by a source-context replay issue rather than a clean strategy/core read.",
            "next_action": source_runtime_recommended_action
            or "repair source/runtime context after the entry window opens",
        }
    if "source_repair_required" in blockers and source_runtime_flow_block_type == "hard_source_background_repair":
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:hard_source_truth_conflict_after_window",
            "gap": "hard_source_truth_conflict_after_window",
            "meaning": "This row is timing-masked now, but once timing opens it is still led by a hard source/truth conflict that must be resolved before strict review.",
            "next_action": source_runtime_recommended_action
            or "resolve hard source/truth conflict before treating the row as promotion-ready",
        }
    if "source_repair_required" in blockers and source_runtime_flow_block_type in {
        "runtime_source_background_repair",
        "regime_replay_with_timing_context",
        "timing_or_truth_wait",
    }:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:source_runtime_repair_after_window",
            "gap": "source_runtime_repair_after_window",
            "meaning": "This row is timing-masked now, but once timing opens it is still led by source/runtime repair rather than a clean strategy/core confirmation path.",
            "next_action": source_runtime_recommended_action
            or "repair source/runtime context after the entry window opens",
        }
    if price_context_repair_class in {
        "strategy_above_candidate_quote_missing_current",
        "strategy_above_candidate_quote_missing_late_or_historical",
    }:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:strategy_above_candidate_quote_missing_after_window",
            "gap": "strategy_above_candidate_quote_missing_after_window",
            "meaning": "This row is timing-masked now, but after the window opens the leading blocker is still missing quote coverage for the selected strategy bucket above the runner candidate.",
            "next_action": "wait for the next entry window, then restore quote coverage for the selected strategy bucket above the quoted runner candidate before strict review",
        }
    if price_context_repair_class == "strategy_not_selected_by_preflip_alignment":
        return {
            "priority": "P3",
            "repair_class": "timing_masked_watch:strategy_not_selected_by_preflip_alignment_after_window",
            "gap": "strategy_not_selected_by_preflip_alignment_after_window",
            "meaning": "This row is timing-masked now, but after the window opens the preflip path still prefers a different strategy bucket.",
            "next_action": "wait for the next entry window, then do not repair this paper row first; preflip selected a different strategy bucket",
        }
    if "strategy_not_money_lane" in blockers:
        return {
            "priority": "P3",
            "repair_class": "timing_masked_watch:non_money_lane_strategy_after_window",
            "gap": "non_money_lane_strategy_after_window",
            "meaning": "This row is timing-masked now, and after the window opens it is still outside the strict money-lane strategy set.",
            "next_action": "wait for the next entry window, but keep this row in paper/review until the strategy itself is money-lane eligible",
        }
    if (
        model_quality_repair_context
        and {"core_probability_too_low", "fragile_weather_context"} <= blockers
        and "candidate_core_not_ready" in blockers
        and "core_market_not_confirming_strategy" in blockers
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_core_probability_fragile_after_window",
            "gap": "model_quality_core_probability_fragile_after_window",
            "meaning": "This row is outside the current entry window, but once timing opens it is still blocked by weak model/core probability quality, late/source-blocked candidate core confidence, fragile weather context, and missing core-vs-market confirmation.",
            "next_action": "wait for the next entry window, then refresh model/core probability quality first and keep the row review-only until candidate core confidence leaves late/source-blocked context, core-vs-market confirmation returns, and weather context strengthens",
        }
    if (
        model_quality_repair_context
        and {"core_probability_too_low", "fragile_weather_context"} <= blockers
        and "core_market_not_confirming_strategy" in blockers
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_core_probability_fragile_after_window",
            "gap": "model_quality_core_probability_fragile_after_window",
            "meaning": "This row is outside the current entry window, but once timing opens it is still blocked by weak model/core probability quality, fragile weather context, and missing core-vs-market confirmation.",
            "next_action": "wait for the next entry window, then refresh model/core probability quality first and keep the row review-only until both core-vs-market confirmation and weather context strengthen",
        }
    if (
        model_quality_repair_context
        and {"core_probability_too_low", "fragile_weather_context"} <= blockers
        and "candidate_core_not_ready" in blockers
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_core_probability_fragile_after_window",
            "gap": "model_quality_core_probability_fragile_after_window",
            "meaning": "This row is outside the current entry window, but once timing opens it is still blocked by weak model/core probability quality, late/source-blocked candidate core confidence, and fragile weather context.",
            "next_action": "wait for the next entry window, then refresh model/core probability quality first and keep the row review-only until candidate core confidence leaves late/source-blocked context and weather context strengthens",
        }
    if model_quality_repair_context and {"core_probability_too_low", "fragile_weather_context"} <= blockers:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_core_probability_fragile_after_window",
            "gap": "model_quality_core_probability_fragile_after_window",
            "meaning": "This row is outside the current entry window, but once timing opens it is still blocked by weak model/core probability quality plus fragile weather context.",
            "next_action": "wait for the next entry window, then refresh model/core probability quality first and keep the row review-only until weather context strengthens",
        }
    if {"core_probability_too_low", "fragile_weather_context"} <= blockers:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:core_probability_fragile_after_window",
            "gap": "core_probability_fragile_after_window",
            "meaning": "This row is outside the current entry window, but once timing opens it is still blocked by low core probability plus fragile weather context.",
            "next_action": "wait for the next entry window, then require both stronger core probability and stronger weather trust before strict review",
        }
    if "review_only_low_core_bridge" in blockers:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:review_only_low_core_bridge_after_window",
            "gap": "review_only_low_core_bridge_after_window",
            "meaning": "This row is timing-masked now, but after the window opens it still remains a review-only low-core bridge rather than a clean strict-ready edge.",
            "next_action": "wait for the next entry window, then keep the row review-only until stronger probability/weather evidence lifts it out of the low-core bridge",
        }
    if (
        model_quality_repair_context
        and "fallback_probability_surface" in blockers
        and "fragile_weather_context" in blockers
        and "core_probability_too_low" not in blockers
    ):
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_probability_surface_fragile_after_window",
            "gap": "model_quality_probability_surface_fragile_after_window",
            "meaning": "This row is timing-masked now, but after the window opens it still needs both a real probability surface and cleaner fragile weather/core context.",
            "next_action": "wait for the next entry window, then refresh the model/Herbie probability surface and keep the row review-only until fragile weather/core context strengthens",
        }
    if model_quality_repair_context and "fallback_probability_surface" in blockers:
        return {
            "priority": "P2",
            "repair_class": "timing_masked_watch:model_quality_probability_surface_after_window",
            "gap": "model_quality_probability_surface_after_window",
            "meaning": "This row is timing-masked now, but it still depends on a fallback/model-quality-only probability surface after the window opens.",
            "next_action": "wait for the next entry window, then refresh the model/Herbie probability surface before treating the row as promotion-ready",
        }
    if {"fragile_weather_context", "missing_candidate_bucket"} <= blockers:
        return {
            "priority": "P3",
            "repair_class": "timing_masked_watch:fragile_weather_bucket_chase_after_window",
            "gap": "fragile_weather_bucket_chase_after_window",
            "meaning": "This row is timing-masked now, and after the window opens it still looks like a fragile weather bucket-chase setup.",
            "next_action": "wait for the next entry window and do not chase bucket formation until weather/context evidence becomes cleaner",
        }
    return {
        "priority": "P3",
        "repair_class": "timing_masked_watch:post_window_repair_needed",
        "gap": "post_window_repair_needed",
        "meaning": "This row is timing-masked now, but it still carries a real post-window repair class once timing opens.",
        "next_action": "wait for the next entry window, then inspect the masked post-window blocker set before promoting the row",
    }


def strict_flow_repair_worklist(
    *,
    out_rows: list[Mapping[str, Any]],
    timing_allowed_non_candidate_rows: list[Mapping[str, Any]],
    candidates: list[Mapping[str, Any]],
    city_timing_summary: Mapping[str, Any],
    price_default_operator: Mapping[str, Any],
    defaulted_price_rows: list[Mapping[str, Any]],
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Build a compact operator repair list without changing any gate."""

    worklist: list[dict[str, Any]] = []

    if timing_allowed_non_candidate_rows:
        actionable_timing_rows = [
            row
            for row in timing_allowed_non_candidate_rows
            if (
                str(row.get("timing_allowed_failure_class") or "") == "strategy_not_selected_by_preflip_alignment"
                or str(row.get("effective_flow_blocker_class") or "")
                not in {
                    "historical_local_date",
                    NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
                    NON_ACTIONABLE_REPAIR_FOCUS_DECISION,
                    NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
                    NON_ACTIONABLE_RESEARCH_STRATEGY,
                }
            )
        ]
        by_failure = Counter(
            str(row.get("timing_allowed_failure_class") or "unknown")
            for row in actionable_timing_rows
        )
        for klass, count in by_failure.most_common():
            class_rows = [
                row
                for row in actionable_timing_rows
                if str(row.get("timing_allowed_failure_class") or "unknown") == klass
            ]
            action = str(class_rows[0].get("timing_allowed_next_repair") or "inspect timing-open row blockers")
            priority = "P1"
            if klass == "strategy_above_candidate_quote_missing":
                priority = "P2"
            elif klass == "strategy_not_selected_by_preflip_alignment":
                priority = "P3"
            bucket_contexts = [
                context
                for context in (bucket_repair_context(row) for row in class_rows)
                if context
            ]
            worklist.append(
                repair_worklist_item(
                    priority=priority,
                    repair_class=f"timing_window_no_strict_candidate:{klass}",
                    rows_count=count,
                    affected_icaos=sample_icaos(class_rows),
                    gap=klass,
                    meaning="Local timing is usable, but the row still cannot become a strict paper signal.",
                    next_action=action,
                    bucket_contexts=bucket_contexts[:8],
                )
            )

    active_effective_rows = [
        row
        for row in out_rows
        if str(row.get("effective_flow_blocker_class") or "")
        not in {
            "passed",
            "timing",
            "historical_local_date",
            NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
            NON_ACTIONABLE_REPAIR_FOCUS_DECISION,
            NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
            NON_ACTIONABLE_RESEARCH_STRATEGY,
            NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
        }
    ]
    active_effective_details = [
        (row, active_effective_flow_repair_detail(row))
        for row in active_effective_rows
    ]
    by_effective = Counter(detail["repair_class"] for _, detail in active_effective_details)
    for klass, count in by_effective.most_common():
        class_rows = [
            row
            for row, detail in active_effective_details
            if detail["repair_class"] == klass
        ]
        detail = next(detail for _, detail in active_effective_details if detail["repair_class"] == klass)
        bucket_contexts = [
            context
            for _, detail in active_effective_details
            if detail["repair_class"] == klass
            for context in [detail.get("bucket_context")]
            if context
        ]
        worklist.append(
            repair_worklist_item(
                priority=detail["priority"],
                repair_class=f"active_effective_flow:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=detail["gap"],
                meaning=detail["meaning"],
                next_action=detail["next_action"],
                bucket_contexts=bucket_contexts[:8],
            )
        )

    timing_masked_watch_rows = [
        row for row in out_rows if row.get("timing_masked_post_window_blockers")
    ]
    timing_masked_by_repair_class = Counter()
    timing_masked_repair_details: dict[str, dict[str, str]] = {}
    for row in timing_masked_watch_rows:
        detail = timing_masked_watch_repair_detail(row)
        if not detail:
            continue
        repair_class = str(detail["repair_class"])
        timing_masked_by_repair_class[repair_class] += 1
        timing_masked_repair_details.setdefault(repair_class, detail)
    for repair_class, count in timing_masked_by_repair_class.most_common():
        class_rows = [
            row
            for row in timing_masked_watch_rows
            if (timing_masked_watch_repair_detail(row) or {}).get("repair_class") == repair_class
        ]
        detail = timing_masked_repair_details[repair_class]
        worklist.append(
            repair_worklist_item(
                priority=detail["priority"],
                repair_class=repair_class,
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=detail["gap"],
                meaning=detail["meaning"],
                next_action=detail["next_action"],
            )
        )

    underlying_rows = [
        row
        for row in out_rows
        if (
            str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
            and str(row.get("effective_flow_blocker_class") or "")
            not in {
                NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
                NON_ACTIONABLE_RESEARCH_STRATEGY,
                NON_ACTIONABLE_PREFLIP_NOT_SELECTED,
                NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH,
            }
            and not (
                str(row.get("diagnostic_blocker_class") or "") == "source"
                and str(row.get("source_repair_class") or "").endswith("_shadow")
            )
        )
    ]
    by_underlying = Counter(
        str(row.get("underlying_repair_class") or "unknown")
        for row in underlying_rows
    )
    for klass, count in by_underlying.most_common():
        class_rows = [
            row
            for row in underlying_rows
            if str(row.get("underlying_repair_class") or "unknown") == klass
        ]
        if klass == "brain_active_current_confirmation":
            priority = "P1"
            next_action = "inspect brain/core confirmation and probability overconfidence before loosening any gate"
            meaning = "The model head is not confident enough or not aligned with current core confirmation."
        elif klass == "brain_shadow_historical_or_timing":
            priority = "P3"
            next_action = "keep as shadow context; wait for fresh entry-window rows before treating this as active brain repair"
            meaning = "Brain uncertainty exists only on historical, late, or timing-masked rows."
        elif klass == "bucket_alignment":
            priority = "P2"
            next_action = "keep review-only until preflip candidate bucket and paper strategy bucket align in fresh context"
            meaning = "Candidate bucket and strategy bucket disagree, so the signal cannot be trusted."
        else:
            priority = "P2"
            next_action = "inspect underlying diagnostic blocker before changing policy"
            meaning = "Underlying diagnostic still blocks some rows even if timing is also present."
        worklist.append(
            repair_worklist_item(
                priority=priority,
                repair_class=f"underlying_diagnostic:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning=meaning,
                next_action=next_action,
            )
        )

    by_source = Counter(str(row.get("source_repair_class") or "unknown") for row in out_rows)
    for klass, count in by_source.most_common():
        if klass in {"clean_source", "source_check_unavailable"} or not count:
            continue
        class_rows = [row for row in out_rows if str(row.get("source_repair_class") or "") == klass]
        if klass in {"source_gate_relevant_conflict", "source_gate_relevant_repair_required"}:
            priority = "P1"
            meaning = "Source state is actively blocking an otherwise strict/current paper candidate."
            next_action = "resolve source/TAF/nowcast root cause before strict/TG promotion"
        elif klass == "source_advisory_shadow":
            priority = "P3"
            meaning = "Source advisory exists only on late/history/non-strict/diagnostic-masked rows."
            next_action = "keep suppressed; do not spend active repair time until a current strict row depends on it"
        elif klass.endswith("_shadow"):
            priority = "P3"
            meaning = "Source diagnostic exists only on late/history/non-strict/diagnostic-masked rows."
            next_action = "keep suppressed; inspect only if a current strict row depends on this source"
        else:
            priority = "P2"
            meaning = "Source state is not clean enough for strict/TG promotion."
            next_action = "resolve source/TAF/nowcast advisory root cause before promotion"
        worklist.append(
            repair_worklist_item(
                priority=priority,
                repair_class=f"source_diagnostic:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning=meaning,
                next_action=next_action,
            )
        )

    for action in price_default_operator.get("price_default_diagnostic_actions") or []:
        if not isinstance(action, Mapping):
            continue
        context = str(action.get("context") or "unknown")
        rows_count = int(_safe_float(action.get("rows"), 0.0) or 0)
        class_rows = [
            row
            for row in defaulted_price_rows
            if str(row.get("price_context_repair_class") or "unknown") == context
            and str(row.get("effective_flow_blocker_class") or "")
            != NON_ACTIONABLE_PAPER_REHEARSAL_BUCKET_MISMATCH
        ]
        if not class_rows:
            continue
        worklist.append(
            repair_worklist_item(
                priority=str(action.get("severity") or "P2"),
                repair_class=f"price_context:{context}",
                rows_count=len(class_rows),
                affected_icaos=sample_icaos(class_rows),
                gap=context,
                meaning="Defaulted price exists; current board classifies whether it is gate-relevant or only diagnostic.",
                next_action=str(action.get("next_action") or "inspect price context before promotion"),
            )
        )

    if not candidates and not timing_allowed_non_candidate_rows:
        preheat = [
            str(icao).upper()
            for icao in (city_timing_summary.get("preheat_wait_icaos") or [])
            if str(icao).strip()
        ]
        post_close = [
            str(icao).upper()
            for icao in (city_timing_summary.get("post_close_block_icaos") or [])
            if str(icao).strip()
        ]
        if preheat:
            worklist.append(
                repair_worklist_item(
                    priority="INFO",
                    repair_class="waiting_condition:preheat_wait",
                    rows_count=len(preheat),
                    affected_icaos=preheat[:8],
                    gap="preheat_wait",
                    meaning="These cities are not in entry window yet; early rows should stay watch/paper only.",
                    next_action="rebuild timing and strict boards when local entry windows open",
                )
            )
        if post_close:
            worklist.append(
                repair_worklist_item(
                    priority="P3",
                    repair_class="timing:post_close_block",
                    rows_count=len(post_close),
                    affected_icaos=post_close[:8],
                    gap="post_close_block",
                    meaning="These cities are past the useful entry window; use them only for closeout/statistics.",
                    next_action="do not promote late rows; wait for next local trading day",
                )
            )

    priority_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "INFO": 4}
    worklist.sort(
        key=lambda item: (
            priority_rank.get(str(item.get("priority")), 9),
            -int(item.get("rows") or 0),
            str(item.get("repair_class") or ""),
        )
    )
    return worklist[:limit]
