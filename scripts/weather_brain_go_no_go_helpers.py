from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

from scripts.weather_brain_go_no_go_watch_focus_detail import watch_focus_detail


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def _refine_generic_post_timing_focus(focus: Mapping[str, Any]) -> dict[str, Any]:
    refined = dict(focus)
    post_timing_primary = str(refined.get("post_timing_primary_blocker_class") or "").strip()
    if post_timing_primary != "core_or_strategy_repair_after_window":
        return refined

    secondary = [
        str(item).strip()
        for item in (refined.get("post_timing_secondary_blockers") or [])
        if str(item).strip()
    ]
    secondary_set = set(secondary)
    if (
        "strategy_core_not_ready" in secondary_set
        and "missing_candidate_bucket" in secondary_set
        and "fallback_probability_surface" not in secondary_set
    ):
        refined["post_timing_primary_blocker_class"] = "candidate_bucket_not_formed_after_window"
        refined["post_timing_primary_next_action"] = (
            "wait for the selected candidate bucket to form clearly before treating the row as promotion-ready"
        )
        return refined
    if (
        "missing_candidate_price" in secondary_set
        and "fallback_probability_surface" not in secondary_set
    ):
        refined["post_timing_primary_blocker_class"] = "candidate_quote_missing_price_after_window"
        refined["post_timing_primary_next_action"] = (
            "restore fresh candidate quote coverage before treating the row as promotion-ready"
        )
        return refined
    return refined


def current_money_lane_watchlist(
    strict_rows: Sequence[Mapping[str, Any]],
    money_strategies: set[str],
    telegram_blocker_by_icao: Mapping[str, Any],
    source_rows_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    *,
    limit: int = 100,
) -> list[dict[str, Any]]:
    rows_ = [row for row in strict_rows if isinstance(row, Mapping)]
    watch_rows = [
        row
        for row in rows_
        if str(row.get("strategy") or "").strip() in money_strategies
        and not bool(row.get("strict_paper_signal_candidate"))
        and any(
            [
                str(row.get("current_brain_verdict") or "").strip(),
                str(row.get("current_source_trust") or "").strip(),
                str(row.get("paper_timing_label") or "").strip(),
                str(row.get("diagnostic_blocker_subclass") or "").strip(),
                bool(row.get("blockers")),
            ]
        )
    ]
    by_icao_latest: dict[str, Mapping[str, Any]] = {}

    def sort_key(row: Mapping[str, Any]) -> tuple[str, int, int, str]:
        timing_label = str(row.get("paper_timing_label") or "").strip()
        timing_priority = {
            "waiting_near_peak_confirmation": 0,
            "too_early_preheat": 1,
            "entry_window": 2,
            "late_hold": 3,
        }.get(timing_label, 4)
        return (
            str(row.get("local_date") or "").strip(),
            -timing_priority,
            0 if str(row.get("diagnostic_blocker_class") or "") != "passed" else 1,
            0 if str(row.get("paper_permission") or "") == "paper_sim_weather_supported_soft" else 1,
            str(row.get("strategy") or ""),
        )

    for row in watch_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        current = by_icao_latest.get(icao)
        if current is None or sort_key(row) > sort_key(current):
            by_icao_latest[icao] = row

    selected_rows = list(by_icao_latest.values())
    selected_rows.sort(key=lambda row: (str(row.get("icao") or ""), str(row.get("strategy") or "")))
    selected_rows.sort(
        key=lambda row: (
            {
                "waiting_near_peak_confirmation": 0,
                "too_early_preheat": 1,
                "entry_window": 2,
                "late_hold": 3,
            }.get(str(row.get("paper_timing_label") or "").strip(), 4),
            0 if str(row.get("diagnostic_blocker_class") or "") != "passed" else 1,
            0 if str(row.get("paper_permission") or "") == "paper_sim_weather_supported_soft" else 1,
        )
    )
    selected_rows.sort(key=lambda row: str(row.get("local_date") or "").strip(), reverse=True)

    def blocker_join(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
        joined = telegram_blocker_by_icao.get(str(row.get("icao") or "").strip().upper())
        if isinstance(joined, Mapping):
            candidates = [joined]
        elif isinstance(joined, Sequence):
            candidates = [item for item in joined if isinstance(item, Mapping)]
        else:
            candidates = []
        if not candidates:
            return None

        row_local_date = str(row.get("local_date") or "").strip()
        row_strategy = str(row.get("strategy") or "").strip()

        def matches(candidate: Mapping[str, Any]) -> bool:
            candidate_local_date = str(candidate.get("local_date") or "").strip()
            candidate_strategy = str(candidate.get("strategy") or "").strip()
            if row_local_date and candidate_local_date and candidate_local_date != row_local_date:
                return False
            if row_strategy and candidate_strategy and candidate_strategy != row_strategy:
                return False
            return True

        matched = [candidate for candidate in candidates if matches(candidate)]
        if not matched:
            return None

        matched.sort(
            key=lambda candidate: (
                0 if str(candidate.get("local_date") or "").strip() == row_local_date and row_local_date else 1,
                0 if str(candidate.get("strategy") or "").strip() == row_strategy and row_strategy else 1,
                0 if str(candidate.get("strategy") or "").strip() else 1,
            )
        )
        return matched[0]

    def source_join(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
        if not isinstance(source_rows_by_icao, Mapping):
            return None
        joined = source_rows_by_icao.get(str(row.get("icao") or "").strip().upper())
        return joined if isinstance(joined, Mapping) else None

    output: list[dict[str, Any]] = []
    for row in selected_rows[:limit]:
        blocker = blocker_join(row)
        source = source_join(row)
        weather_brain_gate = str(row.get("weather_brain_gate") or "").strip()
        diagnostic_reason_group = str(row.get("diagnostic_blocker_reason_group") or "").strip()
        diagnostic_subclass = str(row.get("diagnostic_blocker_subclass") or "").strip()
        strategy_bucket_missing_class = str(row.get("strategy_bucket_missing_class") or "").strip()
        preflip_bucket_link_status = str(row.get("preflip_bucket_link_status") or "").strip()
        alignment_reason = str(row.get("alignment_reason") or "").strip()
        telegram_blockers = (
            [
                str(item.get("blocker"))
                for item in (blocker.get("blockers") or [])
                if isinstance(item, Mapping) and str(item.get("blocker") or "").strip()
            ]
            if blocker
            else (
                [str(item) for item in (row.get("telegram_blockers") or []) if str(item).strip()]
                if isinstance(row.get("telegram_blockers"), list)
                else []
            )
        )
        telegram_primary_next_action = blocker.get("primary_next_action") if blocker else row.get("telegram_primary_next_action")
        source_runtime_flow_block_type = source.get("current_flow_block_type") if source else None
        source_runtime_resolution_class = source.get("resolution_class") if source else None
        source_runtime_recommended_action = None
        if source and source_runtime_resolution_class == "source_preference_review_ready":
            source_runtime_recommended_action = source.get("next_evidence_gate")
        elif source and source_runtime_flow_block_type in {
            "hard_source_background_repair",
            "runtime_source_background_repair",
        }:
            source_runtime_recommended_action = source.get("runtime_repair_next_action") or source.get("next_action")
        if not (source_runtime_recommended_action and str(source_runtime_recommended_action).strip()):
            source_runtime_recommended_action = (
                source.get("recommended_action")
                if source and str(source.get("recommended_action") or "").strip()
                else (source.get("next_action") if source else None)
            )
        source_first = any(
            [
                source_runtime_flow_block_type in {"hard_source_background_repair", "runtime_source_background_repair"},
                str(row.get("current_source_trust") or "").strip() == "source_repair_required",
                str(row.get("source_diagnostic_class") or "").strip() == "source_repair_required",
            ]
        )
        strategy_without_bucket = any(
            [
                weather_brain_gate == "strategy_without_bucket",
                diagnostic_reason_group == "strategy_without_bucket",
                diagnostic_subclass == "strategy_without_bucket",
                strategy_bucket_missing_class not in {"", "none"},
                preflip_bucket_link_status == "missing_strategy_bucket",
                alignment_reason == "strategy row has no concrete bucket for weather-brain alignment",
            ]
        )
        source_first_strategy_without_bucket = source_first and strategy_without_bucket
        source_first_strategy_without_bucket_next_action = (
            "repair source/runtime first; only then rebuild the missing strategy bucket and re-evaluate fragile/core blockers"
            if source_first_strategy_without_bucket
            else None
        )
        price_context_diagnostic_class = str(row.get("price_context_diagnostic_class") or "").strip()
        price_context_repair_class = str(row.get("price_context_repair_class") or "").strip()
        telegram_model_quality_only_upstream = (
            bool(blocker.get("model_quality_only"))
            if blocker
            else bool(row.get("telegram_model_quality_only"))
        )
        telegram_model_quality_only = telegram_model_quality_only_upstream
        telegram_model_quality_only_override_reason: str | None = None
        if telegram_model_quality_only and (
            price_context_diagnostic_class == "strategy_above_candidate_quote_missing"
            or price_context_repair_class
            in {
                "strategy_above_candidate_quote_missing_current",
                "strategy_above_candidate_quote_missing_late_or_historical",
                "strategy_not_selected_by_preflip_alignment",
            }
        ):
            telegram_model_quality_only = False
            telegram_model_quality_only_override_reason = (
                f"price_context_override:{price_context_repair_class or price_context_diagnostic_class}"
            )
        focus = watch_focus_detail(
            row,
            telegram_blockers=telegram_blockers,
            telegram_model_quality_only=telegram_model_quality_only,
            telegram_model_quality_only_upstream=telegram_model_quality_only_upstream,
            telegram_primary_next_action=telegram_primary_next_action,
            source_row=source,
            source_runtime_flow_block_type=source_runtime_flow_block_type,
            source_runtime_resolution_class=source_runtime_resolution_class,
            source_runtime_recommended_action=source_runtime_recommended_action,
        )
        focus = _refine_generic_post_timing_focus(focus)
        control_primary = str(focus.get("control_primary_blocker_class") or "")
        post_timing_primary = str(focus.get("post_timing_primary_blocker_class") or "")
        current_repair_allowed = control_primary not in {
            "timing_preheat_wait",
            "timing_waiting_near_peak_confirmation",
            "timing_watch_only_wait",
            "timing_after_fact_or_late_context",
            "timing_policy_shadow_wait",
        }
        post_timing_repair_candidate = post_timing_primary not in {
            "",
            "pure_timing_wait",
            "timing_after_fact_or_late_context",
            "source_policy_shadow_wait",
            "source_policy_shadow_wait_after_window",
            "strategy_not_selected_by_preflip_alignment",
        }
        item = {
            "icao": str(row.get("icao") or "").strip().upper(),
            "city": row.get("city"),
            "local_date": row.get("local_date"),
            "strategy": row.get("strategy"),
            "paper_permission": row.get("paper_permission"),
            "effective_flow_blocker_class": row.get("effective_flow_blocker_class"),
            "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
            "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
            "strict_review_backlog_class": row.get("strict_review_backlog_class"),
            "current_brain_verdict": row.get("current_brain_verdict"),
            "current_source_trust": row.get("current_source_trust"),
            "paper_timing_label": row.get("paper_timing_label"),
            "city_timing_status": row.get("city_timing_status") or row.get("timing_status"),
            "price_context_diagnostic_class": row.get("price_context_diagnostic_class"),
            "price_context_repair_class": row.get("price_context_repair_class"),
            "strategy_bucket": row.get("strategy_bucket"),
            "price_context_candidate_bucket": row.get("price_context_candidate_bucket"),
            "price_context_primary_bucket": row.get("price_context_primary_bucket"),
            "price_context_strategy_alignment_bucket": row.get("price_context_strategy_alignment_bucket"),
            "price_context_candidate_bucket_source": row.get("price_context_candidate_bucket_source"),
            "price_context_candidate_bucket_link_status": row.get("price_context_candidate_bucket_link_status"),
            "price_context_market_status": row.get("price_context_market_status"),
            "price_context_candidate_market_status": row.get("price_context_candidate_market_status"),
            "price_context_strategy_market_status": row.get("price_context_strategy_market_status"),
            "price_context_quote_gap_type": row.get("price_context_quote_gap_type"),
            "price_context_missing_quote_bucket": row.get("price_context_missing_quote_bucket"),
            "price_context_quoted_candidate_bucket": row.get("price_context_quoted_candidate_bucket"),
            "price_context_candidate_quote_available": row.get("price_context_candidate_quote_available"),
            "price_context_strategy_quote_missing": row.get("price_context_strategy_quote_missing"),
            "preflip_candidate_next_bucket": row.get("preflip_candidate_next_bucket"),
            "preflip_primary_bucket": row.get("preflip_primary_bucket"),
            "preflip_candidate_probability_method": row.get("preflip_candidate_probability_method"),
            "preflip_candidate_core_confidence": row.get("preflip_candidate_core_confidence"),
            "preflip_model_quality_only": (
                blocker.get("preflip_model_quality_only")
                if blocker
                else row.get("preflip_model_quality_only")
            ),
            "price_context_bucket_delta": row.get("price_context_bucket_delta"),
            "price_context_primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
            "source_diagnostic_class": row.get("source_diagnostic_class"),
            "source_repair_class": row.get("source_repair_class"),
            "source_runtime_flow_block_type": source_runtime_flow_block_type,
            "source_runtime_resolution_class": source_runtime_resolution_class,
            "source_runtime_alert_scope": source.get("source_alert_scope") if source else None,
            "source_runtime_replay_priority": source.get("source_replay_priority") if source else None,
            "active_lane_exposure": source.get("active_lane_exposure") if source else None,
            "current_lane_exposure_state": source.get("current_lane_exposure_state") if source else None,
            "source_runtime_recommended_action": source_runtime_recommended_action,
            "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
            "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
            "timing_allowed_next_repair": row.get("timing_allowed_next_repair"),
            "telegram_row_state": blocker.get("row_state") if blocker else row.get("telegram_row_state"),
            "telegram_primary_next_action": telegram_primary_next_action,
            "telegram_blockers": telegram_blockers,
            "telegram_fragile_weather_context": (
                "fragile_weather_context"
                in {
                    str(item.get("blocker"))
                    for item in (blocker.get("blockers") or [])
                    if isinstance(item, Mapping)
                }
                if blocker
                else bool(row.get("telegram_fragile_weather_context"))
            ),
            "telegram_fallback_probability_surface": (
                "fallback_probability_surface"
                in {
                    str(item.get("blocker"))
                    for item in (blocker.get("blockers") or [])
                    if isinstance(item, Mapping)
                }
                if blocker
                else bool(row.get("telegram_fallback_probability_surface"))
            ),
            "telegram_preflip_model_quality_only": (
                blocker.get("preflip_model_quality_only")
                if blocker
                else row.get("telegram_preflip_model_quality_only")
            ),
            "telegram_model_quality_only_upstream": telegram_model_quality_only_upstream,
            "telegram_model_quality_only_override_reason": telegram_model_quality_only_override_reason,
            "telegram_model_quality_only": telegram_model_quality_only,
            **focus,
            "current_repair_allowed": current_repair_allowed,
            "current_repair_scope": "current" if current_repair_allowed else "wait_for_timing_window",
            "post_timing_repair_candidate": post_timing_repair_candidate,
            "blockers": row.get("blockers") if isinstance(row.get("blockers"), list) else [],
        }
        if row.get("weather_brain_gate") is not None:
            item["weather_brain_gate"] = row.get("weather_brain_gate")
        if row.get("diagnostic_blocker_reason_group") is not None:
            item["diagnostic_blocker_reason_group"] = row.get("diagnostic_blocker_reason_group")
        if row.get("alignment_reason") is not None:
            item["alignment_reason"] = row.get("alignment_reason")
        if row.get("strategy_bucket_missing_class") is not None:
            item["strategy_bucket_missing_class"] = row.get("strategy_bucket_missing_class")
        if row.get("preflip_bucket_link_status") is not None:
            item["preflip_bucket_link_status"] = row.get("preflip_bucket_link_status")
        if source_first_strategy_without_bucket:
            item["source_first_strategy_without_bucket"] = True
            item["source_first_strategy_without_bucket_next_action"] = (
                source_first_strategy_without_bucket_next_action
            )
        output.append(item)
    return output


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def summary_icao_list(summary_map: Mapping[str, Any], *keys: str) -> set[str]:
    out: set[str] = set()
    for key in keys:
        values = summary_map.get(key)
        if not isinstance(values, list):
            continue
        for item in values:
            icao = str(item or "").strip().upper()
            if icao:
                out.add(icao)
    return out


def source_gap_icaos(payload: Mapping[str, Any]) -> set[str]:
    out: set[str] = set()
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        gaps = {str(item) for item in (row.get("brain_gaps") or []) if str(item)}
        if icao and any("source" in gap or "taf" in gap or "nowcast" in gap for gap in gaps):
            out.add(icao)
    return out


def timing_suppressed_quality_repair_detail(
    raw_p1_icaos: Sequence[str],
    timing_payload: Mapping[str, Any],
    *,
    timing_suppressed_quality_repair_statuses: set[str],
) -> tuple[list[str], list[dict[str, Any]]]:
    timing_rows = rows_by_icao(timing_payload)
    suppressed: list[str] = []
    details: list[dict[str, Any]] = []
    for icao in sorted({str(item).strip().upper() for item in raw_p1_icaos if str(item).strip()}):
        row = timing_rows.get(icao)
        if not row:
            continue
        timing_status = str(row.get("timing_status") or row.get("city_timing_status") or "").strip()
        if timing_status not in timing_suppressed_quality_repair_statuses:
            continue
        suppressed.append(icao)
        details.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "timing_status": timing_status,
                "recommended_action": row.get("recommended_action"),
                "brain_verdict": row.get("brain_verdict"),
                "source_trust": row.get("source_trust"),
                "local_open_hour": row.get("local_open_hour"),
                "local_close_hour": row.get("local_close_hour"),
                "scope": "timing_suppressed_background_quality_repair",
                "next_action": "keep TG/strict suppressed; repair source/brain only when a fresh entry window makes it gate-relevant",
            }
        )
    return suppressed, details


def source_drilldown_present(payload: Mapping[str, Any]) -> bool:
    return bool(payload.get("summary") or rows(payload))


def counter_share(counter: Counter[str], total: int) -> tuple[str | None, int, float | None]:
    if total <= 0 or not counter:
        return None, 0, None
    name, count = counter.most_common(1)[0]
    return name, count, ratio(count, total)


def stage_name(
    *,
    supported_rows: int,
    closed_rows: int,
    validation_min_closed: int,
    edge_min_closed: int,
    promotion_min_closed: int,
) -> str:
    if supported_rows <= 0:
        return "collecting_supported_rows"
    if closed_rows < validation_min_closed:
        return "collecting_supported_closes"
    if closed_rows < edge_min_closed:
        return "validation_window"
    if closed_rows < promotion_min_closed:
        return "edge_window"
    return "promotion_window"


def check_row(*, check: str, current: Any, threshold: str, status: str, note: str) -> dict[str, Any]:
    return {
        "check": check,
        "current": current,
        "threshold": threshold,
        "status": status,
        "note": note,
        "money_allowed_by_this_report": False,
    }
