"""Pure watchlist summary helpers for the go/no-go control board."""

from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence


def build_current_money_lane_watch_focus(
    money_lane_watchlist: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    return [
        {
            "icao": item["icao"],
            "strategy": item["strategy"],
            "local_date": item["local_date"],
            "control_primary_blocker_class": item["control_primary_blocker_class"],
            "control_primary_next_action": item["control_primary_next_action"],
            "control_secondary_blockers": item["control_secondary_blockers"],
            "post_timing_primary_blocker_class": item.get("post_timing_primary_blocker_class"),
            "post_timing_primary_next_action": item.get("post_timing_primary_next_action"),
            "post_timing_secondary_blockers": item.get("post_timing_secondary_blockers"),
            **(
                {
                    "post_timing_deferred_repair_class": item.get("post_timing_deferred_repair_class"),
                    "post_timing_deferred_repair_next_action": item.get("post_timing_deferred_repair_next_action"),
                }
                if str(item.get("post_timing_deferred_repair_class") or "").strip()
                else {}
            ),
        }
        for item in money_lane_watchlist
    ]


def current_detail_class(item: Mapping[str, Any]) -> str:
    control_class = str(item.get("control_primary_blocker_class") or "unknown")
    if control_class == "strict_review_gate_block":
        return (
            str(item.get("timing_allowed_failure_class") or "").strip()
            or str(item.get("timing_allowed_core_repair_class") or "").strip()
            or control_class
        )
    return control_class


def summarize_money_lane_watch(
    *,
    money_lane_watchlist: Sequence[Mapping[str, Any]],
    current_money_lane_watch_focus: Sequence[Mapping[str, Any]],
    source_gap_downgraded_from_p0: Sequence[str],
    source_gap_downgraded_from_p1: Sequence[str],
    source_replay_watch: Sequence[str],
    background_quality_repair_icaos: Sequence[str],
    strict_active_effective_flow_icaos: Sequence[str],
) -> dict[str, Any]:
    current_primary_counts = dict(
        Counter(str(item.get("control_primary_blocker_class") or "unknown") for item in current_money_lane_watch_focus)
    )
    current_detail_counts = dict(Counter(current_detail_class(item) for item in money_lane_watchlist))
    model_quality_only_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_current_primary_counts = dict(
        Counter(
            str(item.get("control_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_current_detail_counts = dict(
        Counter(
            current_detail_class(item)
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_upstream_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_suppressed_current_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
            and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_suppressed_override_reason_counts = dict(
        Counter(
            str(item.get("telegram_model_quality_only_override_reason") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
        )
    )
    source_first_strategy_without_bucket_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if bool(item.get("source_first_strategy_without_bucket"))
            and str(item.get("icao") or "").strip()
        }
    )
    source_first_strategy_without_bucket_primary_counts = dict(
        Counter(
            str(item.get("control_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if bool(item.get("source_first_strategy_without_bucket"))
        )
    )
    model_quality_only_suppressed_post_timing_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
                "timing_watch_only_wait",
            }
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
            and str(item.get("icao") or "").strip()
        }
    )
    post_timing_watch_focus = [
        item
        for item in current_money_lane_watch_focus
        if str(item.get("control_primary_blocker_class") or "") in {
            "timing_preheat_wait",
            "timing_waiting_near_peak_confirmation",
            "timing_watch_only_wait",
        }
    ]
    post_timing_primary_counts = dict(
        Counter(str(item.get("post_timing_primary_blocker_class") or "unknown") for item in post_timing_watch_focus)
    )
    post_timing_secondary_blocker_counts = dict(
        Counter(
            str(blocker)
            for item in post_timing_watch_focus
            for blocker in (item.get("post_timing_secondary_blockers") or [])
            if str(blocker)
        )
    )
    post_timing_secondary_blocker_set_counts = dict(
        Counter(
            "|".join(str(blocker) for blocker in (item.get("post_timing_secondary_blockers") or []))
            for item in post_timing_watch_focus
            if item.get("post_timing_secondary_blockers")
        )
    )
    post_timing_repair_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in post_timing_watch_focus
            if str(item.get("post_timing_primary_blocker_class") or "") not in {
                "",
                "pure_timing_wait",
                "source_policy_shadow_wait_after_window",
            }
            and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_watch_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
                "timing_watch_only_wait",
            }
            if bool(item.get("telegram_model_quality_only")) and str(item.get("icao") or "").strip()
        }
    )
    model_quality_only_post_timing_primary_counts = dict(
        Counter(
            str(item.get("post_timing_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
                "timing_watch_only_wait",
            }
            if bool(item.get("telegram_model_quality_only"))
        )
    )
    model_quality_only_suppressed_post_timing_primary_counts = dict(
        Counter(
            str(item.get("post_timing_primary_blocker_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("control_primary_blocker_class") or "") in {
                "timing_preheat_wait",
                "timing_waiting_near_peak_confirmation",
                "timing_watch_only_wait",
            }
            if bool(item.get("telegram_model_quality_only_upstream"))
            and not bool(item.get("telegram_model_quality_only"))
        )
    )
    strategy_not_selected_deferred_repair_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in money_lane_watchlist
            if str(item.get("post_timing_primary_blocker_class") or "")
            == "strategy_not_selected_by_preflip_alignment"
            if str(item.get("post_timing_deferred_repair_class") or "").strip()
            and str(item.get("icao") or "").strip()
        }
    )
    strategy_not_selected_deferred_repair_counts = dict(
        Counter(
            str(item.get("post_timing_deferred_repair_class") or "unknown")
            for item in money_lane_watchlist
            if str(item.get("post_timing_primary_blocker_class") or "")
            == "strategy_not_selected_by_preflip_alignment"
            if str(item.get("post_timing_deferred_repair_class") or "").strip()
        )
    )
    pure_timing_wait_icaos = sorted(
        {
            str(item.get("icao") or "").strip().upper()
            for item in post_timing_watch_focus
            if str(item.get("post_timing_primary_blocker_class") or "") == "pure_timing_wait"
            and str(item.get("icao") or "").strip()
        }
    )
    money_lane_watch_zero_reason: str | None = None
    money_lane_watch_zero_upstream_icaos: list[str] = []
    money_lane_watch_zero_next_action: str | None = None
    if not money_lane_watchlist:
        downgraded_source_watch = sorted(set(source_gap_downgraded_from_p0) | set(source_gap_downgraded_from_p1))
        if downgraded_source_watch:
            money_lane_watch_zero_reason = "upstream_source_replay_watch_before_strict_row"
            money_lane_watch_zero_upstream_icaos = downgraded_source_watch
            money_lane_watch_zero_next_action = (
                "repair source replay and candidate-bucket formation before expecting strict current money-lane watch rows"
            )
        elif source_replay_watch:
            money_lane_watch_zero_reason = "upstream_source_replay_watch_before_strict_row"
            money_lane_watch_zero_upstream_icaos = list(source_replay_watch)
            money_lane_watch_zero_next_action = (
                "repair source replay and candidate-bucket formation before expecting strict current money-lane watch rows"
            )
        elif background_quality_repair_icaos:
            money_lane_watch_zero_reason = "background_quality_repairs_before_current_money_lane_watch"
            money_lane_watch_zero_upstream_icaos = list(background_quality_repair_icaos)
            money_lane_watch_zero_next_action = (
                "clear background quality repairs or wait for a fresh local entry window before expecting current money-lane watch rows"
            )
        elif strict_active_effective_flow_icaos:
            money_lane_watch_zero_reason = "active_strict_effective_flow_repairs_before_current_money_lane_watch"
            money_lane_watch_zero_upstream_icaos = list(strict_active_effective_flow_icaos)
            money_lane_watch_zero_next_action = (
                "repair active strict flow blockers before expecting current money-lane watch rows"
            )
        else:
            money_lane_watch_zero_reason = "no_current_money_lane_watch_rows"
            money_lane_watch_zero_next_action = (
                "wait for a fresh strict/watch-capable money-lane row or rebuild upstream boards if this remains empty unexpectedly"
            )

    return {
        "current_money_lane_watch_focus": current_money_lane_watch_focus,
        "current_primary_counts": current_primary_counts,
        "current_detail_counts": current_detail_counts,
        "model_quality_only_current_icaos": model_quality_only_current_icaos,
        "model_quality_only_current_primary_counts": model_quality_only_current_primary_counts,
        "model_quality_only_current_detail_counts": model_quality_only_current_detail_counts,
        "model_quality_only_upstream_current_icaos": model_quality_only_upstream_current_icaos,
        "model_quality_only_suppressed_current_icaos": model_quality_only_suppressed_current_icaos,
        "model_quality_only_suppressed_override_reason_counts": model_quality_only_suppressed_override_reason_counts,
        "source_first_strategy_without_bucket_icaos": source_first_strategy_without_bucket_icaos,
        "source_first_strategy_without_bucket_primary_counts": source_first_strategy_without_bucket_primary_counts,
        "model_quality_only_suppressed_post_timing_icaos": model_quality_only_suppressed_post_timing_icaos,
        "post_timing_watch_focus": post_timing_watch_focus,
        "post_timing_primary_counts": post_timing_primary_counts,
        "post_timing_secondary_blocker_counts": post_timing_secondary_blocker_counts,
        "post_timing_secondary_blocker_set_counts": post_timing_secondary_blocker_set_counts,
        "post_timing_repair_icaos": post_timing_repair_icaos,
        "model_quality_only_watch_icaos": model_quality_only_watch_icaos,
        "model_quality_only_post_timing_primary_counts": model_quality_only_post_timing_primary_counts,
        "model_quality_only_suppressed_post_timing_primary_counts": model_quality_only_suppressed_post_timing_primary_counts,
        "strategy_not_selected_deferred_repair_icaos": strategy_not_selected_deferred_repair_icaos,
        "strategy_not_selected_deferred_repair_counts": strategy_not_selected_deferred_repair_counts,
        "pure_timing_wait_icaos": pure_timing_wait_icaos,
        "money_lane_watch_zero_reason": money_lane_watch_zero_reason,
        "money_lane_watch_zero_upstream_icaos": money_lane_watch_zero_upstream_icaos,
        "money_lane_watch_zero_next_action": money_lane_watch_zero_next_action,
    }
