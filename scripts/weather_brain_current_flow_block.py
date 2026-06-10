"""Current-flow block classifier for weather-brain source drilldown.

Pure helper extracted from the runner-facing source reliability board. It maps
root-cause context to operator-facing flow-block labels only; it does not
change source policy, Telegram readiness, paper permissions, or live gates.
"""

from __future__ import annotations

from typing import Any, Mapping


def current_flow_block_detail(
    *,
    root_cause_name: str,
    detail: Mapping[str, Any],
    hard_source: bool,
) -> dict[str, str]:
    if hard_source:
        return {
            "current_flow_block_type": "hard_source_repair",
            "current_flow_interpretation": "data/source repair is an active hard blocker before any strict/TG promotion",
        }
    if root_cause_name in {"late_context_conflict", "intraday_pending_bucket"}:
        return {
            "current_flow_block_type": "timing_or_truth_wait",
            "current_flow_interpretation": "current row is waiting for fresh timing/truth context, not a hard source repair",
        }
    if root_cause_name == "nocturnal_daymax_taf_nowcast_conflict":
        day_state = str(detail.get("day_state") or "").lower()
        temperature_phase = str(detail.get("temperature_phase") or "").lower()
        if day_state in {"pre_sunrise", "building", "preheat"} or temperature_phase in {
            "pre_sunrise",
            "morning_build",
        }:
            return {
                "current_flow_block_type": "regime_replay_with_timing_context",
                "current_flow_interpretation": "nocturnal daymax needs replay, but current flow should be read as timing/regime context rather than a hard source outage",
            }
        return {
            "current_flow_block_type": "regime_replay_required",
            "current_flow_interpretation": "nocturnal daymax regime replay is required before strict/TG promotion",
        }
    if root_cause_name in {"nowcast_conflict", "taf_conflict", "taf_missing", "taf_observed_source_divergence"}:
        return {
            "current_flow_block_type": "source_context_replay",
            "current_flow_interpretation": "source context must be replayed or restored before strict/TG promotion",
        }
    if root_cause_name == "taf_context_bypass_recorded":
        return {
            "current_flow_block_type": "bootstrap_or_watch",
            "current_flow_interpretation": "TAF absence is documented as support-only optional for this city; keep shadow/watch until forward settlement evidence confirms the bypass",
        }
    if root_cause_name == "post_peak_forecast_above_daymax_conflict":
        return {
            "current_flow_block_type": "closeout_replay",
            "current_flow_interpretation": "post-peak closeout replay is required before promotion",
        }
    return {
        "current_flow_block_type": "bootstrap_or_watch",
        "current_flow_interpretation": "insufficient evidence for promotion; keep in watch/shadow mode",
    }
