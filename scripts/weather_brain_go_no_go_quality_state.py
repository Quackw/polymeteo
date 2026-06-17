"""Quality/source state helpers for the go/no-go control board."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from scripts.weather_brain_go_no_go_helpers import (
    rows_by_icao,
    source_drilldown_present,
    source_gap_icaos,
    summary_icao_list,
    timing_suppressed_quality_repair_detail,
)


def build_quality_state(
    *,
    gap_payload: Mapping[str, Any],
    temp_payload: Mapping[str, Any],
    source_payload: Mapping[str, Any],
    active_p0_drilldown_rows: Sequence[Mapping[str, Any]],
    city_timing_payload: Mapping[str, Any],
    strict_rows_by_icao: Mapping[str, Mapping[str, Any]],
    strict_rows_grouped: Mapping[str, Sequence[Mapping[str, Any]]],
    money_strategies: set[str],
    active_p0: Sequence[str],
    raw_active_p1: Sequence[str],
    timing_suppressed_quality_repair_statuses: set[str],
    non_actionable_timing_suppressed_statuses: set[str],
    non_actionable_preflip_not_selected: str,
    summary_getter,
) -> dict[str, Any]:
    active_p0 = list(active_p0)
    raw_active_p1 = list(raw_active_p1)
    legacy_source_blocked = sorted(
        {
            str(item).upper()
            for item in (summary_getter(temp_payload).get("source_blocked_icaos") or [])
            if str(item).strip()
        }
    )
    source_summary = summary_getter(source_payload)
    source_rows_by_icao = rows_by_icao(source_payload)
    source_present = source_drilldown_present(source_payload)
    hard_source_repair = sorted(
        summary_icao_list(
            source_summary,
            "hard_source_repair_icaos",
            "active_hard_source_repair_icaos",
            "background_hard_source_repair_icaos",
        )
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if bool(row.get("source_hard_repair_required"))
        }
    )
    active_lane_source_blocked = sorted(
        summary_icao_list(source_summary, "active_lane_source_blocker_icaos", "active_hard_source_repair_icaos")
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if str(row.get("source_alert_scope") or "") == "active_lane_source_blocker"
            or (
                bool(row.get("source_hard_repair_required"))
                and bool(row.get("active_lane_exposure"))
            )
        }
    )
    if source_present:
        source_blocked = active_lane_source_blocked
    else:
        source_blocked = legacy_source_blocked
    legacy_source_only = (
        sorted(set(legacy_source_blocked) - set(source_blocked) - set(hard_source_repair))
        if source_present
        else []
    )
    legacy_source_block_policy_effect = (
        "diagnostic_only_ignored_for_active_repairs_when_source_drilldown_present"
        if source_present
        else "fallback_active_source_blocker_when_source_drilldown_missing"
    )
    source_replay_watch = sorted(
        (
            summary_icao_list(source_summary, "source_watch_or_timing_icaos")
            | {
                icao
                for icao, row in source_rows_by_icao.items()
                if str(row.get("current_flow_block_type") or "") in {
                    "source_context_replay",
                    "regime_replay_with_timing_context",
                    "bootstrap_or_watch",
                    "closeout_replay",
                    "timing_or_truth_wait",
                }
            }
        )
        | {
            icao
            for icao, row in source_rows_by_icao.items()
            if not row.get("source_hard_repair_required")
            and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
            and str(row.get("source_replay_priority") or "") in {"P2", "watch"}
        }
    )
    background_source_repair = sorted(
        {
            icao
            for icao, row in source_rows_by_icao.items()
            if str(row.get("current_flow_block_type") or "") == "hard_source_background_repair"
        }
    )
    background_source_repair = sorted(
        (set(hard_source_repair) | set(background_source_repair)) - set(source_blocked)
    )
    source_replay_watch = sorted(set(source_replay_watch) - set(background_source_repair) - set(source_blocked))
    no_current_exposure_source_watch = {
        icao
        for icao, row in source_rows_by_icao.items()
        if icao in source_replay_watch
        and not bool(row.get("source_hard_repair_required"))
        and not bool(row.get("active_lane_exposure"))
        and str(row.get("current_lane_exposure_state") or "") in {"", "no_current_lane_exposure"}
        and str(row.get("source_alert_scope") or "") == "watch_or_advisory_no_hard_source"
    }
    source_gap_downgraded_from_p0 = sorted(
        set(active_p0) & source_gap_icaos(gap_payload) & (set(background_source_repair) | no_current_exposure_source_watch)
    )
    source_gap_downgraded_from_p1 = sorted(set(raw_active_p1) & source_gap_icaos(gap_payload) & set(source_replay_watch))
    timing_suppressed_p1, timing_suppressed_p1_details = timing_suppressed_quality_repair_detail(
        raw_active_p1,
        city_timing_payload,
        timing_suppressed_quality_repair_statuses=timing_suppressed_quality_repair_statuses,
    )
    active_p0 = sorted(set(active_p0) - set(source_gap_downgraded_from_p0))
    active_p1 = sorted(set(raw_active_p1) - set(source_gap_downgraded_from_p1) - set(timing_suppressed_p1))

    city_timing_by_icao = rows_by_icao(city_timing_payload)
    historical_timing_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if str((strict_rows_by_icao.get(icao, {}) or {}).get("effective_flow_blocker_class") or "")
            == "historical_local_date"
            and str(
                (strict_rows_by_icao.get(icao, {}) or {}).get("city_timing_status")
                or (city_timing_by_icao.get(icao, {}) or {}).get("timing_status")
                or ""
            )
            in timing_suppressed_quality_repair_statuses
        }
    )

    strict_rows_grouped = {
        str(icao).upper(): list(rows)
        for icao, rows in strict_rows_grouped.items()
    }
    active_p0_drilldown_live_by_icao: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in active_p0_drilldown_rows:
        if str(row.get("severity") or "").upper() != "P0":
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            active_p0_drilldown_live_by_icao[icao].append(row)

    model_quality_only_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if any(
                bool(row.get("model_quality_only"))
                and not bool(row.get("strategy_inputs_used"))
                and not bool(row.get("market_inputs_used"))
                for row in active_p0_drilldown_live_by_icao.get(icao, [])
            )
            and not any(
                str(row.get("strategy") or "").strip() in money_strategies
                or bool(row.get("strict_paper_signal_candidate"))
                for row in strict_rows_grouped.get(icao, [])
            )
        }
    )
    model_quality_only_timing_only_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if any(
                bool(row.get("model_quality_only"))
                and not bool(row.get("strategy_inputs_used"))
                and not bool(row.get("market_inputs_used"))
                for row in active_p0_drilldown_live_by_icao.get(icao, [])
            )
            and not any(bool(row.get("strict_paper_signal_candidate")) for row in strict_rows_grouped.get(icao, []))
            and strict_rows_grouped.get(icao)
            and all(
                str(row.get("effective_flow_blocker_class") or "") in {"timing", "historical_local_date"}
                for row in strict_rows_grouped.get(icao, [])
            )
        }
    )
    preflip_not_selected_timing_suppressed_p0 = sorted(
        {
            icao
            for icao in active_p0
            if any(
                (
                    str(row.get("effective_flow_blocker_class") or "") == non_actionable_preflip_not_selected
                    or str(row.get("price_context_repair_class") or "")
                    == "strategy_not_selected_by_preflip_alignment"
                    or str(row.get("timing_allowed_failure_class") or "")
                    == "strategy_not_selected_by_preflip_alignment"
                )
                and str(
                    row.get("city_timing_status")
                    or (city_timing_by_icao.get(icao, {}) or {}).get("timing_status")
                    or ""
                )
                in non_actionable_timing_suppressed_statuses
                for row in strict_rows_grouped.get(icao, [])
            )
        }
    )
    active_p0 = sorted(
        set(active_p0)
        - set(historical_timing_suppressed_p0)
        - set(model_quality_only_suppressed_p0)
        - set(model_quality_only_timing_only_suppressed_p0)
        - set(preflip_not_selected_timing_suppressed_p0)
    )
    no_current_exposure_source_suppressed_p1 = sorted(
        {
            icao
            for icao in active_p1
            if (
                row := source_rows_by_icao.get(icao)
            )
            and not bool(row.get("active_lane_exposure"))
            and str(row.get("current_lane_exposure_state") or "").strip()
            in {"no_current_lane_exposure", "strict_blocked_by_gate_or_policy"}
            and str(row.get("source_alert_scope") or "").strip()
            in {"quality_repair_no_current_signal_exposure", "watch_or_advisory_no_hard_source"}
            and str(row.get("current_flow_block_type") or "").strip()
            in {
                "hard_source_background_repair",
                "runtime_source_background_repair",
                "source_context_replay",
                "regime_replay_with_timing_context",
                "bootstrap_or_watch",
                "timing_or_truth_wait",
            }
        }
    )
    active_p1 = sorted(set(active_p1) - set(no_current_exposure_source_suppressed_p1))
    active_quality_repair_icaos = sorted(set(active_p0) | set(active_p1) | set(source_blocked))
    background_quality_repair_icaos = sorted(
        set(background_source_repair)
        | set(source_gap_downgraded_from_p0)
        | set(source_gap_downgraded_from_p1)
        | set(timing_suppressed_p1)
        | set(historical_timing_suppressed_p0)
        | set(model_quality_only_suppressed_p0)
        | set(model_quality_only_timing_only_suppressed_p0)
        | set(preflip_not_selected_timing_suppressed_p0)
        | set(no_current_exposure_source_suppressed_p1)
    )

    active_p0_drilldown_live_rows = [
        row
        for row in active_p0_drilldown_rows
        if str(row.get("severity") or "").upper() == "P0"
        and str(row.get("icao") or "").strip().upper() in set(active_p0)
    ]

    return {
        "legacy_source_blocked": legacy_source_blocked,
        "source_summary": source_summary,
        "source_rows_by_icao": source_rows_by_icao,
        "source_present": source_present,
        "hard_source_repair": hard_source_repair,
        "source_blocked": source_blocked,
        "legacy_source_only": legacy_source_only,
        "legacy_source_block_policy_effect": legacy_source_block_policy_effect,
        "source_replay_watch": source_replay_watch,
        "background_source_repair": background_source_repair,
        "source_gap_downgraded_from_p0": source_gap_downgraded_from_p0,
        "source_gap_downgraded_from_p1": source_gap_downgraded_from_p1,
        "timing_suppressed_p1": timing_suppressed_p1,
        "timing_suppressed_p1_details": timing_suppressed_p1_details,
        "historical_timing_suppressed_p0": historical_timing_suppressed_p0,
        "model_quality_only_suppressed_p0": model_quality_only_suppressed_p0,
        "model_quality_only_timing_only_suppressed_p0": model_quality_only_timing_only_suppressed_p0,
        "preflip_not_selected_timing_suppressed_p0": preflip_not_selected_timing_suppressed_p0,
        "active_p0": active_p0,
        "active_p1": active_p1,
        "no_current_exposure_source_suppressed_p1": no_current_exposure_source_suppressed_p1,
        "active_quality_repair_icaos": active_quality_repair_icaos,
        "background_quality_repair_icaos": background_quality_repair_icaos,
        "active_repairs": len(active_quality_repair_icaos),
        "active_p0_drilldown_live_rows": active_p0_drilldown_live_rows,
    }
