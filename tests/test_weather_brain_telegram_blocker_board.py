from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_telegram_blocker_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, preflip_rows: list[dict], gate_rows: list[dict] | None = None) -> dict:
    preflip = tmp_path / "preflip.json"
    gate = tmp_path / "gate.json"
    write_json(preflip, {"rows": preflip_rows})
    write_json(gate, {"rows": gate_rows or []})
    return board.build_payload(
        preflip_json=preflip,
        gate_audit_json=gate,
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
    assert row["row_state"] == "telegram_ready"
    assert "gate_audit:telegram_probability_overconfidence_segment" in blockers
    assert "probability segment clears repair board" in row["telegram_unblock_criterion"]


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
    assert "review_only_low_core_bridge" in blockers
    assert "core_probability_too_low" not in blockers
    assert "fragile_weather_context" in blockers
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
