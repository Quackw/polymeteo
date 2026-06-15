"""Lane exposure classifier for weather-brain source reliability drilldown.

Pure helper extracted from the runner-facing source reliability board. It only
classifies whether source repair touches active paper/strict/TG lanes.
"""

from __future__ import annotations

from typing import Any, Mapping


CANONICAL_TIMING_BLOCK_STATUSES = {
    "post_close_block",
    "late_watch_only",
    "preheat_wait",
    "preheat_watch_only",
}


def _listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.replace(";", "|").split("|") if part.strip()]


def lane_exposure_detail(
    *,
    hard_source: bool,
    paper_rows: list[Mapping[str, Any]],
    strict_rows: list[Mapping[str, Any]],
    tg_row: Mapping[str, Any],
    city_timing_row: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Describe whether a source repair is currently touching paper/TG flow.

    This is diagnostic only. A city can have a real source repair while not
    being an active strict-paper or Telegram exposure because timing/gate/policy
    already suppresses the row upstream.
    """

    paper_permissions = {
        str(row.get("paper_permission") or "")
        for row in paper_rows
        if str(row.get("paper_permission") or "")
    }
    paper_timing_labels = {
        str(row.get("paper_timing_label") or "")
        for row in paper_rows
        if str(row.get("paper_timing_label") or "")
    }
    strict_blockers: list[str] = []
    strict_timing_labels: set[str] = set()
    for row in strict_rows:
        strict_timing_labels.add(str(row.get("paper_timing_label") or ""))
        blockers = row.get("blockers")
        if isinstance(blockers, list):
            strict_blockers.extend(str(item) for item in blockers if str(item))
        else:
            strict_blockers.extend(_listify(blockers))
    strict_blocker_set = sorted(set(strict_blockers))
    tg_blockers = tg_row.get("blockers")
    tg_blocker_names: list[str] = []
    if isinstance(tg_blockers, list):
        for item in tg_blockers:
            if isinstance(item, Mapping):
                blocker = item.get("blocker")
                if blocker:
                    tg_blocker_names.append(str(blocker))
            elif item:
                tg_blocker_names.append(str(item))

    city_timing = city_timing_row or {}
    city_timing_status = str(city_timing.get("timing_status") or "")
    city_timing_recommended_action = str(city_timing.get("recommended_action") or "")
    canonical_timing_blocks_active_exposure = city_timing_status in CANONICAL_TIMING_BLOCK_STATUSES

    strict_candidate_exposed = any(not row.get("blockers") for row in strict_rows)
    paper_supported_exposed = any(
        str(row.get("paper_permission") or "") in {"paper_sim_weather_supported", "paper_sim_weather_supported_soft"}
        and str(row.get("paper_outcome") or "") in {"", "paper_pending_truth"}
        for row in paper_rows
    )
    tg_row_state = str(tg_row.get("row_state") or "")
    tg_candidate_exposed = tg_row_state in {
        "telegram_candidate",
        "selected",
        "strict_paper_candidate",
        "send_ready",
    }

    if tg_candidate_exposed:
        exposure_state = "telegram_candidate_exposed"
    elif strict_candidate_exposed:
        exposure_state = "strict_signal_candidate_exposed"
    elif canonical_timing_blocks_active_exposure and (strict_rows or paper_rows):
        exposure_state = "strict_blocked_by_timing"
    elif paper_supported_exposed:
        exposure_state = "paper_supported_exposed"
    elif strict_rows and (
        any(str(label).startswith("late") or label == "too_late_entry" for label in strict_timing_labels)
        or any(str(blocker).startswith("late_timing") or blocker == "late_local_time_for_tg_watch" for blocker in strict_blocker_set)
    ):
        exposure_state = "strict_blocked_by_timing"
    elif strict_rows:
        exposure_state = "strict_blocked_by_gate_or_policy"
    elif paper_rows:
        exposure_state = "paper_blocked_by_signal_or_timing"
    else:
        exposure_state = "no_current_lane_exposure"

    active_lane_exposure = exposure_state in {
        "telegram_candidate_exposed",
        "strict_signal_candidate_exposed",
        "paper_supported_exposed",
    }
    if hard_source and active_lane_exposure:
        source_alert_scope = "active_lane_source_blocker"
    elif hard_source:
        source_alert_scope = "quality_repair_no_current_signal_exposure"
    else:
        source_alert_scope = "watch_or_advisory_no_hard_source"

    return {
        "current_lane_exposure_state": exposure_state,
        "source_alert_scope": source_alert_scope,
        "active_lane_exposure": active_lane_exposure,
        "paper_row_count": len(paper_rows),
        "strict_signal_row_count": len(strict_rows),
        "paper_permissions_seen": sorted(paper_permissions),
        "paper_timing_labels_seen": sorted(label for label in paper_timing_labels if label),
        "city_timing_status": city_timing_status or None,
        "city_timing_recommended_action": city_timing_recommended_action or None,
        "city_timing_blocks_active_exposure": canonical_timing_blocks_active_exposure,
        "strict_blockers_seen": strict_blocker_set,
        "telegram_row_state": tg_row_state or None,
        "telegram_blockers_seen": sorted(set(tg_blocker_names)),
    }
