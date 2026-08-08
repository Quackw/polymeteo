from __future__ import annotations

import json
from pathlib import Path

from core.early_tail_value_shadow_v1 import build_board, classify_alternative


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads(
    (ROOT / "config/early_tail_value_shadow_v1.json").read_text()
)


def ksfo_event() -> dict:
    event = {
        "station": "KSFO",
        "market_date": "2026-08-07",
        "decision_evidence": {
            "station": "KSFO",
            "local_date": "2026-08-07",
            "event_slug": "highest-temperature-in-san-francisco-on-august-7-2026",
            "capture_generation_id": "generation-ksfo",
            "source_integrity": {"status": "PROVEN"},
            "timing_passport": {"status": "causal_available"},
            "alternatives": {
                "higher_step_1_yes": {
                    "side": "YES",
                    "bucket_label": "66",
                    "weather_probability": 0.03821561,
                    "quote": {
                        "capture_generation_id": "generation-ksfo",
                        "best_ask": 0.03,
                        "best_bid": 0.01,
                        "spread": 0.02,
                        "ask_depth_usd": 4843.6221,
                        "bid_depth_usd": 5.4,
                    },
                    "execution": {
                        "entry_execution_status": "executable",
                        "two_sided_book_status": "executable",
                        "average_executable_ask": 0.03,
                        "best_bid": 0.01,
                        "spread": 0.02,
                        "ask_depth_usd": 4843.6221,
                        "bid_depth_usd": 5.4,
                        "stake_usd": 1.0,
                        "shares": 33.33333333,
                        "entry_fee_usd": 0.0485,
                    },
                }
            },
        },
    }
    alternatives = event["decision_evidence"]["alternatives"]
    for role, side, label in (
        ("current_yes", "YES", "≤65"),
        ("current_no", "NO", "≤65"),
        ("higher_step_2_yes", "YES", "68"),
    ):
        alternatives[role] = {
            "side": side,
            "bucket_label": label,
            "weather_probability": 0.20,
            "quote": {
                "capture_generation_id": "generation-ksfo",
                "best_ask": 0.20,
                "best_bid": 0.18,
            },
            "execution": {
                "entry_execution_status": "executable",
                "two_sided_book_status": "executable",
                "average_executable_ask": 0.20,
                "best_bid": 0.18,
                "stake_usd": 1.0,
                "shares": 5.0,
                "entry_fee_usd": 0.04,
            },
        }
    return event


def test_ksfo_is_research_candidate_but_not_strong_without_uncertainty_proof() -> None:
    row = classify_alternative(ksfo_event(), "higher_step_1_yes", CONTRACT)

    assert row["tail_definition_matched"] is True
    assert row["research_candidate"] is True
    assert row["strong_research_candidate"] is False
    assert row["tier"] == "RESEARCH_CANDIDATE"
    assert row["break_even_win_probability"] == 0.031455
    assert row["point_estimate_edge"] == 0.00676061
    assert "probability_lower_bound_edge_not_proven" in row["missing_evidence"]
    assert "station_lead_time_calibration_not_proven" in row["missing_evidence"]
    assert row["monetary_permission"] is False
    assert row["decision_influence"] is False


def test_strong_candidate_requires_lower_bound_and_station_lead_time_calibration() -> None:
    event = ksfo_event()
    event["decision_evidence"]["probability_calibration"] = {
        "station_lead_time_status": "PROVEN"
    }
    row = classify_alternative(
        event,
        "higher_step_1_yes",
        CONTRACT,
        probability_lower_bound=0.04,
    )

    assert row["tier"] == "STRONG_RESEARCH_CANDIDATE"
    assert row["strong_research_candidate"] is True
    assert row["monetary_permission"] is False


def test_every_alternative_is_retained_even_outside_tail_cohort() -> None:
    event = ksfo_event()

    board = build_board([event], CONTRACT)

    assert board["summary"] == {
        "events": 1,
        "observations": 4,
        "tail_observations": 1,
        "research_candidates": 1,
        "strong_research_candidates": 0,
    }
    assert {row["tier"] for row in board["observations"]} == {
        "RESEARCH_CANDIDATE",
        "OUTSIDE_TAIL_COHORT",
    }
    assert all(row["decision_influence"] is False for row in board["observations"])


def test_current_no_is_retained_but_not_admitted_to_exact_bucket_tail_cohort() -> None:
    event = ksfo_event()
    current_no = event["decision_evidence"]["alternatives"]["current_no"]
    current_no["weather_probability"] = 0.02
    current_no["execution"]["average_executable_ask"] = 0.01

    row = classify_alternative(event, "current_no", CONTRACT)

    assert row["side"] == "NO"
    assert row["tail_definition_matched"] is False
    assert row["tier"] == "OUTSIDE_TAIL_COHORT"
    assert row["all_observations_retained"] is True


def test_research_candidate_requires_all_four_books_from_same_generation() -> None:
    event = ksfo_event()
    event["decision_evidence"]["alternatives"]["current_no"]["quote"][
        "capture_generation_id"
    ] = "other-generation"

    row = classify_alternative(event, "higher_step_1_yes", CONTRACT)

    assert row["tier"] == "OBSERVATION_ONLY"
    assert "same_generation_four_books_not_proven" in row["missing_evidence"]


def test_forward_score_wrapper_preserves_ksfo_classification() -> None:
    direct = ksfo_event()
    wrapped = {
        "station": "KSFO",
        "market_date": "2026-08-07",
        "event": direct["decision_evidence"],
        "score": {"status": "scored", "won": True},
    }

    row = classify_alternative(wrapped, "higher_step_1_yes", CONTRACT)

    assert row["station"] == "KSFO"
    assert row["local_date"] == "2026-08-07"
    assert row["bucket_label"] == "66"
    assert row["tier"] == "RESEARCH_CANDIDATE"
    assert row["monetary_permission"] is False


def test_missing_bid_or_source_never_becomes_research_candidate() -> None:
    event = ksfo_event()
    alternative = event["decision_evidence"]["alternatives"]["higher_step_1_yes"]
    alternative["execution"]["two_sided_book_status"] = "entry_only"
    alternative["execution"]["best_bid"] = None
    event["decision_evidence"]["source_integrity"] = {"status": "NO_EVIDENCE"}

    row = classify_alternative(event, "higher_step_1_yes", CONTRACT)

    assert row["tail_definition_matched"] is True
    assert row["tier"] == "OBSERVATION_ONLY"
    assert "two_sided_book_not_proven" in row["missing_evidence"]
    assert "source_integrity_not_proven" in row["missing_evidence"]
    assert row["monetary_permission"] is False
