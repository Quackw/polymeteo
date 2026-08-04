from __future__ import annotations

from work.replay_control_case_cohort import build


def quote(role: str, *, generation: str = "g1", bid: float | None = 0.2) -> dict:
    return {
        "role": role,
        "quote": {
            "present": True,
            "capture_generation_id": generation,
            "captured_at_utc": "2026-08-04T06:00:00+00:00",
            "best_bid": bid,
            "best_ask": 0.3,
        },
    }


def event(*, conflict: bool = False) -> dict:
    return {
        "icao": "ZGGG",
        "local_date": "2026-08-04",
        "source_status": "complete",
        "weather": {
            "official_history_running_daily_max_c": 32.0,
            "operational_running_daily_max_c": 28.0 if conflict else 32.0,
            "running_daily_max_c": 32.0,
            "aviation_context": {"running_daily_max_c": 32.0},
        },
        "alternatives": {
            role: quote(role) for role in (
                "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"
            )
        },
        "single_monetary_shadow_selection": {"role": "current_yes"},
    }


def test_replay_does_not_score_repeated_shadow_selection_as_trade() -> None:
    manifest = {"cohort": "test", "cases": [{
        "station": "ZGGG", "local_date": "2026-08-04", "city": "Guangzhou"
    }]}
    selected = event()
    v12 = [{
        "board_generated_at_utc": "2026-08-04T06:00:01+00:00",
        "event_receipts": [{"icao": "ZGGG", "local_date": "2026-08-04"}],
        "selection_events": [selected],
    }]
    report = build(manifest, v12, [], {"passports": {}}, {"active": {}, "closed": {}})

    case = report["cases"][0]
    assert case["v12"]["old_selection_counts"] == {"current_yes": 1}
    assert case["v12"]["source_and_book_gate_selection_counts"] == {"current_yes": 1}
    assert case["frozen_v11"]["position_count"] == 0
    assert case["paper_pnl_status"] == "NO_EVIDENCE"
    assert report["summary"]["proven_pnl_cases"] == 0


def test_source_conflict_removes_old_false_green_selection() -> None:
    manifest = {"cohort": "test", "cases": [{
        "station": "ZGGG", "local_date": "2026-08-04", "city": "Guangzhou"
    }]}
    selected = event(conflict=True)
    v12 = [{
        "board_generated_at_utc": "2026-08-04T06:00:01+00:00",
        "event_receipts": [{"icao": "ZGGG", "local_date": "2026-08-04"}],
        "selection_events": [selected],
    }]
    report = build(manifest, v12, [], {}, {})

    case = report["cases"][0]
    assert case["v12"]["source_integrity_counts"] == {"SETTLEMENT_SOURCE_CONFLICT": 1}
    assert case["v12"]["old_selection_counts"] == {"current_yes": 1}
    assert case["v12"]["source_and_book_gate_selection_counts"] == {}


def test_stale_or_incomplete_books_are_not_causal_execution_proof() -> None:
    manifest = {"cohort": "test", "cases": [{
        "station": "ZGGG", "local_date": "2026-08-04", "city": "Guangzhou"
    }]}
    selected = event()
    selected["alternatives"].pop("higher_step_2_yes")
    v12 = [{
        "board_generated_at_utc": "2026-08-04T06:10:01+00:00",
        "event_receipts": [],
        "selection_events": [selected],
    }]
    report = build(manifest, v12, [], {}, {})

    case = report["cases"][0]
    assert case["v12"]["complete_fresh_four_book_snapshots"] == 0
    assert case["v12"]["incomplete_or_stale_four_book_snapshots"] == 1
    assert case["v12"]["source_and_book_gate_selection_counts"] == {}
