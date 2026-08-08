from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from work.build_early_tail_value_shadow_v1 import build_cycle, iter_new_records


ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads(
    (ROOT / "config/early_tail_value_shadow_v1.json").read_text()
)


def event(
    *, station: str = "KSFO", local_date: str = "2026-08-09", ask: float = 0.03
) -> dict:
    generation = f"generation-{station}-{local_date}"
    alternatives = {}
    for role, side, label, probability, role_ask in (
        ("current_yes", "YES", "≤65", 0.20, 0.20),
        ("current_no", "NO", "≤65", 0.80, 0.80),
        ("higher_step_1_yes", "YES", "66", 0.04, ask),
        ("higher_step_2_yes", "YES", "68", 0.20, 0.20),
    ):
        token = f"token-{station}-{local_date}-{role}"
        fee = 0.0485 if role == "higher_step_1_yes" else 0.04
        shares = 1.0 / role_ask
        alternatives[role] = {
            "role": role,
            "side": side,
            "bucket_label": label,
            "weather_probability": probability,
            "quote": {
                "capture_generation_id": generation,
                "event_slug": f"event-{station}-{local_date}",
                "token_id": token,
                "bucket_interval_c": {"low": 18.61, "high": 19.72},
                "best_ask": role_ask,
                "best_bid": max(role_ask - 0.02, 0.0),
                "spread": 0.02,
                "ask_depth_usd": 100.0,
                "bid_depth_usd": 10.0,
            },
            "execution": {
                "entry_execution_status": "executable",
                "two_sided_book_status": "executable",
                "average_executable_ask": role_ask,
                "best_bid": max(role_ask - 0.02, 0.0),
                "spread": 0.02,
                "ask_depth_usd": 100.0,
                "bid_depth_usd": 10.0,
                "stake_usd": 1.0,
                "shares": shares,
                "entry_fee_usd": fee,
            },
        }
    return {
        "station": station,
        "local_date": local_date,
        "event_slug": f"event-{station}-{local_date}",
        "capture_generation_id": generation,
        "source_integrity": {"status": "PROVEN", "code": "SOURCE_ALIGNED"},
        "timing_passport": {"status": "causal_available", "phase": "BEFORE_EXPECTED_WINDOW"},
        "weather": {"operational_running_daily_max_c": 13.8889},
        "alternatives": alternatives,
    }


def record(record_id: str, candidate_event: dict) -> dict:
    return {
        "record_id": record_id,
        "board_generated_at_utc": "2026-08-09T07:24:07+00:00",
        "selection_events": [candidate_event],
    }


def test_cycle_scans_all_alternatives_and_appends_only_tail_cohort() -> None:
    state, report, observations = build_cycle(
        CONTRACT, {}, [record("record-1", event())], {}
    )

    assert len(observations) == 1
    assert all(row["all_observations_retained"] for row in observations)
    assert state["counts"]["alternatives_scanned"] == 4
    assert state["counts"]["tail_observations_appended"] == 1
    assert (
        state["authoritative_all_alternatives_source"]
        == "source_aligned_v12_decision_journal"
    )
    assert set(state["frozen_first_candidate_by_station_date"]) == {
        "KSFO|2026-08-09"
    }
    receipt = state["frozen_first_candidate_by_station_date"]["KSFO|2026-08-09"]
    assert receipt["role"] == "higher_step_1_yes"
    assert receipt["token_id"].endswith("higher_step_1_yes")
    assert receipt["monetary_permission"] is False
    assert report["scorecard"]["officially_scored"] == 0
    assert report["scorecard"]["profit_status"] == "NO_EVIDENCE"


def test_restart_deduplicates_record_and_keeps_first_candidate_immutable() -> None:
    first, _, _ = build_cycle(CONTRACT, {}, [record("record-1", event())], {})
    original = dict(
        first["frozen_first_candidate_by_station_date"]["KSFO|2026-08-09"]
    )
    better_later = event(ask=0.01)

    second, _, appended = build_cycle(
        CONTRACT,
        first,
        [record("record-1", event()), record("record-2", better_later)],
        {},
    )

    assert len(appended) == 1
    assert second["frozen_first_candidate_by_station_date"]["KSFO|2026-08-09"] == original
    assert second["counts"]["source_records"] == 2
    assert second["counts"]["alternatives_scanned"] == 8


def test_exact_token_payout_scores_hold_pnl() -> None:
    first, _, _ = build_cycle(CONTRACT, {}, [record("record-1", event())], {})
    receipt = first["frozen_first_candidate_by_station_date"]["KSFO|2026-08-09"]
    cache = {
        receipt["event_slug"]: {
            "resolution_status": "resolved",
            "checked_at_utc": "2026-08-10T09:00:00+00:00",
            "token_settlements": {receipt["token_id"]: 1.0},
        }
    }

    second, report, appended = build_cycle(CONTRACT, first, [], cache)

    assert appended == []
    settlement = second["settlements_by_station_date"]["KSFO|2026-08-09"]
    assert settlement["status"] == "PROVEN"
    assert settlement["won"] is True
    assert settlement["hold_pnl_after_entry_costs_usd"] == 32.28483333
    assert report["scorecard"]["wins"] == 1
    assert report["scorecard"]["pnl_excluding_best_case_usd"] == 0.0
    assert report["scorecard"]["profit_status"] == "NO_EVIDENCE"


def test_resolved_event_without_frozen_token_is_broken() -> None:
    first, _, _ = build_cycle(CONTRACT, {}, [record("record-1", event())], {})
    receipt = first["frozen_first_candidate_by_station_date"]["KSFO|2026-08-09"]
    cache = {
        receipt["event_slug"]: {
            "resolution_status": "resolved",
            "token_settlements": {"another-token": 1.0},
        }
    }

    state, _, _ = build_cycle(CONTRACT, first, [], cache)

    assert state["settlements_by_station_date"]["KSFO|2026-08-09"] == {
        "status": "BROKEN",
        "reason": "frozen_token_not_in_settlement",
    }


def test_entry_only_tail_is_observed_but_not_frozen() -> None:
    candidate = event()
    tail = candidate["alternatives"]["higher_step_1_yes"]
    tail["execution"]["two_sided_book_status"] = "entry_only"
    tail["execution"]["best_bid"] = None

    state, _, observations = build_cycle(
        CONTRACT, {}, [record("record-1", candidate)], {}
    )

    tail_row = observations[0]
    assert tail_row["tier"] == "OBSERVATION_ONLY"
    assert state["frozen_first_candidate_by_station_date"] == {}


def test_incremental_reader_retries_partial_last_line(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    journal.mkdir()
    path = journal / "decisions_2026-08-09.jsonl"
    complete = record("record-1", event())
    partial = json.dumps(record("record-2", event()))
    path.write_text(json.dumps(complete) + "\n" + partial[:40])
    offsets: dict[str, int] = {}
    identities: dict[str, dict[str, int]] = {}
    freeze = datetime(2026, 8, 8, tzinfo=timezone.utc)

    first = list(iter_new_records(journal, offsets, identities, freeze=freeze))
    assert [row["record_id"] for row in first] == ["record-1"]
    first_offset = offsets[str(path.resolve())]

    with path.open("a") as stream:
        stream.write(partial[40:] + "\n")
    second = list(iter_new_records(journal, offsets, identities, freeze=freeze))

    assert offsets[str(path.resolve())] > first_offset
    assert [row["record_id"] for row in second] == ["record-2"]
