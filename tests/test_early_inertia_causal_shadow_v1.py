from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work.build_early_inertia_causal_shadow_v1 import (
    SAFETY,
    digest,
    initialize_state,
    load_contract,
    process_generation,
    validate_state,
)


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = ROOT / "config/early_inertia_causal_shadow_v1.json"


def authority(generation: str, generated: datetime, *, verdict: str = "GREEN") -> dict:
    allowed = verdict == "GREEN"
    return {
        "schema_version": "weather_source_authority_audit_v1",
        "generated_at_utc": generated.isoformat(),
        "capture_generation_id": generation,
        "rows": [
            {
                "station": "TEST",
                "local_date": "2026-08-15",
                "event_slug": "highest-temperature-in-test-on-august-15-2026",
                "verdict": verdict,
                "new_positive_paper_entry_allowed": allowed,
                "source_authority": {
                    "authorized_max_c": 21.0,
                    "basis": "wu_intraday_settlement_station",
                    "source_conflict": False,
                    "potential_stale_source_conflict": False,
                },
            }
        ],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "live_changed": False,
            "risk_changed": False,
            "orders_sent": False,
            "telegram_sent": False,
        },
    }


def quote(generation: str, captured: datetime, side: str, low: float, high: float, *, probability: float = 0.0) -> dict:
    average = 0.05 if side == "NO" and low == 21.5 else 0.50
    shares = 1.0 / average
    return {
        "side": side,
        "bucket_label": str(round((low + high) / 2)),
        "bucket_market_unit": round((low + high) / 2),
        "bucket_interval_c": {"low": low, "high": high},
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
        "token_id": f"{side}-{low}-{high}",
        "book_hash": f"book-{generation}-{side}-{low}",
        "best_ask": average,
        "ask_depth_usd": 100.0,
        "order_min_size": 5.0,
        "fill_1usd": {
            "fully_filled": True,
            "cost_usd": 1.0,
            "avg_price": average,
            "shares": shares,
        },
        "probability": probability,
    }


def atomic(generation: str, captured: datetime, probability: float, *, current_temp: float = 20.0) -> dict:
    ladder = []
    for low, high in ((19.5, 20.5), (20.5, 21.5), (21.5, 22.5), (22.5, 23.5)):
        ladder.append(quote(generation, captured, "YES", low, high))
        ladder.append(quote(generation, captured, "NO", low, high))
    return {
        "schema_version": "atomic_probability_passport_v1",
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
        "events": [
            {
                "icao": "TEST",
                "local_date": "2026-08-15",
                "event_slug": "highest-temperature-in-test-on-august-15-2026",
                "market_unit": "C",
                "market_ladder": ladder,
                "probability_surface": {
                    "rows": [
                        {"interval_c": {"low": 20.5, "high": 21.5}, "probability": 0.50},
                        {"interval_c": {"low": 21.5, "high": 22.5}, "probability": probability},
                    ]
                },
                "weather": {"current_temp_c": current_temp},
            }
        ],
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def closeouts(collected: datetime, maximum: float = 21.0) -> dict:
    return {
        "passports": {
            "TEST|2026-08-15": {
                "station": "TEST",
                "market_date": "2026-08-15",
                "status": "PROVEN",
                "source_finalized": True,
                "station_aligned": True,
                "date_aligned": True,
                "official_daily_max_c": maximum,
                "collected_at_utc": collected.isoformat(),
                "passport_sha256": "proof",
            }
        }
    }


def process(
    state: dict, contract: dict, contract_hash: str, generation: str, captured: datetime,
    probability: float, *, authority_verdict: str = "GREEN", official: dict | None = None,
) -> tuple[dict, dict, list, list]:
    return process_generation(
        authority(generation, captured + timedelta(seconds=5), verdict=authority_verdict),
        atomic(generation, captured, probability),
        state,
        official or {"passports": {}},
        contract,
        contract_hash,
        reference=captured + timedelta(seconds=10),
        atomic_source="synthetic_test",
    )


def test_contract_is_forward_research_only_and_does_not_claim_legacy_profit() -> None:
    contract, _ = load_contract(CONTRACT_PATH)
    assert contract["safety"] == SAFETY
    assert contract["reporting"]["profit_promotion_allowed"] is False
    assert contract["reporting"]["reference_grid_lines_are_overlapping_and_not_additive"] is True
    assert contract["legacy_reference"]["headline_direction_wins"] == 27
    assert contract["legacy_reference"]["forward_like_fast_quote_wins"] == 2
    assert contract["legacy_reference"]["forward_like_fast_quote_losses"] == 2


def test_new_boundary_does_not_backfill_and_first_causal_receipt_is_frozen() -> None:
    contract, contract_hash = load_contract(CONTRACT_PATH)
    boundary = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    state = initialize_state("g0", contract_hash, boundary)

    first, first_report, _, first_snapshots = process(
        state, contract, contract_hash, "g1", boundary + timedelta(minutes=1), 0.30,
    )
    assert first_report["activation_boundary_utc"] == boundary.isoformat()
    assert first_report["timelines"] == 1
    assert first_snapshots[0]["next_bucket_probability_drop"] == pytest.approx(0.0)
    assert all(line["receipts"] == 0 for line in first_report["reference_grid_lines"].values())

    second, report, events, snapshots = process(
        first, contract, contract_hash, "g2", boundary + timedelta(minutes=21), 0.25,
    )
    assert snapshots[0]["no_new_high_minutes"] == pytest.approx(20.0)
    assert snapshots[0]["cooling_from_authorized_max_c"] == pytest.approx(1.0)
    assert snapshots[0]["next_bucket_probability_drop"] == pytest.approx(0.05)
    assert snapshots[0]["execution_status"] == "EXECUTABLE"
    assert report["reference_grid_lines"]["EARLY"]["receipts"] == 1
    assert report["reference_grid_lines"]["BALANCED"]["receipts"] == 0
    assert report["reference_grid_lines"]["STRICT"]["receipts"] == 0
    assert sum(event["event"] == "reference_grid_receipt_frozen" for event in events) == 1
    receipt = second["timelines"]["TEST|2026-08-15"]["grid_receipts"]["EARLY"]
    assert receipt["target_bucket_label"] == "22"
    assert receipt["decision_influence"] is False


def test_official_no_outcome_is_scored_without_promoting_profit() -> None:
    contract, contract_hash = load_contract(CONTRACT_PATH)
    boundary = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    state = initialize_state("g0", contract_hash, boundary)
    first, _, _, _ = process(state, contract, contract_hash, "g1", boundary + timedelta(minutes=1), 0.30)
    second, _, _, _ = process(first, contract, contract_hash, "g2", boundary + timedelta(minutes=21), 0.25)
    collected = boundary + timedelta(minutes=30)
    closed, report, events, snapshots = process(
        second, contract, contract_hash, "g2", boundary + timedelta(minutes=31), 0.25,
        official=closeouts(collected),
    )
    assert snapshots == []
    line = report["reference_grid_lines"]["EARLY"]
    assert line["official_closed"] == 1
    assert line["wins"] == 1 and line["losses"] == 0
    assert line["official_pnl_usd"] > 0
    assert line["pnl_without_largest_positive_case_usd"] == pytest.approx(0.0)
    assert line["profit_proven"] is False
    assert report["review"]["profit_proven"] is False
    assert any(event["event"] == "official_reference_grid_closed" for event in events)
    assert closed["safety"] == SAFETY


def test_unclean_authority_cannot_create_timeline_or_receipt() -> None:
    contract, contract_hash = load_contract(CONTRACT_PATH)
    boundary = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    state = initialize_state("g0", contract_hash, boundary)
    updated, report, _, snapshots = process(
        state, contract, contract_hash, "g1", boundary + timedelta(minutes=20), 0.20,
        authority_verdict="NO_EVIDENCE",
    )
    assert updated["timelines"] == {}
    assert snapshots == []
    assert report["last_generation_diagnostics"]["rejection_counts"] == {
        "settlement_authority_not_clean": 1
    }


def test_state_integrity_and_contract_hash_fail_closed() -> None:
    contract, contract_hash = load_contract(CONTRACT_PATH)
    boundary = datetime(2026, 8, 15, 10, 0, tzinfo=timezone.utc)
    state = initialize_state("g0", contract_hash, boundary)
    tampered = deepcopy(state)
    tampered["timelines"] = {"fake": {}}
    with pytest.raises(ValueError, match="state integrity"):
        validate_state(tampered, contract_hash)
    with pytest.raises(ValueError, match="contract changed"):
        validate_state(state, digest({"different": True}))
