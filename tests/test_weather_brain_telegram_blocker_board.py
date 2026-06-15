from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_telegram_blocker_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    preflip_rows: list[dict],
    gate_rows: list[dict] | None = None,
    source_reliability_rows: list[dict] | None = None,
) -> dict:
    preflip = tmp_path / "preflip.json"
    gate = tmp_path / "gate.json"
    source_reliability = tmp_path / "source_reliability.json"
    write_json(preflip, {"rows": preflip_rows})
    write_json(gate, {"rows": gate_rows or []})
    write_json(source_reliability, {"rows": source_reliability_rows or []})
    return board.build_payload(
        preflip_json=preflip,
        gate_audit_json=gate,
        source_reliability_json=source_reliability,
        generated_at_utc="2026-06-08T05:00:00+00:00",
    )


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "OPKC",
        "city": "Karachi",
        "local_date": "2026-06-08",
        "alert_status": "pre_flip_strong",
        "alert_score": 94,
        "telegram_alert_candidate": False,
        "review_alert_candidate": True,
        "entry_timing_state": "entry_window",
        "signal_state": {"status": "active"},
        "strategy_core_gate": "strategy_entry_window_watch",
        "strategy_alignment": {"strategy": "pre_peak_stall_upper_NO"},
        "candidate_next_bucket": 38,
        "market_comparison": {
            "candidate_core_probability": 0.23,
            "candidate_market_yes_price": 0.05,
            "candidate_market_verdict": "core_probability_too_low",
            "candidate_recent_lift_move": 0.005,
        },
        "strategy_core_blockers": ["core_probability_too_low"],
        "weather_trust_verdict": "weather_context_watch",
    }
    row.update(overrides)
    return row


def test_review_only_row_explains_core_gate_and_probability(tmp_path: Path) -> None:
    payload = build(tmp_path, preflip_rows=[preflip_row()])

    summary = payload["summary"]
    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert summary["review_only_rows"] == 1
    assert row["row_state"] == "review_only"
    assert "strategy_core_not_ready" in blockers
    assert "core_probability_too_low" in blockers
    assert row["primary_next_action"] == "repair upstream strategy/core confirmation before Telegram"
    assert "strategy_core_gate becomes strategy_core_ready" in row["telegram_unblock_criterion"]
    assert "candidate core probability clears Telegram threshold" in row["telegram_unblock_criterion"]


def test_non_money_lane_strategy_is_kept_out_of_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "post_peak_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.42,
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "strategy_not_money_lane" in blockers


def test_core_market_unconfirmed_review_only_has_explicit_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="EFHK",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.27552,
                    "candidate_market_yes_price": 0.0015,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "core_market_edge_unconfirmed" in blockers
    assert row["primary_next_action"] == "keep review-only until core_vs_market confirms the edge"


def test_telegram_ready_row_has_no_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.42,
                    "candidate_market_yes_price": 0.12,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    assert row["row_state"] == "telegram_ready"
    assert row["blockers"] == []
    assert row["telegram_unblock_criterion"] == "candidate already satisfies Telegram blocker checks"
    assert payload["summary"]["telegram_ready_rows"] == 1


def test_probability_overconfidence_gate_issue_blocks_telegram(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="LTFM",
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.64,
                    "candidate_market_yes_price": 0.22,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
        gate_rows=[
            {
                "icao": "LTFM",
                "issues": [
                    {
                        "issue_code": "telegram_probability_overconfidence_segment",
                        "severity": "P1",
                    }
                ],
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "gate_audit:telegram_probability_overconfidence_segment" in blockers
    assert "probability segment clears repair board" in row["telegram_unblock_criterion"]


def test_telegram_candidate_with_late_core_confidence_is_not_reported_as_ready(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="EGLC",
                telegram_alert_candidate=True,
                review_alert_candidate=False,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.41,
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_market_yes_price": 0.14,
                    "candidate_market_verdict": "core_market_edge_watch",
                },
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "candidate_core_not_ready" in blockers
    assert "candidate core confidence is no longer late/source-blocked" in row["telegram_unblock_criterion"]


def test_preheat_probability_surface_row_with_candidate_core_not_ready_stays_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="OPKC",
                city="Karachi",
                local_date="2026-06-14",
                alert_status="observe_only",
                alert_score=41,
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                candidate_next_bucket=36,
                candidate_bucket_market_comparison={
                    "candidate_core_probability": 0.224209,
                    "candidate_core_confidence": "core_blocked_late",
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.105,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.005,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                strategy_core_blockers=[],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "OPKC",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert "candidate_core_not_ready" in blockers
    assert row["model_quality_only"] is True


def test_review_only_low_core_bridge_is_not_reported_as_raw_core_probability_failure(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.054:0.242",
                ],
                market_comparison={
                    "candidate_core_probability": 0.242216,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.0545,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0325,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "fallback_probability_surface" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "fragile_weather_context" in blockers
    assert "review bridge either graduates on stronger probability/weather or stays review-only" in row["telegram_unblock_criterion"]
    assert "fresh model probability surface replaces fallback-only probability context" in row["telegram_unblock_criterion"]
    assert row["candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert row["model_quality_only"] is True


def test_review_only_low_core_bridge_can_be_inferred_without_reason_string(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                telegram_alert_candidate=False,
                review_alert_candidate=True,
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[],
                market_comparison={
                    "candidate_core_probability": 0.242216,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.0545,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0325,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "review_only"
    assert "fallback_probability_surface" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "fragile_weather_context" in blockers


def test_observe_only_late_context_row_surfaces_fallback_probability_runtime_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.435,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.03,
                    "market_compare_status": "market_watching_candidate",
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert row["candidate_probability_method"] == "fallback_forecast_bucket_normal"
    assert "fresh model/Herbie probability surface" in row["primary_next_action"]


def test_blocked_pre_flip_low_core_bridge_is_not_reported_as_raw_core_probability_failure(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KBKF",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                alert_status="pre_flip_strong",
                entry_timing_state="too_early_preheat",
                signal_state={"status": "active"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "core_edge:0.218",
                    "aligned_upper_no_low_core_bridge:0.025:0.244",
                ],
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_market_yes_price": 0.0255,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="supports_early_heating_path",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "blocked_pre_flip"
    assert "not_in_entry_window" in blockers
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "review bridge either graduates on stronger probability/weather or stays review-only" in row["telegram_unblock_criterion"]


def test_observe_only_weather_warns_row_is_reported_as_observe_blocked_not_review_bridge(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "core_edge:0.263",
                ],
                market_comparison={
                    "candidate_core_probability": 0.268156,
                    "candidate_market_yes_price": 0.005,
                    "candidate_market_verdict": "core_market_edge_unconfirmed",
                    "candidate_recent_lift_move": 0.0025,
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "not_active_pre_flip_shape" in blockers
    assert "signal_state_not_active" in blockers
    assert "not_in_entry_window" in blockers
    assert "core_market_edge_unconfirmed" in blockers
    assert "fragile_weather_context" in blockers
    assert "review_only_low_core_bridge" not in blockers
    assert row["preflip_model_quality_only"] is False
    assert row["model_quality_only"] is True


def test_observe_only_primary_probability_low_without_candidate_bucket_surfaces_core_probability_blocker(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 19},
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                },
                strategy_core_blockers=["no_strategy_bucket_alignment"],
                blockers=["primary_probability_low:0.269", "runner_too_close:0.095"],
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "core_probability_too_low" in blockers
    assert "fragile_weather_context" in blockers
    assert "missing_candidate_bucket" in blockers
    assert row["primary_next_action"] == "raise core probability quality before TG; do not bridge thin probability blindly"
    assert row["model_quality_only"] is False


def test_blocker_board_prefers_candidate_bucket_market_when_candidate_bucket_exists(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 18},
                candidate_next_bucket=18,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                },
                candidate_bucket_market_comparison={
                    "market_compare_status": "market_not_pricing_candidate_yet",
                    "candidate_core_probability": 0.195256,
                    "candidate_market_yes_price": 0.0405,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.038,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["candidate_bucket"] == 18
    assert row["candidate_core_probability"] == 0.195256
    assert row["candidate_market_yes_price"] == 0.0405
    assert "missing_candidate_price" not in blockers
    assert "core_market_not_confirming_strategy" in blockers


def test_bucket_hold_waiting_near_peak_late_context_row_surfaces_fragile_weather_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="bucket_hold_waiting_near_peak",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.548828,
                    "candidate_market_yes_price": 0.44,
                    "candidate_market_verdict": "core_market_edge_watch",
                    "candidate_recent_lift_move": 0.015,
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "not_active_pre_flip_shape" in blockers
    assert "signal_state_not_active" in blockers
    assert "not_in_entry_window" in blockers
    assert "fragile_weather_context" in blockers


def test_no_candidate_bucket_is_reported_as_missing_bucket_not_missing_price(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 72},
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert "missing_candidate_bucket" in blockers
    assert "missing_candidate_price" not in blockers


def test_source_blocked_row_surfaces_source_repair_instead_of_downstream_market_gaps(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_blocked_source"]},
                brain_verdict="brain_blocked_source",
                strategy_core_gate="weather_only_watch",
                strategy_alignment={
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 72,
                    "weather_brain_gate": "blocked_by_weather_brain_repair",
                },
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_repair_required" in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "repair source/runtime context before Telegram candidate selection"
    assert "source/runtime repair is cleared" in row["telegram_unblock_criterion"]


def test_non_hard_source_context_replay_uses_replay_blocker_not_hard_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="KLAX",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                signal_state={"status": "cancelled", "reasons": ["brain_context:brain_blocked_source"]},
                brain_verdict="brain_blocked_source",
                strategy_core_gate="weather_only_watch",
                strategy_alignment={
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 72,
                    "weather_brain_gate": "blocked_by_weather_brain_repair",
                },
                candidate_next_bucket=None,
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": 0.0005,
                },
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "KLAX",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "root_cause": "taf_missing",
                "recommended_action": "restore or confirm missing TAF context before strong candidate promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_context_replay" in blockers
    assert "source_repair_required" not in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "restore or confirm missing TAF context before strong candidate promotion"
    assert row["model_quality_only"] is False


def test_source_preference_review_ready_uses_review_blocker_not_replay_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy", "core_probability_too_low"],
            )
        ],
        source_reliability_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "source_context_replay",
                "resolution_class": "source_preference_review_ready",
                "next_evidence_gate": "operator_review_source_preference_keep_tg_suppressed",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_preference_review_ready" in blockers
    assert "source_context_replay" not in blockers
    assert "source_repair_required" not in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert row["primary_next_action"] == "operator_review_source_preference_keep_tg_suppressed"
    assert row["model_quality_only"] is False


def test_timing_wait_source_reliability_does_not_mask_core_quality_blockers(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="UUWW",
                strategy_core_gate="strategy_entry_window_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy", "core_probability_too_low"],
                market_comparison={
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_core_probability": 0.233491,
                    "candidate_core_confidence": "core_confidence_low",
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_market_yes_price": 0.385,
                },
                weather_trust_verdict="fragile_heating_path_weather_risk",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "UUWW",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "resolution_class": "timing_wait",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_context_replay" not in blockers
    assert "source_repair_required" not in blockers
    assert "source_preference_review_ready" not in blockers
    assert "core_market_not_confirming_strategy" in blockers
    assert "fallback_probability_surface" in blockers
    assert "core_probability_too_low" in blockers
    assert "fragile_weather_context" in blockers
    assert row["primary_next_action"] == (
        "refresh model/Herbie probability surface before treating this row as Telegram-ready"
    )


def test_runtime_source_background_repair_surfaces_source_blocker_before_missing_candidate_bucket(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled", "reasons": ["missing_primary_bucket"]},
                brain_verdict="brain_missing_bucket",
                strategy_core_gate="weather_only_watch",
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "market_compare_status": "no_candidate_bucket",
                    "candidate_core_probability": None,
                    "candidate_market_yes_price": None,
                    "candidate_market_verdict": None,
                    "primary_market_yes_price": None,
                },
                weather_trust_verdict="insufficient_weather_variables",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "runtime_source_background_repair",
                "root_cause": "stale_observation",
                "recommended_action": "restore freshness or keep city suppressed",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert "source_repair_required" in blockers
    assert "core_market_not_confirming_strategy" not in blockers
    assert "missing_candidate_bucket" not in blockers
    assert row["primary_next_action"] == "restore freshness or keep city suppressed"
    assert row["model_quality_only"] is False


def test_timing_or_truth_wait_prefers_source_reliability_action_for_primary_next_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                near_peak_confirmation_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 22},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.195256,
                    "candidate_market_yes_price": 0.415,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.0,
                },
                blockers=["bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fragile_weather_context" in blockers
    assert row["primary_next_action"] == "wait for fresh in-window context or repair stale observed support before promotion"


def test_model_quality_probability_blockers_override_background_source_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="HKO",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 32},
                strategy_core_blockers=["core_probability_too_low"],
                market_comparison={
                    "candidate_core_probability": 0.220296,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.595,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.0,
                },
                weather_trust_verdict="weather_context_watch",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "HKO",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "use documented support-only TAF bypass while keeping Telegram suppressed until city evidence is strict-clean",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "fallback_probability_surface" in blockers
    assert "core_probability_too_low" in blockers
    assert row["primary_next_action"] == "raise core probability quality before TG; do not bridge thin probability blindly"


def test_low_core_bridge_action_overrides_background_source_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="OPKC",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.19:0.243735",
                ],
                market_comparison={
                    "candidate_core_probability": 0.243735,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.19,
                    "candidate_market_verdict": "core_probability_too_low",
                    "candidate_recent_lift_move": 0.015,
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="weather_context_watch",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "OPKC",
                "source_hard_repair_required": False,
                "current_flow_block_type": "timing_or_truth_wait",
                "recommended_action": "wait for fresh in-window context or repair stale observed support before promotion",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "review_only_low_core_bridge" in blockers
    assert row["primary_next_action"] == (
        "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge"
    )


def test_hard_source_repair_action_overrides_low_core_bridge_action(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="watch_only",
                signal_state={"status": "cancelled"},
                strategy_core_gate="strategy_core_ready",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO"},
                strategy_core_blockers=[],
                strategy_core_reasons=[
                    "upper_no_soft_gate:runner_visible_but_brain_uncertain",
                    "aligned_upper_no_low_core_bridge:0.177:0.202277",
                ],
                market_comparison={
                    "candidate_core_probability": 0.202277,
                    "candidate_probability_method": "fallback_forecast_bucket_normal",
                    "candidate_market_yes_price": 0.177,
                    "candidate_market_verdict": "core_probability_too_low",
                    "market_compare_status": "market_not_pricing_candidate_yet",
                },
                weather_trust_verdict="weather_warns_against_bucket_chase",
            )
        ],
        source_reliability_rows=[
            {
                "icao": "SBGR",
                "source_hard_repair_required": True,
                "current_flow_block_type": "hard_source_background_repair",
                "root_cause": "taf_conflict",
                "next_action": "resolve TAF vs observed heating path before bucket judgment",
            }
        ],
    )

    row = payload["rows"][0]
    blockers = [item["blocker"] for item in row["blockers"]]
    assert blockers[0] == "source_repair_required"
    assert "review_only_low_core_bridge" in blockers
    assert row["primary_next_action"] == "resolve TAF vs observed heating path before bucket judgment"


def test_observe_only_late_context_near_peak_shadow_keeps_fragile_weather_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="observe_only",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="too_early_preheat",
                near_peak_confirmation_state="waiting_near_peak_confirmation",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "pre_peak_stall_upper_NO", "strategy_bucket": 22},
                strategy_core_blockers=["core_market_not_confirming_strategy"],
                market_comparison={
                    "candidate_core_probability": 0.182943,
                    "candidate_market_yes_price": 0.42,
                    "candidate_market_verdict": "core_context_only",
                    "candidate_recent_lift_move": 0.0,
                },
                blockers=["bucket_hold_waiting_near_peak:temp_near_max,core_stable,no_clear_weather_upside"],
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "core_market_not_confirming_strategy" in blockers
    assert "fragile_weather_context" in blockers
    assert row["model_quality_only"] is True


def test_market_already_moved_row_is_not_model_quality_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip_rows=[
            preflip_row(
                icao="SBGR",
                alert_status="bucket_hold_strong",
                telegram_alert_candidate=False,
                review_alert_candidate=False,
                entry_timing_state="late_hold",
                signal_state={"status": "cancelled"},
                strategy_core_gate="weather_only_watch",
                strategy_alignment={"strategy": "printed_bucket_market_lag_v2"},
                strategy_core_blockers=[],
                market_comparison={
                    "candidate_core_probability": 0.48885,
                    "candidate_probability_method": "herbie_probability_surface",
                    "candidate_market_yes_price": 0.997,
                    "candidate_market_verdict": "after_fact_price",
                    "candidate_recent_lift_move": 0.147,
                },
                weather_trust_verdict="late_weather_context_only",
            )
        ],
    )

    row = payload["rows"][0]
    blockers = {item["blocker"] for item in row["blockers"]}
    assert row["row_state"] == "observe_blocked"
    assert "market_already_moved" in blockers
    assert row["model_quality_only"] is False
