from __future__ import annotations

import argparse
import hashlib
import json

import pytest

from scripts.degree_transition_shadow_adapter import (
    _update_one_open_position,
    _prefilter_cohort_id,
    append_prefilter_census,
    best_transition_pair,
    build_report,
    candidate_from_row,
    candidate_payload,
    comparison_ladder_snapshot,
    entry_passport_status,
    immutable_pair_leg_entry_price,
    ladder_candidates,
    load_state,
    migrate_probability_semantics,
    pair_payload,
    run,
    snapshot_hash,
)
from core.degree_transition_shadow_contract import exit_policy_pair_pnl


def args(tmp_path, book, *, initialize=False, settlement=None):
    return argparse.Namespace(
        books=[book],
        state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl",
        report=tmp_path / "report.json",
        settlement_cache=settlement,
        initialize_at_eof=initialize,
        stake_usd=1.0,
        fee_rate=0.01,
        max_age_seconds=10**9,
    )


def row(*, side, token, captured, bid=0.10, ask=0.20):
    return {
        "fetch_status": "ok",
        "icao": "EFHK",
        "city": "Helsinki",
        "local_date": "2026-07-23",
        "market_unit": "C",
        "bucket_c": 19,
        "bucket_interval_market_unit": {"low": 18.5, "high": 19.5, "unit": "C"},
        "side": side,
        "token_id": token,
        "event_slug": "highest-temperature-in-helsinki-on-july-23",
        "event_url": (
            "https://polymarket.com/event/"
            "highest-temperature-in-helsinki-on-july-23"
        ),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 10,
        "ask_depth_usd": 10,
        "captured_at_utc": captured,
        "model_features": {"exact_bucket_probability": {"probability": 0.7}},
        "weather_facts": {
            "date_aligned": True,
            "fresh": True,
            "observed_max_market_unit": 19,
        },
    }


def ladder_row(*, bucket, side, token, captured, probability, bid, ask):
    payload = row(
        side=side, token=token, captured=captured, bid=bid, ask=ask
    )
    payload["bucket_c"] = bucket
    payload["bucket_interval_market_unit"] = {
        "low": bucket - 0.5,
        "high": bucket + 0.5,
        "unit": "C",
    }
    payload["model_features"]["exact_bucket_probability"]["probability"] = probability
    payload["weather_facts"]["observed_max_market_unit"] = 21
    payload["city"] = "Moscow"
    payload["icao"] = "UUWW"
    return payload


def append(book, payload):
    with book.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload) + "\n")


def pair_fixture():
    captured = "2026-07-23T13:25:00+00:00"
    rows = [
        ladder_row(
            bucket=21, side="YES", token="yes21", captured=captured,
            probability=0.30, bid=0.77, ask=0.82,
        ),
        ladder_row(
            bucket=21, side="NO", token="no21", captured=captured,
            probability=0.30, bid=0.20, ask=0.23,
        ),
        ladder_row(
            bucket=22, side="YES", token="yes22", captured=captured,
            probability=0.55, bid=0.20, ask=0.23,
        ),
        ladder_row(
            bucket=23, side="YES", token="yes23", captured=captured,
            probability=0.10, bid=0.03, ask=0.40,
        ),
    ]
    candidates = ladder_candidates(rows)
    pair = best_transition_pair(
        candidates,
        budget_usd=1.0,
        fee_rate=0.01,
        max_age_seconds=10**9,
    )
    assert pair is not None
    payload = pair_payload(
        pair,
        source_rows=rows,
        comparison_ladder_snapshot=comparison_ladder_snapshot(candidates),
        fee_rate=0.01,
        max_age_seconds=10**9,
    )
    return pair, payload


def test_initialize_at_eof_excludes_historical_rows(tmp_path):
    book = tmp_path / "books.jsonl"
    append(book, row(side="YES", token="old", captured="2026-07-23T10:00:00+00:00"))
    report = run(args(tmp_path, book, initialize=True))
    assert report["entries"] == 0
    assert report["prospective_started_at_utc"]


def test_prospective_open_tp_and_official_close(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    append(book, row(side="YES", token="yes19", captured="2026-07-23T10:01:00+00:00"))
    append(book, row(side="NO", token="no19", captured="2026-07-23T10:01:00+00:00", ask=0.8))
    for bucket, probability, ask in ((20, 0.2, 0.3), (21, 0.1, 0.4)):
        higher = row(
            side="YES",
            token=f"yes{bucket}",
            captured="2026-07-23T10:01:00+00:00",
            ask=ask,
        )
        higher["bucket_c"] = bucket
        higher["bucket_interval_market_unit"] = {
            "low": bucket - 0.5,
            "high": bucket + 0.5,
            "unit": "C",
        }
        higher["model_features"]["exact_bucket_probability"][
            "probability"
        ] = probability
        append(book, higher)
    first = run(args(tmp_path, book))
    assert first["entries"] == 1
    assert first["open"] == 1

    append(book, row(
        side="YES", token="yes19", captured="2026-07-23T10:02:00+00:00",
        bid=0.26, ask=0.27,
    ))
    run(args(tmp_path, book))
    settlement = tmp_path / "settlement.json"
    settlement.write_text(json.dumps({
        "event": {
            "resolution_status": "resolved",
            "official_result_confirmed": True,
            "local_day_finished": True,
            "token_settlements": {"yes19": 1.0},
        }
    }))
    final = run(args(tmp_path, book, settlement=settlement))
    assert final["closed"] == 1
    assert final["pnl_after_costs"]["hold"] > final["pnl_after_costs"]["partial_25_75"]
    assert final["pnl_after_costs"]["partial_25_75"] > final["pnl_after_costs"]["fast_tp25"]
    assert final["safety"]["orders_sent"] is False
    assert final["safety"]["telegram_sent"] is False


def test_new_position_freezes_model_weather_and_book_passport(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    snapshot = row(
        side="YES", token="yes19", captured="2026-07-23T10:01:00+00:00"
    )
    snapshot["model_features"] = {
        "exact_bucket_probability": {"probability": 0.7, "status": "test"},
        "aifs": {"cycle_utc": "2026-07-23T00:00:00+00:00"},
    }
    snapshot["weather_facts"].update(
        {"source": "official", "temperature_phase": "heating"}
    )
    snapshot["asks_top"] = [[0.2, 10.0]]
    snapshot["bids_top"] = [[0.1, 10.0]]
    snapshot["book_hash"] = "book-test"
    append(book, snapshot)
    append(book, row(
        side="NO", token="no19", captured="2026-07-23T10:01:00+00:00", ask=0.8
    ))
    for bucket, probability in ((20, 0.25), (21, 0.10)):
        higher = row(
            side="YES",
            token=f"yes{bucket}",
            captured="2026-07-23T10:01:00+00:00",
            bid=0.10,
            ask=0.40,
        )
        higher["bucket_c"] = bucket
        higher["bucket_interval_market_unit"] = {
            "low": bucket - 0.5,
            "high": bucket + 0.5,
            "unit": "C",
        }
        higher["model_features"]["exact_bucket_probability"][
            "probability"
        ] = probability
        append(book, higher)
    run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    position = next(iter(state["active"].values()))
    passport = position["entry_passport"]
    assert position["entry_passport_status"] == "complete"
    assert position["entry_quote_age_seconds"] >= 0
    assert (
        position["entry_quote_captured_at_utc"]
        == snapshot["captured_at_utc"]
    )
    assert position["entry_ask_depth_usd"] == snapshot["ask_depth_usd"]
    assert (
        position["event_slug"]
        == "highest-temperature-in-helsinki-on-july-23"
    )
    assert passport["schema_version"] == "degree_transition_entry_passport_v3"
    assert len(passport["adapter_code_sha256"]) == 64
    assert len(passport["contract_code_sha256"]) == 64
    assert passport["model_snapshot"]["aifs"]["cycle_utc"] == "2026-07-23T00:00:00+00:00"
    assert passport["weather_snapshot"]["source"] == "official"
    assert passport["book_snapshot"]["book_hash"] == "book-test"
    assert (
        passport["market_identity"]["event_slug"]
        == "highest-temperature-in-helsinki-on-july-23"
    )
    assert passport["model_snapshot_sha256"]
    assert passport["weather_snapshot_sha256"]
    assert passport["book_snapshot_sha256"]
    comparison = passport["comparison_ladder_snapshot"]
    assert comparison["current_yes"]["token_id"] == "yes19"
    assert comparison["current_no"]["token_id"] == "no19"
    assert comparison["higher_step_1_yes"]["token_id"] == "yes20"
    assert comparison["higher_step_2_yes"]["token_id"] == "yes21"
    assert all(
        comparison[role]["captured_at_utc"]
        == "2026-07-23T10:01:00+00:00"
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    )
    assert comparison["higher_step_1_yes"]["delta_market_unit"] == 1
    assert comparison["higher_step_2_yes"]["delta_market_unit"] == 2
    assert passport["comparison_ladder_snapshot_sha256"]


def test_comparison_ladder_uses_native_fahrenheit_market_steps():
    captured = "2026-07-23T10:01:00+00:00"
    rows = []
    for bucket, low, high, probability in (
        (88, 87.5, 89.5, 0.60),
        (90, 89.5, 91.5, 0.25),
        (92, 91.5, 93.5, 0.10),
    ):
        payload = row(
            side="YES",
            token=f"yes{bucket}",
            captured=captured,
            bid=0.10,
            ask=0.20,
        )
        payload.update(
            {
                "icao": "KBKF",
                "city": "Denver",
                "market_unit": "F",
                "bucket_c": bucket,
                "bucket_interval_market_unit": {
                    "low": low,
                    "high": high,
                    "unit": "F",
                },
            }
        )
        payload["weather_facts"]["observed_max_market_unit"] = 88
        payload["model_features"]["exact_bucket_probability"][
            "probability"
        ] = probability
        rows.append(payload)
    current_no = dict(rows[0])
    current_no.update({"side": "NO", "token_id": "no88", "best_ask": 0.80})
    rows.append(current_no)

    snapshot = comparison_ladder_snapshot(ladder_candidates(rows))

    assert snapshot["market_unit"] == "F"
    assert snapshot["current_yes"]["bucket"] == 88
    assert snapshot["current_no"]["token_id"] == "no88"
    assert snapshot["higher_step_1_yes"]["bucket"] == 90
    assert snapshot["higher_step_2_yes"]["bucket"] == 92
    assert snapshot["higher_step_1_yes"]["delta_market_unit"] == 2
    assert snapshot["higher_step_2_yes"]["delta_market_unit"] == 4
    assert all(
        snapshot[role]["captured_at_utc"]
        == "2026-07-23T10:01:00+00:00"
        for role in (
            "current_yes",
            "current_no",
            "higher_step_1_yes",
            "higher_step_2_yes",
        )
    )


def test_no_only_current_bucket_keeps_explicit_unavailable_ladder_roles():
    current_no = ladder_row(
        bucket=34,
        side="NO",
        token="no34",
        captured="2026-07-30T14:44:44+00:00",
        probability=0.24,
        bid=0.002,
        ask=0.008,
    )
    current_no["weather_facts"]["observed_max_market_unit"] = 34

    snapshot = comparison_ladder_snapshot(
        ladder_candidates([current_no])
    )

    assert snapshot["observed_max"] == 34
    assert snapshot["market_unit"] == "C"
    assert snapshot["current_no"]["token_id"] == "no34"
    assert snapshot["current_no"]["availability_status"] == "captured"
    assert snapshot["current_yes"] == {
        "availability_status": "unavailable",
        "unavailable_reason": "missing_candidate",
        "comparison_role": "current_yes",
    }
    assert snapshot["higher_step_1_yes"]["availability_status"] == "unavailable"
    assert snapshot["higher_step_2_yes"]["availability_status"] == "unavailable"


def test_transition_pair_legs_freeze_the_same_comparison_ladder():
    captured = "2026-07-23T13:25:00+00:00"
    rows = [
        ladder_row(
            bucket=21,
            side="YES",
            token="yes21",
            captured=captured,
            probability=0.30,
            bid=0.77,
            ask=0.82,
        ),
        ladder_row(
            bucket=21,
            side="NO",
            token="no21",
            captured=captured,
            probability=0.30,
            bid=0.20,
            ask=0.23,
        ),
        ladder_row(
            bucket=22,
            side="YES",
            token="yes22",
            captured=captured,
            probability=0.55,
            bid=0.20,
            ask=0.23,
        ),
        ladder_row(
            bucket=23,
            side="YES",
            token="yes23",
            captured=captured,
            probability=0.10,
            bid=0.03,
            ask=0.40,
        ),
    ]
    candidates = ladder_candidates(rows)
    snapshot = comparison_ladder_snapshot(candidates)
    pair = best_transition_pair(
        candidates,
        budget_usd=1.0,
        fee_rate=0.01,
        max_age_seconds=10**9,
    )

    assert pair is not None
    payload = pair_payload(
        pair,
        source_rows=rows,
        comparison_ladder_snapshot=snapshot,
        max_age_seconds=10**9,
    )
    current = payload["legs"]["current_no"]["entry_passport"]
    next_yes = payload["legs"]["next_yes"]["entry_passport"]
    assert current["comparison_ladder_snapshot"] == snapshot
    assert next_yes["comparison_ladder_snapshot"] == snapshot
    assert (
        current["comparison_ladder_snapshot_sha256"]
        == next_yes["comparison_ladder_snapshot_sha256"]
    )
    assert set(payload["comparison_tracks"]) == {
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    }
    assert all(
        track["entry_execution_status"] == "executable"
        for track in payload["comparison_tracks"].values()
    )
    assert all(
        track["entry_quote_age_seconds"] is not None
        for track in payload["comparison_tracks"].values()
    )
    assert all(
        track["entry_quote_captured_at_utc"] == captured
        for track in payload["comparison_tracks"].values()
    )


def test_transition_pair_stores_immutable_entry_price_per_leg():
    pair, payload = pair_fixture()

    assert payload["legs"]["current_no"]["entry_price"] == (
        pair.current_no.quote.ask
    )
    assert payload["legs"]["next_yes"]["entry_price"] == (
        pair.next_yes.quote.ask
    )
    assert immutable_pair_leg_entry_price(
        payload["legs"]["current_no"]
    ) == pair.current_no.quote.ask
    assert payload["legs"]["current_no"]["entry_quote_age_seconds"] == (
        pair.current_no.quote.age_seconds
    )
    assert payload["legs"]["next_yes"]["entry_quote_age_seconds"] == (
        pair.next_yes.quote.age_seconds
    )


@pytest.mark.parametrize("later_ask", [None, 0.91])
def test_pair_settlement_uses_passport_entry_ask_not_later_quote(
    tmp_path, later_ask
):
    pair, payload = pair_fixture()
    for leg in payload["legs"].values():
        leg.pop("entry_price")
        leg["latest_ask"] = later_ask
    state = {"active": {"Moscow": payload}, "closed": {}}

    _update_one_open_position(
        state,
        collection_name="active",
        case_key="Moscow",
        payload=payload,
        by_token={},
        settlements={"no21": 0.0, "yes22": 1.0},
        journal=tmp_path / "journal.jsonl",
        fee_rate=0.01,
    )

    expected = exit_policy_pair_pnl(
        pair,
        final_value_per_contract=1.0,
        tp_value_usd=None,
        fee_rate=0.01,
    )
    closed = state["closed"]["Moscow|2026-07-23"]
    assert closed["pnl"]["hold"] == pytest.approx(expected["hold"])
    assert closed["legs"]["current_no"]["entry_price"] == 0.23
    assert closed["legs"]["next_yes"]["entry_price"] == 0.23


def test_pair_tp_uses_bids_saved_at_tp_not_later_bids(tmp_path):
    pair, payload = pair_fixture()
    state = {"active": {"Moscow": payload}, "closed": {}}
    tp_books = {
        "no21": {
            "best_bid": 0.40, "best_ask": 0.41,
            "bid_depth_usd": 10, "ask_depth_usd": 10,
        },
        "yes22": {
            "best_bid": 0.30, "best_ask": 0.31,
            "bid_depth_usd": 10, "ask_depth_usd": 10,
        },
    }
    _update_one_open_position(
        state,
        collection_name="active",
        case_key="Moscow",
        payload=payload,
        by_token=tp_books,
        settlements={},
        journal=tmp_path / "journal.jsonl",
        fee_rate=0.01,
    )
    assert payload["tp_leg_bids"] == {
        "current_no": 0.40,
        "next_yes": 0.30,
    }

    later_books = {
        token: {
            "best_bid": 0.05, "best_ask": 0.95,
            "bid_depth_usd": 10, "ask_depth_usd": 10,
        }
        for token in ("no21", "yes22")
    }
    _update_one_open_position(
        state,
        collection_name="active",
        case_key="Moscow",
        payload=payload,
        by_token=later_books,
        settlements={"no21": 0.0, "yes22": 1.0},
        journal=tmp_path / "journal.jsonl",
        fee_rate=0.01,
    )

    expected_pair = type(pair)(
        **{
            **pair.__dict__,
            "current_no": type(pair.current_no)(
                **{
                    **pair.current_no.__dict__,
                    "quote": type(pair.current_no.quote)(
                        0.40,
                        pair.current_no.quote.ask,
                        10,
                        pair.current_no.quote.ask_depth_usd,
                        pair.current_no.quote.age_seconds,
                    ),
                }
            ),
            "next_yes": type(pair.next_yes)(
                **{
                    **pair.next_yes.__dict__,
                    "quote": type(pair.next_yes.quote)(
                        0.30,
                        pair.next_yes.quote.ask,
                        10,
                        pair.next_yes.quote.ask_depth_usd,
                        pair.next_yes.quote.age_seconds,
                    ),
                }
            ),
        }
    )
    expected = exit_policy_pair_pnl(
        expected_pair,
        final_value_per_contract=1.0,
        tp_value_usd=payload["tp_value_usd"],
        fee_rate=0.01,
    )
    closed = state["closed"]["Moscow|2026-07-23"]
    assert closed["pnl"]["fast_tp25"] == pytest.approx(
        expected["fast_tp25"]
    )
    assert closed["pnl"]["partial_25_75"] == pytest.approx(
        expected["partial_25_75"]
    )


def test_legacy_pair_tp_without_leg_bids_uses_safe_fallback(tmp_path):
    _pair, payload = pair_fixture()
    payload["tp_value_usd"] = 1.30
    payload.pop("tp_leg_bids", None)
    for leg in payload["legs"].values():
        leg["latest_bid"] = 0.01
    state = {"active": {"Moscow": payload}, "closed": {}}

    _update_one_open_position(
        state,
        collection_name="active",
        case_key="Moscow",
        payload=payload,
        by_token={},
        settlements={"no21": 0.0, "yes22": 1.0},
        journal=tmp_path / "journal.jsonl",
        fee_rate=0.01,
    )

    closed = state["closed"]["Moscow|2026-07-23"]
    assert closed["pnl"]["fast_tp25"] > 0
    assert closed["pnl"]["partial_25_75"] > closed["pnl"]["fast_tp25"]


def test_missing_pair_entry_evidence_waits_instead_of_crashing(tmp_path):
    _pair, payload = pair_fixture()
    for leg in payload["legs"].values():
        leg.pop("entry_price")
        leg.pop("entry_passport")
        leg["latest_ask"] = None
    state = {"active": {"Moscow": payload}, "closed": {}}

    _update_one_open_position(
        state,
        collection_name="active",
        case_key="Moscow",
        payload=payload,
        by_token={},
        settlements={"no21": 0.0, "yes22": 1.0},
        journal=tmp_path / "journal.jsonl",
        fee_rate=0.01,
    )

    assert "Moscow" in state["active"]
    assert payload["settlement_accounting_status"] == (
        "missing_immutable_pair_entry_price"
    )


def test_old_or_partial_passport_cannot_enter_clean_evidence_cohort():
    assert (
        entry_passport_status(
            {"schema_version": "degree_transition_entry_passport_v1"}
        )
        == "legacy_incomplete_ladder"
    )
    assert (
        entry_passport_status(
            {
                "schema_version": "degree_transition_entry_passport_v3",
                "comparison_ladder_snapshot": {
                    "current_yes": {},
                    "current_no": {},
                    "higher_step_1_yes": {},
                    "higher_step_2_yes": None,
                },
            }
        )
        == "incomplete_comparison_ladder"
    )


def test_passport_status_validates_frozen_evidence_not_only_ladder():
    comparison = {
        "current_yes": {"token_id": "yes19"},
        "current_no": {"token_id": "no19"},
        "higher_step_1_yes": {"token_id": "yes20"},
        "higher_step_2_yes": {"token_id": "yes21"},
    }
    candidate = {
        "city": "Helsinki",
        "market_date": "2026-07-23",
        "bucket": 19,
        "unit": "C",
        "side": "YES",
        "token_id": "yes19",
        "event_slug": "highest-temperature-in-helsinki-on-july-23",
        "event_url": (
            "https://polymarket.com/event/"
            "highest-temperature-in-helsinki-on-july-23"
        ),
    }
    market_identity = {
        "token_id": "yes19",
        "event_slug": candidate["event_slug"],
        "event_url": candidate["event_url"],
    }
    model = {"exact_bucket_probability": {"probability": 0.7}}
    weather = {"source": "official", "current_temp_c": 19.0}
    book = {
        "token_id": "yes19",
        "best_ask": 0.2,
        "ask_depth_usd": 10.0,
        "captured_at_utc": "2026-07-23T10:01:00+00:00",
    }
    passport = {
        "schema_version": "degree_transition_entry_passport_v3",
        "adapter_code_sha256": "a" * 64,
        "contract_code_sha256": "c" * 64,
        "captured_at_utc": "2026-07-23T10:01:00+00:00",
        "candidate": candidate,
        "market_identity": market_identity,
        "model_snapshot": model,
        "model_snapshot_sha256": snapshot_hash(model),
        "weather_snapshot": weather,
        "weather_snapshot_sha256": snapshot_hash(weather),
        "book_snapshot": book,
        "book_snapshot_sha256": snapshot_hash(book),
        "comparison_ladder_snapshot": comparison,
        "comparison_ladder_snapshot_sha256": snapshot_hash(comparison),
    }
    assert entry_passport_status(passport) == "complete"

    missing_market_identity = {
        **passport,
        "market_identity": {"token_id": "yes19"},
    }
    assert (
        entry_passport_status(missing_market_identity)
        == "incomplete_market_identity"
    )

    mismatched_market_identity = {
        **passport,
        "market_identity": {
            **market_identity,
            "event_slug": "highest-temperature-in-oslo-on-july-23",
        },
    }
    assert (
        entry_passport_status(mismatched_market_identity)
        == "candidate_market_identity_mismatch"
    )

    missing_version = {**passport, "adapter_code_sha256": None}
    assert (
        entry_passport_status(missing_version)
        == "incomplete_adapter_version"
    )
    missing_contract_version = {
        **passport,
        "contract_code_sha256": None,
    }
    assert (
        entry_passport_status(missing_contract_version)
        == "incomplete_contract_version"
    )

    changed_weather = {
        **passport,
        "weather_snapshot": {
            **weather,
            "current_temp_c": 20.0,
        },
    }
    assert (
        entry_passport_status(changed_weather)
        == "invalid_weather_snapshot_hash"
    )


def test_four_frozen_alternatives_are_tracked_and_settled_independently(
    tmp_path,
):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    captured = "2026-07-23T10:01:00+00:00"
    initial_rows = [
        ladder_row(
            bucket=21,
            side="YES",
            token="yes21",
            captured=captured,
            probability=0.70,
            bid=0.10,
            ask=0.20,
        ),
        ladder_row(
            bucket=21,
            side="NO",
            token="no21",
            captured=captured,
            probability=0.70,
            bid=0.10,
            ask=0.80,
        ),
        ladder_row(
            bucket=22,
            side="YES",
            token="yes22",
            captured=captured,
            probability=0.20,
            bid=0.10,
            ask=0.40,
        ),
        ladder_row(
            bucket=23,
            side="YES",
            token="yes23",
            captured=captured,
            probability=0.10,
            bid=0.05,
            ask=0.50,
        ),
    ]
    for payload in initial_rows:
        append(book, payload)

    opened_report = run(args(tmp_path, book))
    opened_state = json.loads((tmp_path / "state.json").read_text())
    position = opened_state["active"]["UUWW"]
    assert opened_report["entries"] == 1
    assert position["token_id"] == "yes21"
    assert set(position["comparison_tracks"]) == {
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    }
    assert {
        role: track["token_id"]
        for role, track in position["comparison_tracks"].items()
    } == {
        "current_yes": "yes21",
        "current_no": "no21",
        "higher_step_1_yes": "yes22",
        "higher_step_2_yes": "yes23",
    }
    assert all(
        track["entry_quote_captured_at_utc"] == captured
        for track in position["comparison_tracks"].values()
    )
    open_portfolios = opened_report["comparison_portfolios"]["roles"]
    assert all(
        open_portfolios[role]["positions_considered"] == 1
        for role in open_portfolios
    )
    assert all(
        open_portfolios[role]["status_counts"] == {"tracking_open": 1}
        for role in open_portfolios
    )
    assert all(
        open_portfolios[role]["total_stake_usd"] == 1.0
        for role in open_portfolios
    )

    later = "2026-07-23T10:02:00+00:00"
    for payload in initial_rows:
        refreshed = dict(payload)
        refreshed["captured_at_utc"] = later
        refreshed["best_bid"] = {
            "yes21": 0.24,
            "no21": 0.15,
            "yes22": 0.55,
            "yes23": 0.10,
        }[payload["token_id"]]
        append(book, refreshed)
    run(args(tmp_path, book))

    settlement = tmp_path / "settlement.json"
    settlement.write_text(
        json.dumps(
            {
                "event": {
                    "resolution_status": "resolved",
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "token_settlements": {
                        "yes21": 0.0,
                        "no21": 1.0,
                        "yes22": 1.0,
                    },
                }
            }
        )
    )
    first_close = run(args(tmp_path, book, settlement=settlement))
    first_closed_state = json.loads(
        (tmp_path / "state.json").read_text()
    )
    first_closed = next(iter(first_closed_state["closed"].values()))
    assert first_close["closed"] == 1
    assert (
        first_closed["comparison_results"]["higher_step_2_yes"]["status"]
        == "awaiting_official_settlement"
    )

    settlement.write_text(
        json.dumps(
            {
                "event": {
                    "resolution_status": "resolved",
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "token_settlements": {
                        "yes21": 0.0,
                        "no21": 1.0,
                        "yes22": 1.0,
                        "yes23": 0.0,
                    },
                }
            }
        )
    )
    final = run(args(tmp_path, book, settlement=settlement))
    state = json.loads((tmp_path / "state.json").read_text())
    closed = next(iter(state["closed"].values()))
    results = closed["comparison_results"]

    assert final["entries"] == 1
    assert final["open"] == 0
    assert final["closed"] == 1
    assert all(
        result["status"] == "officially_settled"
        for result in results.values()
    )
    assert results["current_yes"]["pnl"]["hold"] < 0
    assert results["current_no"]["pnl"]["hold"] > 0
    assert results["higher_step_1_yes"]["pnl"]["hold"] > 0
    assert results["higher_step_2_yes"]["pnl"]["hold"] < 0
    assert results["higher_step_1_yes"]["tp_price"] == 0.55
    assert (
        results["higher_step_1_yes"]["pnl"]["hold"]
        > results["higher_step_1_yes"]["pnl"]["fast_tp25"]
    )

    portfolios = final["comparison_portfolios"]["roles"]
    assert all(
        portfolios[role]["officially_settled"] == 1
        for role in portfolios
    )
    assert portfolios["current_no"]["pnl_after_costs"]["hold"] > 0
    assert (
        portfolios["higher_step_1_yes"]["pnl_after_costs"]["hold"] > 0
    )
    assert final["safety"]["orders_sent"] is False
    assert final["safety"]["telegram_sent"] is False


def test_legacy_closed_position_does_not_count_as_passport_cohort(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "active": {},
        "closed": {
            "legacy": {
                "city": "Helsinki", "market_date": "2026-07-24",
                "opened_at_utc": "2026-07-24T10:00:00+00:00",
                "official_result_confirmed": True, "local_day_finished": True,
                "pnl": {"fast_tp25": 0.1, "partial_25_75": 0.1, "hold": 0.1},
            }
        },
        "cursors": {}, "seen_decisions": [], "rejected_cases": {},
        "max_evidence": {}, "execution": {}, "safety": {},
    }
    report = build_report(state, tmp_path / "report.json")
    assert report["evidence_gate"]["independent_closed"] == 0
    assert report["passport_evidence_gate"]["independent_closed"] == 0
    assert report["passport_evidence_gate"]["met"] is False
    assert report["pnl_after_costs"] == {
        "fast_tp25": 0,
        "partial_25_75": 0,
        "hold": 0,
    }
    assert (
        report["legacy_all_history"]["evidence_gate"][
            "independent_closed"
        ]
        == 1
    )
    assert report["legacy_all_history"]["pnl_after_costs"]["hold"] == 0.1
    assert report["entry_passports"] == {
        "positions_total": 1,
        "positions_complete": 0,
        "positions_by_status": {"missing": 1},
    }
    assert report["cohort_code_versions"] == {
        "positions_considered": 0,
        "positions_with_version": 0,
        "positions_missing_version": 0,
        "positions_with_mixed_versions": 0,
        "distinct_versions": 0,
        "single_version": False,
        "positions_by_adapter_code_sha256": {},
        "positions_by_contract_code_sha256": {},
        "positions_by_code_bundle": {},
    }


def test_legacy_pair_legs_are_labelled_not_missing(tmp_path):
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps({
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "active": {"city": {
            "position_type": "transition_pair",
            "legs": {"current_no": {}, "next_yes": {}},
        }},
        "closed": {}, "cursors": {}, "seen_decisions": [],
        "rejected_cases": {}, "max_evidence": {}, "execution": {},
    }))
    loaded = load_state(state_path)
    statuses = [
        leg["entry_passport_status"]
        for leg in loaded["active"]["city"]["legs"].values()
    ]
    assert statuses == ["legacy_unavailable", "legacy_unavailable"]


def test_preliminary_settlement_cannot_close_position(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    append(book, row(side="YES", token="yes19", captured="2026-07-23T10:01:00+00:00"))
    append(book, row(side="NO", token="no19", captured="2026-07-23T10:01:00+00:00", ask=0.8))
    run(args(tmp_path, book))
    settlement = tmp_path / "settlement.json"
    settlement.write_text(json.dumps({
        "event": {
            "resolution_status": "resolved",
            "official_result_confirmed": False,
            "local_day_finished": False,
            "token_settlements": {"yes19": 1.0},
        }
    }))
    report = run(args(tmp_path, book, settlement=settlement))
    assert report["open"] == 1
    assert report["closed"] == 0


def test_exchange_closed_time_is_accepted_as_final_settlement(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    append(book, row(side="YES", token="yes19", captured="2026-07-23T10:01:00+00:00"))
    append(book, row(side="NO", token="no19", captured="2026-07-23T10:01:00+00:00", ask=0.8))
    run(args(tmp_path, book))
    settlement = tmp_path / "settlement.json"
    settlement.write_text(json.dumps({
        "event": {
            "resolution_status": "resolved",
            "closed_time": "2026-07-23 23:00:00+00",
            "token_settlements": {"yes19": 1.0},
        }
    }))
    report = run(args(tmp_path, book, settlement=settlement))
    assert report["open"] == 0
    assert report["closed"] == 1


def test_moscow_chooses_better_single_no_when_it_beats_transition_pair(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    captured = "2026-07-23T13:25:00+00:00"
    append(book, ladder_row(
        bucket=21, side="YES", token="yes21", captured=captured,
        probability=0.30, bid=0.77, ask=0.82,
    ))
    append(book, ladder_row(
        bucket=21, side="NO", token="no21", captured=captured,
        probability=0.30, bid=0.18, ask=0.23,
    ))
    append(book, ladder_row(
        bucket=22, side="YES", token="yes22", captured=captured,
        probability=0.55, bid=0.06, ask=0.23,
    ))
    append(book, ladder_row(
        bucket=22, side="NO", token="no22", captured=captured,
        probability=0.55, bid=0.76, ask=0.80,
    ))
    report = run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    assert report["entries"] == 1
    assert len(state["active"]) == 1
    position = next(iter(state["active"].values()))
    assert position["side"] == "NO"
    assert position["token_id"] == "no21"
    assert position["selected_side_probability"] == pytest.approx(0.70)
    assert position["market_edge"] == pytest.approx(0.47)


def test_repeated_running_max_advance_replaces_exact_bucket_and_books_loss(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    first_at = "2026-07-23T13:25:00+00:00"
    first_rows = [
        ladder_row(bucket=21, side="YES", token="yes21", captured=first_at,
                   probability=.75, bid=.20, ask=.30),
        ladder_row(bucket=21, side="NO", token="no21", captured=first_at,
                   probability=.75, bid=.15, ask=.80),
        ladder_row(bucket=22, side="YES", token="yes22", captured=first_at,
                   probability=.10, bid=.05, ask=.70),
    ]
    for payload in first_rows:
        append(book, payload)
    run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["active"]["UUWW"]["token_id"] == "yes21"
    assert state["active"]["UUWW"]["physically_confirmed"] is False

    second_at = "2026-07-23T13:35:00+00:00"
    second_rows = [
        ladder_row(bucket=21, side="YES", token="yes21", captured=second_at,
                   probability=.05, bid=.05, ask=.08),
        ladder_row(bucket=22, side="YES", token="yes22", captured=second_at,
                   probability=.80, bid=.18, ask=.20),
        ladder_row(bucket=22, side="NO", token="no22", captured=second_at,
                   probability=.80, bid=.10, ask=.85),
        ladder_row(bucket=23, side="YES", token="yes23", captured=second_at,
                   probability=.10, bid=.03, ask=.60),
    ]
    for payload in second_rows:
        payload["weather_facts"]["observed_max_market_unit"] = 22
        payload["weather_facts"]["observed_max_repeated"] = True
        append(book, payload)
    report = run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["active"]["UUWW"]["token_id"] == "yes22"
    replacement_closes = [
        row for row in state["closed"].values()
        if row.get("close_reason") == "replacement"
    ]
    assert len(replacement_closes) == 1
    assert replacement_closes[0]["pnl"]["hold"] < 0
    assert report["pnl_after_costs"]["hold"] == 0
    assert report["provisional_replacement_pnl_after_costs"]["hold"] < 0


def test_single_provisional_max_is_warning_and_does_not_replace(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    first_at = "2026-07-23T13:25:00+00:00"
    for payload in (
        ladder_row(bucket=21, side="YES", token="yes21", captured=first_at,
                   probability=.75, bid=.20, ask=.30),
        ladder_row(bucket=22, side="YES", token="yes22", captured=first_at,
                   probability=.10, bid=.05, ask=.70),
    ):
        append(book, payload)
    run(args(tmp_path, book))

    second_at = "2026-07-23T13:35:00+00:00"
    for payload in (
        ladder_row(bucket=21, side="YES", token="yes21", captured=second_at,
                   probability=.05, bid=.05, ask=.08),
        ladder_row(bucket=22, side="YES", token="yes22", captured=second_at,
                   probability=.80, bid=.18, ask=.20),
        ladder_row(bucket=23, side="YES", token="yes23", captured=second_at,
                   probability=.10, bid=.03, ask=.60),
    ):
        payload["weather_facts"]["observed_max_market_unit"] = 22
        payload["weather_facts"]["observed_at_utc"] = second_at
        append(book, payload)

    report = run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    events = [
        json.loads(line)
        for line in (tmp_path / "journal.jsonl").read_text().splitlines()
    ]
    assert state["active"]["UUWW"]["token_id"] == "yes21"
    assert report["entries"] == 1
    considered = [
        event for event in events
        if event.get("event") == "replacement_considered"
    ]
    assert considered[-1]["accepted"] is False
    assert considered[-1]["reason"] == "provisional_max_warning_only"


def test_official_special_maximum_replaces_without_waiting_for_cooler_metar(tmp_path):
    """A SPECI maximum remains valid after a cooler TSRA routine observation."""
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))
    first_at = "2026-07-28T11:25:00+00:00"
    for payload in (
        ladder_row(bucket=28, side="YES", token="yes28", captured=first_at,
                   probability=.70, bid=.70, ask=.80),
        ladder_row(bucket=29, side="YES", token="yes29", captured=first_at,
                   probability=.20, bid=.15, ask=.24),
    ):
        payload["weather_facts"]["observed_max_market_unit"] = 28
        append(book, payload)
    run(args(tmp_path, book))

    second_at = "2026-07-28T11:30:00+00:00"
    for payload in (
        ladder_row(bucket=28, side="YES", token="yes28", captured=second_at,
                   probability=.10, bid=.05, ask=.81),
        ladder_row(bucket=29, side="YES", token="yes29", captured=second_at,
                   probability=.80, bid=.72, ask=.24),
    ):
        payload["weather_facts"].update({
            "observed_max_market_unit": 29,
            "current_temp_market_unit": 28,
            "observed_max_time_local": "14:27",
            "observed_max_observation_id": "UUWW|2026-07-28|29|14:27",
            "observed_max_confirmation": "official",
        })
        append(book, payload)

    run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["active"]["UUWW"]["token_id"] == "yes29"
    assert state["active"]["UUWW"]["max_confirmation"] == "official"


def test_evidence_gate_counts_unique_city_dates_and_requires_multiple_days(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "active": {},
        "closed": {},
        "execution": {},
        "safety": {},
    }
    for index in range(20):
        # Twenty closes from ten city-days must not pass as independent proof.
        state["closed"][str(index)] = {
            "city": f"City {index % 10}",
            "market_date": "2026-07-24",
            "pnl": {"fast_tp25": 1, "partial_25_75": 1, "hold": 1},
            "official_result_confirmed": True,
            "local_day_finished": True,
        }
    report = build_report(state, tmp_path / "report.json")
    legacy_gate = report["legacy_all_history"]["evidence_gate"]
    assert legacy_gate["independent_closed"] == 10
    assert legacy_gate["independent_days"] == 1
    assert legacy_gate["met"] is False
    assert report["evidence_gate"]["independent_closed"] == 0


def test_clean_passport_cohort_controls_decision_not_legacy_history(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "active": {},
        "awaiting_settlement": {},
        "closed": {
            "legacy-loss": {
                "city": "Legacy",
                "market_date": "2026-07-24",
                "opened_at_utc": "2026-07-24T10:00:00+00:00",
                "official_result_confirmed": True,
                "local_day_finished": True,
                "pnl": {
                    "fast_tp25": -100,
                    "partial_25_75": -100,
                    "hold": -100,
                },
            }
        },
        "execution": {},
        "safety": {},
    }
    dates = ("2026-07-30", "2026-07-31", "2026-08-01")
    for index in range(20):
        state["closed"][f"clean-{index}"] = {
            "city": f"Clean {index}",
            "market_date": dates[index % len(dates)],
            "opened_at_utc": f"{dates[index % len(dates)]}T10:00:00+00:00",
            "entry_passport_status": "complete",
            "entry_passport": {
                "adapter_code_sha256": "a" * 64,
                "contract_code_sha256": "c" * 64,
            },
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": 0.1,
                "partial_25_75": 0.2,
                "hold": 0.3,
            },
        }

    report = build_report(state, tmp_path / "report.json")
    assert report["evidence_gate"] == {
        "required_independent_closed": 20,
        "independent_closed": 20,
        "required_independent_days": 3,
        "independent_days": 3,
        "met": True,
    }
    assert report["pnl_after_costs"]["hold"] == 6.0
    assert report["pnl_without_largest_winner"]["hold"] == 5.7
    assert report["decision"] == "keep"
    assert report["legacy_all_history"]["pnl_after_costs"]["hold"] == -94.0
    assert report["cohort_code_versions"] == {
        "positions_considered": 20,
        "positions_with_version": 20,
        "positions_missing_version": 0,
        "positions_with_mixed_versions": 0,
        "distinct_versions": 1,
        "single_version": True,
        "positions_by_adapter_code_sha256": {"a" * 64: 20},
        "positions_by_contract_code_sha256": {"c" * 64: 20},
        "positions_by_code_bundle": {
            f"{'a' * 64}:{'c' * 64}": 20,
        },
    }


def test_frozen_exact_version_excludes_other_complete_passports(tmp_path):
    frozen_adapter = "b" * 64
    contract = "c" * 64
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "frozen_evidence_started_at_utc": "2026-07-30T12:00:00+00:00",
        "frozen_evidence_adapter_code_sha256": frozen_adapter,
        "frozen_evidence_contract_code_sha256": contract,
        "active": {},
        "awaiting_settlement": {},
        "closed": {},
        "execution": {},
        "safety": {},
    }
    for key, adapter, pnl in (
        ("old", "a" * 64, 99.0),
        ("frozen", frozen_adapter, 0.4),
    ):
        state["closed"][key] = {
            "city": key,
            "market_date": "2026-07-30",
            "opened_at_utc": "2026-07-30T13:00:00+00:00",
            "entry_passport_status": "complete",
            "entry_passport": {
                "adapter_code_sha256": adapter,
                "contract_code_sha256": contract,
            },
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": pnl,
                "partial_25_75": pnl,
                "hold": pnl,
            },
        }

    report = build_report(state, tmp_path / "report.json")

    assert report["officially_settled_closed"] == 1
    assert report["pnl_after_costs"]["hold"] == 0.4
    assert report["evidence_gate"]["independent_closed"] == 1
    assert report["passport_evidence_gate"]["independent_closed"] == 2
    assert report["frozen_evidence_cohort"] == {
        "started_at_utc": "2026-07-30T12:00:00+00:00",
        "adapter_code_sha256": frozen_adapter,
        "contract_code_sha256": contract,
        "version_locked": True,
        "entries": 1,
        "open": 0,
        "awaiting_official_settlement": 0,
        "closed": 1,
        "officially_settled_closed": 1,
        "provisional_replacement_closed": 0,
        "excluded_historical_positions": 1,
    }
    assert report["cohort_code_versions"]["single_version"] is True
    assert report["cohort_code_versions"][
        "positions_by_adapter_code_sha256"
    ] == {frozen_adapter: 1}


def test_without_largest_winner_never_drops_a_loss(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "active": {},
        "awaiting_settlement": {},
        "closed": {},
        "execution": {},
        "safety": {},
    }
    for index, pnl in enumerate((-0.2, -0.4)):
        state["closed"][str(index)] = {
            "city": f"Loss {index}",
            "market_date": f"2026-07-{30 + index}",
            "opened_at_utc": f"2026-07-{30 + index}T10:00:00+00:00",
            "entry_passport_status": "complete",
            "entry_passport": {
                "adapter_code_sha256": "a" * 64,
                "contract_code_sha256": "c" * 64,
            },
            "official_result_confirmed": True,
            "local_day_finished": True,
            "pnl": {
                "fast_tp25": pnl,
                "partial_25_75": pnl,
                "hold": pnl,
            },
        }

    report = build_report(state, tmp_path / "report.json")

    assert report["pnl_after_costs"]["hold"] == -0.6
    assert report["pnl_without_largest_winner"]["hold"] == -0.6
    assert (
        report["legacy_all_history"]["pnl_without_largest_winner"]["hold"]
        == -0.6
    )


def test_clean_cohort_report_exposes_mixed_code_versions(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "active": {
            "one": {
                "opened_at_utc": "2026-07-30T10:00:00+00:00",
                "entry_passport_status": "complete",
                "entry_passport": {
                    "adapter_code_sha256": "a" * 64,
                    "contract_code_sha256": "c" * 64,
                },
            },
            "two": {
                "opened_at_utc": "2026-07-30T11:00:00+00:00",
                "entry_passport_status": "complete",
                "entry_passport": {
                    "adapter_code_sha256": "b" * 64,
                    "contract_code_sha256": "c" * 64,
                },
            },
        },
        "awaiting_settlement": {},
        "closed": {},
        "execution": {},
        "safety": {},
    }

    report = build_report(state, tmp_path / "report.json")

    versions = report["cohort_code_versions"]
    assert versions["positions_considered"] == 2
    assert versions["distinct_versions"] == 2
    assert versions["single_version"] is False
    assert versions["positions_by_adapter_code_sha256"] == {
        "a" * 64: 1,
        "b" * 64: 1,
    }


def test_clean_cohort_report_detects_core_change_with_same_adapter(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "passport_prospective_started_at_utc": "2026-07-30T00:00:00+00:00",
        "active": {
            "one": {
                "opened_at_utc": "2026-07-30T10:00:00+00:00",
                "entry_passport_status": "complete",
                "entry_passport": {
                    "adapter_code_sha256": "a" * 64,
                    "contract_code_sha256": "c" * 64,
                },
            },
            "two": {
                "opened_at_utc": "2026-07-30T11:00:00+00:00",
                "entry_passport_status": "complete",
                "entry_passport": {
                    "adapter_code_sha256": "a" * 64,
                    "contract_code_sha256": "d" * 64,
                },
            },
        },
        "awaiting_settlement": {},
        "closed": {},
        "execution": {},
        "safety": {},
    }

    versions = build_report(
        state, tmp_path / "report.json"
    )["cohort_code_versions"]

    assert versions["distinct_versions"] == 2
    assert versions["single_version"] is False
    assert versions["positions_by_adapter_code_sha256"] == {"a" * 64: 2}
    assert versions["positions_by_contract_code_sha256"] == {
        "c" * 64: 1,
        "d" * 64: 1,
    }


def test_new_market_date_rolls_old_position_to_settlement_only(tmp_path):
    book = tmp_path / "books.jsonl"
    book.touch()
    run(args(tmp_path, book, initialize=True))

    old_at = "2026-07-29T10:00:00+00:00"
    old_yes = row(
        side="YES", token="yes-old", captured=old_at, bid=0.10, ask=0.20
    )
    old_no = row(
        side="NO", token="no-old", captured=old_at, bid=0.70, ask=0.80
    )
    for payload in (old_yes, old_no):
        payload["local_date"] = "2026-07-29"
        append(book, payload)
    first = run(args(tmp_path, book))
    assert first["open"] == 1
    assert first["awaiting_official_settlement"] == 0

    new_at = "2026-07-30T10:00:00+00:00"
    new_rows = [
        row(
            side="YES",
            token="yes-new",
            captured=new_at,
            bid=0.10,
            ask=0.20,
        ),
        row(
            side="NO",
            token="no-new",
            captured=new_at,
            bid=0.70,
            ask=0.80,
        ),
    ]
    for bucket, probability, bid, ask in (
        (20, 0.20, 0.10, 0.30),
        (21, 0.10, 0.05, 0.40),
    ):
        higher = row(
            side="YES",
            token=f"yes-new-{bucket}",
            captured=new_at,
            bid=bid,
            ask=ask,
        )
        higher["bucket_c"] = bucket
        higher["bucket_interval_market_unit"] = {
            "low": bucket - 0.5,
            "high": bucket + 0.5,
            "unit": "C",
        }
        higher["model_features"]["exact_bucket_probability"][
            "probability"
        ] = probability
        new_rows.append(higher)
    for payload in new_rows:
        payload["local_date"] = "2026-07-30"
        append(book, payload)

    second = run(args(tmp_path, book))
    state = json.loads((tmp_path / "state.json").read_text())
    assert second["open"] == 1
    assert second["awaiting_official_settlement"] == 1
    assert state["active"]["EFHK"]["market_date"] == "2026-07-30"
    assert (
        state["active"]["EFHK"]["entry_passport_status"] == "complete"
    )
    waiting = next(iter(state["awaiting_settlement"].values()))
    assert waiting["market_date"] == "2026-07-29"
    assert waiting["token_id"] == "yes-old"

    settlement = tmp_path / "settlement.json"
    settlement.write_text(json.dumps({
        "old": {
            "resolution_status": "resolved",
            "official_result_confirmed": True,
            "local_day_finished": True,
            "token_settlements": {"yes-old": 1.0},
        }
    }))
    final = run(args(tmp_path, book, settlement=settlement))
    state = json.loads((tmp_path / "state.json").read_text())
    assert final["open"] == 1
    assert final["awaiting_official_settlement"] == 0
    assert state["active"]["EFHK"]["market_date"] == "2026-07-30"
    assert any(
        payload.get("market_date") == "2026-07-29"
        for payload in state["closed"].values()
    )


def test_replacement_close_does_not_count_as_settled_evidence(tmp_path):
    state = {
        "schema_version": "degree_transition_prospective_shadow_v1",
        "prospective_started_at_utc": "2026-07-24T00:00:00+00:00",
        "active": {},
        "closed": {
            "replacement": {
                "city": "Tokyo",
                "market_date": "2026-07-24",
                "close_reason": "replacement",
                "pnl": {
                    "fast_tp25": -0.2,
                    "partial_25_75": -0.2,
                    "hold": -0.2,
                },
            }
        },
        "execution": {},
        "safety": {},
    }
    report = build_report(state, tmp_path / "report.json")
    assert report["closed"] == 1
    assert report["officially_settled_closed"] == 0
    assert report["provisional_replacement_closed"] == 1
    assert report["pnl_after_costs"] == {
        "fast_tp25": 0,
        "partial_25_75": 0,
        "hold": 0,
    }
    assert report["provisional_replacement_pnl_after_costs"] == {
        "fast_tp25": -0.2,
        "partial_25_75": -0.2,
        "hold": -0.2,
    }
    assert report["evidence_gate"]["independent_closed"] == 0


def test_prefilter_census_retains_rows_rejected_by_existing_gates(tmp_path):
    book = tmp_path / "books.jsonl"
    rejected = row(
        side="YES",
        token="bad-fetch",
        captured="2026-07-23T10:01:00+00:00",
    )
    rejected["fetch_status"] = "error"
    append(book, rejected)
    namespace = args(tmp_path, book)
    namespace.census_signals = tmp_path / "census.jsonl"
    namespace.census_manifest = tmp_path / "manifest.json"
    report = run(namespace)
    census_rows = [
        json.loads(line)
        for line in namespace.census_signals.read_text(encoding="utf-8").splitlines()
    ]
    manifest = json.loads(namespace.census_manifest.read_text(encoding="utf-8"))
    assert report["entries"] == 0
    assert len(census_rows) == 1
    assert census_rows[0]["token_id"] == "bad-fetch"
    assert manifest["pre_filter_census"] is True
    assert manifest["emitted_rows"] == 1
    assert manifest["signals_sha256"] == hashlib.sha256(
        namespace.census_signals.read_bytes()
    ).hexdigest()


def test_prefilter_census_rotates_previous_utc_cohort_recoverably(tmp_path):
    signals = tmp_path / "prefilter_signals.jsonl"
    manifest = tmp_path / "prefilter_manifest.json"
    old_row = row(
        side="YES",
        token="old-day",
        captured="2026-07-23T23:59:00+00:00",
    )
    signals.write_text(json.dumps(old_row) + "\n", encoding="utf-8")
    manifest.write_text(
        json.dumps(
            {
                "cohort_id": "degree_transition_prefilter:v2:old-day",
                "emitted_rows": 1,
                "signals_sha256": hashlib.sha256(
                    signals.read_bytes()
                ).hexdigest(),
                "pre_filter_census": True,
            }
        ),
        encoding="utf-8",
    )
    new_row = row(
        side="YES",
        token="new-day",
        captured="2026-07-24T00:01:00+00:00",
    )
    append_prefilter_census(
        signals,
        manifest,
        [new_row],
        source_books=[tmp_path / "books.jsonl"],
    )

    current_rows = [
        json.loads(line) for line in signals.read_text().splitlines()
    ]
    current_manifest = json.loads(manifest.read_text())
    archived_signals = list((tmp_path / "census_archive").glob("*.jsonl"))
    archived_manifests = list((tmp_path / "census_archive").glob("*.json"))
    assert [item["token_id"] for item in current_rows] == ["new-day"]
    assert current_manifest["cohort_id"] == _prefilter_cohort_id()
    assert len(archived_signals) == 1
    assert len(archived_manifests) == 1
    assert "old-day" in archived_signals[0].read_text()


def test_no_candidate_ranks_and_reports_selected_side_probability():
    payload = row(
        side="NO",
        token="no24",
        captured="2026-07-24T10:01:00+00:00",
        ask=0.61,
    )
    payload["model_features"]["exact_bucket_probability"]["probability"] = 0.16
    item = candidate_from_row(
        payload,
        observed=19,
        physically_confirmed=False,
        captured_at=__import__("datetime").datetime.fromisoformat(
            "2026-07-24T10:01:00+00:00"
        ),
    )
    rendered = candidate_payload(item)
    assert item.score == pytest.approx(0.84)
    assert rendered["probability_semantics"] == "yes_bucket_probability"
    assert rendered["probability_yes"] == pytest.approx(0.16)
    assert rendered["selected_side_probability"] == pytest.approx(0.84)
    assert rendered["market_edge"] == pytest.approx(0.23)


def test_legacy_no_state_is_labeled_and_migrated_without_changing_entry():
    payload = {
        "city": "Amsterdam",
        "side": "NO",
        "expected_probability": 0.16,
        "score": 0.16,
        "latest_ask": 0.61,
        "entry_price": 0.61,
        "opened_at_utc": "2026-07-24T07:00:00+00:00",
    }
    assert migrate_probability_semantics(payload) is True
    assert payload["legacy_selection_under_v1"] is True
    assert payload["probability_yes"] == pytest.approx(0.16)
    assert payload["selected_side_probability"] == pytest.approx(0.84)
    assert payload["market_edge"] == pytest.approx(0.23)
    assert payload["score"] == pytest.approx(0.84)
    assert payload["entry_price"] == pytest.approx(0.61)
    assert payload["opened_at_utc"] == "2026-07-24T07:00:00+00:00"
