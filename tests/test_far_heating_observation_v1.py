from __future__ import annotations

import json
from pathlib import Path

from core.far_heating_observation_v1 import build_far_heating_board, observe_far_bucket


ROOT = Path(__file__).resolve().parents[1]


def tokyo_event() -> dict:
    return {
        "station": "RJTT",
        "local_date": "2026-08-20",
        "event_slug": "highest-temperature-in-tokyo-on-august-20-2026",
        "signal_generation_id": "rjtt-20260820-30c",
        "authority_generation_id": "rjtt-authority-30c",
        "signal_observed_at_utc": "2026-08-20T03:03:00Z",
        "reached_bucket_c": 30,
        "local_day_phase": "BEFORE_EXPECTED_PEAK_WINDOW",
        "minutes_to_expected_peak": 100,
        "remaining_heat_low_c": 1.2,
        "remaining_heat_median_c": 2.6,
        "remaining_heat_high_c": 4.1,
        "heating_path": [
            {"observed_at_utc": "2026-08-19T22:43:00Z", "temperature_c": 28},
            {"observed_at_utc": "2026-08-20T00:13:00Z", "temperature_c": 29},
            {"observed_at_utc": "2026-08-20T03:03:00Z", "temperature_c": 30},
        ],
        "cohort_type": "HISTORICAL_DIAGNOSTIC",
    }


def candidate(bucket: int, *, ask: float, probability: float) -> dict:
    shares = 1.0 / ask
    return {
        "side": "YES",
        "bucket_c": bucket,
        "token_id": f"token-rjtt-{bucket}",
        "weather_probability": probability,
        "quote": {
            "capture_generation_id": "rjtt-20260820-30c",
            "best_ask": ask,
            "best_bid": max(ask - 0.02, 0),
            "ask_ladder": [[ask, shares]],
            "bid_ladder": [[max(ask - 0.02, 0), shares]],
        },
        "execution": {
            "entry_execution_status": "executable",
            "average_executable_ask": ask,
            "shares": shares,
            "stake_usd": 1.0,
            "entry_fee_usd": 0.0,
            "total_paper_cost_usd": 1.0,
        },
    }


def test_tokyo_30_to_33_is_retained_as_proven_observation_only() -> None:
    row = observe_far_bucket(tokyo_event(), candidate(33, ask=0.16, probability=0.2245))

    assert row["distance_degrees"] == 3
    assert row["heating_path_status"] == "PROVEN"
    assert row["market_evidence_status"] == "PROVEN"
    assert row["evidence_grade"] == "PROVEN"
    assert row["status"] == "OBSERVATION_ONLY"
    assert row["price_used_for_selection"] is False
    assert row["eligible_for_profit_proof"] is False
    assert row["monetary_permission"] is False
    assert row["decision_influence"] is False


def test_exact_next_is_rejected_from_far_layer_without_blocking_paper() -> None:
    row = observe_far_bucket(tokyo_event(), candidate(31, ask=0.23, probability=0.24))

    assert row["status"] == "RECEIPT_ERROR"
    assert "candidate_is_not_farther_than_exact_next" in row["errors"]
    assert row["fail_open_for_paper_entry"] is True
    assert row["new_economic_entries"] is False


def test_plateau_does_not_receive_proven_heating_path_grade() -> None:
    event = tokyo_event()
    event["heating_path"][-1]["temperature_c"] = 29
    event["reached_bucket_c"] = 29

    row = observe_far_bucket(event, candidate(33, ask=0.16, probability=0.2245))

    assert row["heating_path_status"] == "NO_EVIDENCE"
    assert "heating_path_not_strictly_increasing" in row["heating_path_reasons"]
    assert row["status"] == "OBSERVATION_ONLY"
    assert row["evidence_grade"] == "PARTIAL"


def test_all_far_candidates_are_retained_without_canonical_selection() -> None:
    board = build_far_heating_board(
        tokyo_event(),
        [candidate(32, ask=0.18, probability=0.2738), candidate(33, ask=0.16, probability=0.2245)],
    )

    assert board["summary"] == {
        "candidates_seen": 2,
        "observations_retained": 2,
        "unique_observations": 2,
        "receipt_errors": 0,
        "proven_observations": 2,
    }
    assert board["canonical_selection"] is None
    assert board["economic_owner"] is None
    assert board["decision_influence"] is False


def test_forward_profit_eligibility_requires_explicit_boundary() -> None:
    event = tokyo_event()
    event["cohort_type"] = "FORWARD"
    without_boundary = observe_far_bucket(event, candidate(33, ask=0.16, probability=0.2245))
    event["after_activation_boundary"] = True
    after_boundary = observe_far_bucket(event, candidate(33, ask=0.16, probability=0.2245))

    assert without_boundary["eligible_for_profit_proof"] is False
    assert after_boundary["eligible_for_profit_proof"] is True


def test_observation_identity_is_idempotent() -> None:
    first = observe_far_bucket(tokyo_event(), candidate(33, ask=0.16, probability=0.2245))
    second = observe_far_bucket(tokyo_event(), candidate(33, ask=0.10, probability=0.30))

    assert first["observation_id"] == second["observation_id"]


def test_contract_is_not_activated_and_has_no_monetary_permissions() -> None:
    contract = json.loads(
        (ROOT / "config/far_heating_observation_v1.json").read_text()
    )

    assert contract["activation"]["status"] == "NOT_ACTIVATED"
    assert contract["safety"] == {
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "fail_open_for_paper_entry": True,
        "canonical_owner": False,
        "new_economic_entries": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
