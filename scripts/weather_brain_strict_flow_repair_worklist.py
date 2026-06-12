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


def repair_worklist_item(
    *,
    priority: str,
    repair_class: str,
    rows_count: int,
    affected_icaos: list[str],
    gap: str,
    meaning: str,
    next_action: str,
) -> dict[str, Any]:
    return {
        "priority": priority,
        "repair_class": repair_class,
        "rows": rows_count,
        "affected_icaos": affected_icaos,
        "gap": gap,
        "meaning": meaning,
        "next_action": next_action,
        "tg_policy": "keep_suppressed_until_clean_strict_candidate",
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
        by_failure = Counter(
            str(row.get("timing_allowed_failure_class") or "unknown")
            for row in timing_allowed_non_candidate_rows
        )
        for klass, count in by_failure.most_common():
            class_rows = [
                row
                for row in timing_allowed_non_candidate_rows
                if str(row.get("timing_allowed_failure_class") or "unknown") == klass
            ]
            action = str(class_rows[0].get("timing_allowed_next_repair") or "inspect timing-open row blockers")
            priority = "P1"
            if klass == "strategy_above_candidate_quote_missing":
                priority = "P2"
            elif klass == "strategy_not_selected_by_preflip_alignment":
                priority = "P3"
            worklist.append(
                repair_worklist_item(
                    priority=priority,
                    repair_class=f"timing_window_no_strict_candidate:{klass}",
                    rows_count=count,
                    affected_icaos=sample_icaos(class_rows),
                    gap=klass,
                    meaning="Local timing is usable, but the row still cannot become a strict paper signal.",
                    next_action=action,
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
            NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET,
            NON_ACTIONABLE_RESEARCH_STRATEGY,
        }
    ]
    by_effective = Counter(
        str(row.get("effective_flow_blocker_class") or "unknown")
        for row in active_effective_rows
    )
    for klass, count in by_effective.most_common():
        class_rows = [
            row
            for row in active_effective_rows
            if str(row.get("effective_flow_blocker_class") or "unknown") == klass
        ]
        worklist.append(
            repair_worklist_item(
                priority="P1",
                repair_class=f"active_effective_flow:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning="This is a current non-timing blocker after the board removes late/preheat/history noise.",
                next_action="repair this class before treating timing or price as the main bottleneck",
            )
        )

    underlying_rows = [
        row
        for row in out_rows
        if (
            str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
            and str(row.get("effective_flow_blocker_class") or "")
            not in {NON_ACTIONABLE_STRATEGY_WITHOUT_BUCKET, NON_ACTIONABLE_RESEARCH_STRATEGY}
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
            next_action = "repair preflip-to-paper bucket linkage and stale signal context"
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
        ]
        worklist.append(
            repair_worklist_item(
                priority=str(action.get("severity") or "P2"),
                repair_class=f"price_context:{context}",
                rows_count=rows_count,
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
