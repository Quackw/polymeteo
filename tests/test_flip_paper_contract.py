from __future__ import annotations

import json

import pytest

from work.flip_paper_contract import (
    compact_event_history,
    compact_historical_order_books,
    compact_position_history,
    POSITION_TIMELINE_LIMIT,
    demote_unprofitable_open_positions,
    empty_state,
    observe_snapshot,
    reconcile_legacy_official_positions,
    report,
    settle_position,
    settle_position_token,
    update_exit_comparisons,
)
from work.run_flip_paper_shadow import (
    apply_official_settlements,
    attach_causal_weather_facts,
    group_book_rows,
    run,
    update_open_positions,
)


def test_causal_weather_preserves_single_maximum_observation_identity() -> None:
    snapshot = {
        "captured_at_utc": "2026-07-29T06:01:00+00:00",
        "station": "ZGGG",
        "market_date": "2026-07-29",
        "market_unit": "C",
    }
    state = {
        "ZGGG": {
            "date": "2026-07-29",
            "day_max": 31,
            "day_max_time_local": "14:30",
            "last_good_metar_at": "2026-07-29T06:00:00+00:00",
            "last_good_metar": {"temp_c": 31, "source": "aviation_weather"},
            "last_source_qc_info": {"verification_ready_flag": True},
            "last_day_state_info": {},
            "last_max_alert_semantic_key": "market_confirmed_max|31",
        }
    }

    enriched = attach_causal_weather_facts(snapshot, state)

    facts = enriched["weather_facts"]
    assert facts["observed_max_time_local"] == "14:30"
    assert (
        facts["observed_max_observation_id"]
        == "ZGGG|2026-07-29|31|14:30"
    )
    assert facts["observed_max_semantic_key"] == "market_confirmed_max|31"


def test_future_weather_is_diagnostic_only_and_not_entry_evidence() -> None:
    snapshot = {
        "captured_at_utc": "2026-08-02T08:00:00+00:00",
        "station": "LIMC",
        "market_date": "2026-08-03",
        "market_unit": "C",
    }
    state = {
        "LIMC": {
            "date": "2026-08-03",
            "day_max": 36,
            "day_max_time_local": "16:50",
            "last_good_metar_at": "2026-08-03T14:50:00+00:00",
            "last_good_metar": {
                "temp_c": 36,
                "dewpoint_c": 15,
                "source": "NOAA txt",
            },
            "last_source_qc_info": {"verification_ready_flag": True},
            "last_day_state_info": {"state": "STALLING"},
        }
    }

    enriched = attach_causal_weather_facts(snapshot, state)
    facts = enriched["weather_facts"]

    assert facts["causal_snapshot_status"] == "future_weather_snapshot"
    assert facts["decision_influence"] is False
    assert facts["current_temp_c"] is None
    assert facts["observed_max_c"] is None
    assert facts["day_state"] is None
    assert facts["rejected_observation"]["current_temp_c"] == 36
    assert facts["rejected_observation"]["observed_max_c"] == 36


def test_embedded_fresh_flags_do_not_override_future_timestamp() -> None:
    snapshot = {
        "captured_at_utc": "2026-08-02T08:00:00+00:00",
        "station": "LIMC",
        "market_date": "2026-08-03",
        "weather_facts": {
            "date_aligned": True,
            "fresh": True,
            "weather_snapshot_utc": "2026-08-03T14:50:00+00:00",
            "current_temp_c": 36,
            "observed_max_c": 36,
            "source": "NOAA txt",
        },
    }

    enriched = attach_causal_weather_facts(snapshot, {})
    facts = enriched["weather_facts"]

    assert facts["causal_snapshot_status"] == "embedded_weather_not_causal"
    assert facts["decision_influence"] is False
    assert "current_temp_c" not in facts
    assert facts["rejected_observation"]["current_temp_c"] == 36


def snap(
    timestamp: str,
    first: int,
    first_probability: float,
    second: int,
    second_probability: float,
    *,
    city: str = "Hong Kong",
    date: str = "2026-07-25",
    late: bool = False,
) -> dict:
    return {
        "captured_at_utc": timestamp,
        "city": city,
        "station": "HKO",
        "market_date": date,
        "weather_reason": "new observed maximum with continued heating",
        "physical_confirmed": late,
        "timing_late": late,
        "ladder": [
            {
                "bucket": first,
                "probability": first_probability,
                "best_bid": max(0.01, first_probability - 0.02),
                "best_ask": min(0.99, first_probability + 0.02),
                "bid_depth": 100,
                "ask_depth": 100,
            },
            {
                "bucket": second,
                "probability": second_probability,
                "best_bid": max(0.01, second_probability - 0.02),
                "best_ask": min(0.99, second_probability + 0.02),
                "bid_depth": 100,
                "ask_depth": 100,
            },
        ],
    }


def real_snapshot(
    city: str,
    station: str,
    timestamp: str,
    probabilities: dict[int, float],
) -> dict:
    rows = []
    for bucket, probability in probabilities.items():
        rows.append({
            "captured_at_utc": timestamp,
            "city": city,
            "icao": station,
            "local_date": "2026-07-25",
            "event_slug": f"highest-temperature-in-{city.lower()}-on-july-25-2026",
            "condition_id": f"condition-{city}",
            "market_unit": "C",
            "side": "YES",
            "bucket_c": bucket,
            "bucket_label": str(bucket),
            "best_bid": round(probability - 0.01, 4),
            "best_ask": round(probability + 0.01, 4),
            "bids_top": [{"price": round(probability - 0.01, 4), "size": 100}],
            "asks_top": [{"price": round(probability + 0.01, 4), "size": 100}],
            "token_id": f"{city}-{bucket}-yes",
            "weather_facts": {
                "day_state": "HEATING_CONTINUES",
                "temperature_phase": "rising",
                "current_temp_market_unit": max(probabilities),
                "observed_max_market_unit": max(probabilities),
                "remaining_gain_c": 0.8,
                "cloud_cover_category": "FEW",
                "wind_speed_knots": 4,
                "source_quality_grade": "B",
                "source_conflict_flags": [],
            },
        })
    snapshots = group_book_rows(rows)
    assert len(snapshots) == 1
    return snapshots[0]


def open_training_position(
    city: str,
    station: str,
    old_bucket: int,
    new_bucket: int,
) -> tuple[dict, dict]:
    state = empty_state()
    for timestamp, old_probability, new_probability in (
        ("2026-07-27T05:00:00Z", 0.52, 0.48),
        ("2026-07-27T05:05:00Z", 0.47, 0.48),
        ("2026-07-27T05:10:00Z", 0.46, 0.49),
    ):
        snapshot = snap(
            timestamp,
            old_bucket,
            old_probability,
            new_bucket,
            new_probability,
            city=city,
            date="2026-07-27",
        )
        snapshot["station"] = station
        snapshot["fee_rate"] = 0.01
        for row in snapshot["ladder"]:
            row["token_id"] = f"{city}-{row['bucket']}-yes"
            row["bids"] = [{"price": row["best_bid"], "size": 100.0}]
            row["asks"] = [{"price": row["best_ask"], "size": 100.0}]
        observe_snapshot(state, snapshot)
    assert len(state["positions"]) == 1
    return state, state["positions"][0]


def test_upward_flip_needs_two_distinct_confirmations_and_opens_one_position() -> None:
    state = empty_state()
    assert observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.60, 34, 0.40)) == []
    first = observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.45, 34, 0.55))
    assert [row["stage"] for row in first] == ["possible"]
    assert first[0]["direction"] == "up"
    assert first[0]["execution"]["sell_old_bid"] == 0.43
    assert first[0]["execution"]["buy_new_ask"] == 0.57

    # Duplicate capture is not a second confirmation.
    assert observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.44, 34, 0.56)) == []
    second = observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.42, 34, 0.58))
    assert [row["stage"] for row in second] == ["confirmed"]
    assert second[0]["consecutive_confirmations"] == 2
    assert len(state["positions"]) == 1
    assert state["positions"][0]["bucket"] == 34


def test_downward_flip_and_false_reversion_are_both_recorded() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T10:00:00Z", 18, 0.40, 19, 0.60, city="Ankara"))
    possible = observe_snapshot(
        state, snap("2026-07-25T10:01:00Z", 18, 0.55, 19, 0.45, city="Ankara"),
    )
    assert possible[0]["direction"] == "down"
    assert possible[0]["stage"] == "possible"
    reverted = observe_snapshot(
        state, snap("2026-07-25T10:02:00Z", 18, 0.45, 19, 0.55, city="Ankara"),
    )
    assert reverted[0]["stage"] == "false"
    assert reverted[0]["diagnostic_reason"] == "leader_reverted_before_second_confirmation"


def test_late_flip_is_not_hidden_and_is_still_a_zero_or_money_observation() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.6, 34, 0.4))
    rows = observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.05, 34, 0.95, late=True))
    assert rows[0]["stage"] == "late"
    rows = observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.04, 34, 0.96, late=True))
    assert rows[0]["stage"] == "late"
    assert len(state["positions"]) == 1


def test_confirmed_reverse_flip_replaces_active_exposure_without_overlap() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.6, 34, 0.4))
    observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.4, 34, 0.6))
    observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.3, 34, 0.7))
    # A subsequent confirmed downward flip closes the old paper position and
    # opens the replacement through the current executable bid/ask.
    observe_snapshot(state, snap("2026-07-25T05:03:00Z", 33, 0.6, 34, 0.4))
    observe_snapshot(state, snap("2026-07-25T05:04:00Z", 33, 0.7, 34, 0.3))
    assert len(state["positions"]) == 2
    old, new = state["positions"]
    assert old["status"] == "closed_replaced"
    assert old["replacement_exit"]["executable"] is True
    assert new["status"] == "open"
    assert new["bucket"] == 33
    assert new["replaces_position_id"] == old["position_id"]
    assert list(state["active_exposures"].values()) == [new["position_id"]]
    assert state["observations"] == []
    summary = report(state)["summary"]
    assert summary["completed_replacements"] == 1
    assert summary["replacement_realized_pnl_usd"] == pytest.approx(
        old["realized_pnl_usd"]
    )


def test_parallel_exits_do_not_close_common_position_before_official_result() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.6, 34, 0.4))
    observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.49, 34, 0.51))
    observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.48, 34, 0.52))
    position = state["positions"][0]
    update_exit_comparisons(
        position,
        {"best_bid": 0.99, "bid_depth": 100},
        "2026-07-25T06:00:00Z",
        fee_rate=0.01,
    )
    assert all(
        position["exit_lanes"][name]["status"] == "closed_simulated"
        for name in ("quick", "profit_25", "profit_75")
    )
    assert position["exit_lanes"]["physical_confirmation"]["status"] == "open"
    assert position["status"] == "open"
    assert position["hold"]["status"] == "official_pending"
    assert len(state["active_exposures"]) == 1

    settle_position(state, position, 34, "2026-07-25T20:00:00Z")
    assert position["status"] == "closed_official"
    assert position["hold"]["pnl_usd"] > 0
    assert state["active_exposures"] == {}


def test_entry_that_cannot_profit_even_on_win_becomes_zero_dollar_observation() -> None:
    state = empty_state()
    for timestamp, first_probability, second_probability in (
        ("2026-07-25T21:25:00Z", 0.60, 0.40),
        ("2026-07-25T21:30:00Z", 0.004, 0.996),
        ("2026-07-25T21:35:00Z", 0.003, 0.997),
    ):
        snapshot = snap(
            timestamp,
            30,
            first_probability,
            29,
            second_probability,
            city="Madrid",
        )
        snapshot["fee_rate"] = 0.05
        observe_snapshot(state, snapshot)
    assert state["positions"] == []
    assert len(state["observations"]) == 1
    assert state["observations"][0]["paper_size_usd"] == 0.0
    assert (
        state["observations"][0]["reason"]
        == "negative_maximum_hold_pnl_after_entry_costs"
    )


def test_existing_unprofitable_open_position_is_demoted_recoverably() -> None:
    state = empty_state()
    state["positions"] = [{
        "position_id": "madrid-paper",
        "city": "Madrid",
        "market_date": "2026-07-25",
        "paper_size_usd": 1.0,
        "allocation": "active_exposure",
        "status": "open",
        "entry": {"shares": 1.005, "total_cost_usd": 1.05},
    }]
    state["active_exposures"] = {"Madrid|2026-07-25": "madrid-paper"}
    assert demote_unprofitable_open_positions(state) == 1
    assert state["positions"] == []
    assert state["active_exposures"] == {}
    assert state["observations"][0]["status"] == "not_opened"


def test_report_counts_both_directions_and_all_stages() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.6, 34, 0.4))
    observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.4, 34, 0.6))
    observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.3, 34, 0.7))
    payload = report(state)
    assert payload["summary"]["up"] == 2
    assert payload["summary"]["possible"] == 1
    assert payload["summary"]["confirmed"] == 1
    assert payload["live_permission"] is False


def test_event_compaction_preserves_cumulative_report_counts() -> None:
    state = empty_state()
    state["events"] = [
        {"stage": "possible", "direction": "up"},
        {"stage": "confirmed", "direction": "up"},
        {"stage": "false", "direction": "down"},
        {"stage": "late", "direction": "down"},
    ]

    assert compact_event_history(state, limit=2) == 2
    payload = report(state)

    assert len(state["events"]) == 2
    assert payload["summary"]["journal_rows"] == 4
    assert payload["summary"]["runtime_event_rows"] == 2
    assert payload["summary"]["archived_event_rows"] == 2
    assert payload["summary"]["possible"] == 1
    assert payload["summary"]["confirmed"] == 1
    assert payload["summary"]["false"] == 1
    assert payload["summary"]["late"] == 1
    assert payload["summary"]["up"] == 2
    assert payload["summary"]["down"] == 2
    assert payload["summary"]["weather_backed_events"] == 0
    assert payload["summary"]["weather_missing_or_date_misaligned_events"] == 4


def test_missing_weather_evidence_is_tagged_without_filtering_paper_entry() -> None:
    state = empty_state()
    observe_snapshot(state, snap("2026-07-25T05:00:00Z", 33, 0.60, 34, 0.40))
    observe_snapshot(state, snap("2026-07-25T05:01:00Z", 33, 0.45, 34, 0.55))
    observe_snapshot(state, snap("2026-07-25T05:02:00Z", 33, 0.40, 34, 0.60))

    assert len(state["positions"]) == 1
    assert (
        state["positions"][0]["weather_evidence_status"]
        == "paper_entry_with_evidence_warnings"
    )
    assert "weather_not_aligned_to_market_date" in (
        state["positions"][0]["weather_evidence_warnings"]
    )


def test_runner_cursor_is_idempotent_and_reads_first_new_appended_line(tmp_path) -> None:
    source = tmp_path / "snapshots.jsonl"
    outputs = tmp_path / "outputs"
    baseline = snap("2026-07-25T05:00:00Z", 33, 0.6, 34, 0.4)
    source.write_text(json.dumps(baseline) + "\n", encoding="utf-8")
    assert run(outputs, source)["summary"]["journal_rows"] == 0
    assert run(outputs, source)["summary"]["journal_rows"] == 0

    possible = snap("2026-07-25T05:01:00Z", 33, 0.4, 34, 0.6)
    with source.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(possible) + "\n")
    payload = run(outputs, source)
    assert payload["summary"]["journal_rows"] == 1
    assert payload["events"][0]["stage"] == "possible"
    journal = (outputs / "flip_paper_journal.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(journal) == 1


def test_runner_closeout_only_advances_cursor_without_new_flip_entry(tmp_path) -> None:
    source = tmp_path / "snapshots.jsonl"
    outputs = tmp_path / "outputs"
    rows = [
        snap("2026-07-25T05:00:00Z", 33, 0.60, 34, 0.40),
        snap("2026-07-25T05:01:00Z", 33, 0.45, 34, 0.55),
        snap("2026-07-25T05:02:00Z", 33, 0.40, 34, 0.60),
    ]
    source.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )

    payload = run(outputs, source, closeout_only=True)

    assert payload["input_contract"]["closeout_only"] is True
    assert payload["summary"]["journal_rows"] == 0
    assert payload["summary"]["money_positions"] == 0
    state = json.loads(
        (outputs / "flip_paper_contract_state.json").read_text(encoding="utf-8")
    )
    assert state["cursors"][str(source)] == source.stat().st_size


def test_read_jsonl_bounded_batch_keeps_cursor_at_next_unread_row(tmp_path) -> None:
    from work.run_flip_paper_shadow import read_jsonl

    source = tmp_path / "bounded.jsonl"
    rows = [{"row": value} for value in range(3)]
    source.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )
    first, cursor = read_jsonl(source, 0, max_rows=2)
    second, final_cursor = read_jsonl(source, cursor, max_rows=2)
    assert first == rows[:2]
    assert second == rows[2:]
    assert final_cursor == source.stat().st_size


def test_live_book_bootstrap_seeds_leader_without_historical_positions(tmp_path) -> None:
    outputs = tmp_path / "outputs"
    books = tmp_path / "books"
    books.mkdir()
    path = books / "books_2026-07-25.jsonl"
    rows = []
    for timestamp, probabilities in (
        ("2026-07-25T05:00:00Z", {32: 0.60, 33: 0.40}),
        ("2026-07-25T05:05:00Z", {32: 0.45, 33: 0.55}),
        ("2026-07-25T05:10:00Z", {32: 0.40, 33: 0.60}),
    ):
        snapshot = real_snapshot("Panama", "MPTO", timestamp, probabilities)
        for row in snapshot["ladder"]:
            rows.append({
                "captured_at_utc": snapshot["captured_at_utc"],
                "city": snapshot["city"],
                "icao": snapshot["station"],
                "local_date": snapshot["market_date"],
                "event_slug": snapshot["event_slug"],
                "market_unit": "C",
                "side": "YES",
                "bucket_c": row["bucket"],
                "best_bid": row["best_bid"],
                "best_ask": row["best_ask"],
                "bids_top": row["bids"],
                "asks_top": row["asks"],
                "token_id": row["token_id"],
                "weather_facts": snapshot["weather_facts"],
            })
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows),
        encoding="utf-8",
    )

    payload = run(outputs, book_dirs=[books], bootstrap_bytes=1024 * 1024)
    state = json.loads(
        (outputs / "flip_paper_contract_state.json").read_text(encoding="utf-8")
    )
    assert payload["summary"]["journal_rows"] == 0
    assert payload["summary"]["money_positions"] == 0
    assert state["leaders"]["Panama|2026-07-25"] == 33
    assert state["bootstrap_contract"]["historical_positions_created"] is False
    assert not (outputs / "flip_paper_journal.jsonl").exists()


def test_real_ladder_book_rows_form_yes_snapshot_with_share_depth_and_weather() -> None:
    common = {
        "captured_at_utc": "2026-07-25T05:02:09+00:00",
        "city": "Hong Kong 🇭🇰",
        "icao": "HKO",
        "local_date": "2026-07-25",
        "event_slug": "highest-temperature-in-hong-kong-on-july-25-2026",
        "condition_id": "0xabc",
        "market_unit": "C",
        "side": "YES",
        "weather_facts": {
            "day_state": "HEATING_CONTINUES",
            "temperature_phase": "rising",
            "current_temp_market_unit": 34.0,
            "observed_max_market_unit": 34.0,
            "remaining_gain_c": 0.8,
            "cloud_cover_category": "FEW",
            "wind_speed_knots": 3,
            "source_quality_grade": "B",
            "source_conflict_flags": [],
            "date_aligned": True,
            "fresh": True,
        },
    }
    rows = [
        {
            **common,
            "bucket_c": 33,
            "bucket_label": "33",
            "best_bid": 0.42,
            "best_ask": 0.46,
            "bids_top": [{"price": 0.42, "size": 8}, {"price": 0.41, "size": 2.5}],
            "asks_top": [{"price": 0.46, "size": 7}],
            "bid_depth_usd": 9999,
            "ask_depth_usd": 9999,
            "token_id": "yes-33",
        },
        {
            **common,
            "bucket_c": 34,
            "bucket_label": "34",
            "best_bid": 0.52,
            "best_ask": 0.56,
            "bids_top": [{"price": 0.52, "size": 12}],
            "asks_top": [{"price": 0.56, "size": 5}, {"price": 0.57, "size": 6}],
            "bid_depth_usd": 8888,
            "ask_depth_usd": 8888,
            "token_id": "yes-34",
        },
        # The paired NO row is present in real files and must not enter the
        # probability ladder.
        {
            **common,
            "side": "NO",
            "bucket_c": 34,
            "best_bid": 0.44,
            "best_ask": 0.48,
        },
    ]
    snapshots = group_book_rows(rows)
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    by_bucket = {row["bucket"]: row for row in snapshot["ladder"]}
    assert by_bucket[33]["probability"] == 0.44
    assert by_bucket[33]["probability_method"] == "midpoint_of_executable_bid_ask"
    assert by_bucket[33]["bid_depth"] == 10.5
    assert by_bucket[34]["ask_depth"] == 11
    assert by_bucket[34]["depth_unit"] == "shares"
    assert snapshot["physical_confirmed"] is True
    assert "state=HEATING_CONTINUES" in snapshot["weather_reason"]
    assert "remaining_gain_c=0.8" in snapshot["weather_reason"]


def test_bootstrap_tail_drops_first_possibly_partial_capture_group() -> None:
    first = real_snapshot("Panama", "MPTO", "2026-07-25T05:00:00Z", {32: 0.6, 33: 0.4})
    second = real_snapshot("Panama", "MPTO", "2026-07-25T05:05:00Z", {32: 0.4, 33: 0.6})
    rows = []
    for snapshot in (first, second):
        for row in snapshot["ladder"]:
            rows.append({
                "captured_at_utc": snapshot["captured_at_utc"],
                "city": snapshot["city"],
                "icao": snapshot["station"],
                "local_date": snapshot["market_date"],
                "event_slug": snapshot["event_slug"],
                "side": "YES",
                "bucket_c": row["bucket"],
                "best_bid": row["best_bid"],
                "best_ask": row["best_ask"],
                "bids_top": row["bids"],
                "asks_top": row["asks"],
            })
    kept = group_book_rows(rows, drop_first_group=True)
    assert len(kept) == 1
    assert kept[0]["captured_at_utc"] == "2026-07-25T05:05:00Z"


@pytest.mark.parametrize(
    ("city", "station", "old_bucket", "new_bucket", "direction"),
    [
        ("Panama", "MPTO", 32, 33, "up"),
        ("Madrid", "LEMD", 30, 29, "down"),
        ("Hong-Kong", "HKO", 33, 34, "up"),
    ],
)
def test_screen_cases_confirm_expected_adjacent_flip_from_real_book_snapshots(
    city: str,
    station: str,
    old_bucket: int,
    new_bucket: int,
    direction: str,
) -> None:
    state = empty_state()
    for timestamp, old_probability, new_probability in (
        ("2026-07-25T05:00:00Z", 0.60, 0.40),
        ("2026-07-25T05:05:00Z", 0.45, 0.55),
        ("2026-07-25T05:10:00Z", 0.40, 0.60),
    ):
        observe_snapshot(
            state,
            real_snapshot(
                city, station, timestamp,
                {old_bucket: old_probability, new_bucket: new_probability},
            ),
        )
    confirmed = [row for row in state["events"] if row["stage"] == "confirmed"]
    assert len(confirmed) == 1
    assert confirmed[0]["old_leader_bucket"] == old_bucket
    assert confirmed[0]["new_neighbor_bucket"] == new_bucket
    assert confirmed[0]["direction"] == direction


def test_ankara_real_book_replay_confirms_19_to_18_then_18_to_17() -> None:
    state = empty_state()
    sequence = [
        ("2026-07-25T10:00:00Z", {19: 0.60, 18: 0.40}),
        ("2026-07-25T10:05:00Z", {19: 0.45, 18: 0.55}),
        ("2026-07-25T10:10:00Z", {19: 0.40, 18: 0.60}),
        ("2026-07-25T10:15:00Z", {18: 0.45, 17: 0.55}),
        ("2026-07-25T10:20:00Z", {18: 0.40, 17: 0.60}),
    ]
    for timestamp, probabilities in sequence:
        observe_snapshot(state, real_snapshot("Ankara", "LTAC", timestamp, probabilities))
    confirmed = [row for row in state["events"] if row["stage"] == "confirmed"]
    assert [(row["old_leader_bucket"], row["new_neighbor_bucket"]) for row in confirmed] == [
        (19, 18),
        (18, 17),
    ]
    assert all(row["direction"] == "down" for row in confirmed)


def test_munich_28_to_27_closes_old_position_with_fee_and_opens_replacement() -> None:
    state = empty_state()
    # First establish a real active 28°C paper position.
    for timestamp, old_probability, new_probability in (
        ("2026-07-26T10:00:00Z", 0.60, 0.40),
        ("2026-07-26T10:05:00Z", 0.45, 0.55),
        ("2026-07-26T10:10:00Z", 0.40, 0.60),
    ):
        snapshot = snap(
            timestamp, 29, old_probability, 28, new_probability,
            city="Munich",
        )
        snapshot["fee_rate"] = 0.05
        observe_snapshot(state, snapshot)
    old_position = state["positions"][0]
    old_shares = old_position["entry"]["shares"]

    for timestamp, old_probability, new_probability in (
        ("2026-07-26T10:15:00Z", 0.45, 0.55),
        ("2026-07-26T10:20:00Z", 0.40, 0.60),
    ):
        snapshot = snap(
            timestamp, 28, old_probability, 27, new_probability,
            city="Munich",
        )
        snapshot["fee_rate"] = 0.05
        observe_snapshot(state, snapshot)

    assert len(state["positions"]) == 2
    old_position, replacement = state["positions"]
    assert old_position["status"] == "closed_replaced"
    assert old_position["replacement_exit"]["proceeds_usd"] == pytest.approx(
        old_shares * 0.38 * 0.95
    )
    assert old_position["realized_pnl_usd"] == pytest.approx(
        old_position["replacement_exit"]["pnl_usd"]
    )
    assert replacement["bucket"] == 27
    assert replacement["status"] == "open"
    assert replacement["allocation"] == "active_replacement"
    assert replacement["replaces_position_id"] == old_position["position_id"]
    assert state["active_exposures"] == {
        "Munich|2026-07-25": replacement["position_id"],
    }


def test_paris_stale_29_to_26_confirms_after_two_snapshots_and_syncs_leader() -> None:
    state = empty_state()
    # Establish 29°C as both leader and active paper position.
    for timestamp, old_probability, new_probability in (
        ("2026-07-26T11:00:00Z", 0.60, 0.40),
        ("2026-07-26T11:05:00Z", 0.45, 0.55),
        ("2026-07-26T11:10:00Z", 0.40, 0.60),
    ):
        observe_snapshot(
            state,
            snap(
                timestamp, 30, old_probability, 29, new_probability,
                city="Paris",
            ),
        )
    old_position = state["positions"][0]

    first = observe_snapshot(
        state,
        snap("2026-07-26T11:15:00Z", 29, 0.40, 26, 0.60, city="Paris"),
    )
    second = observe_snapshot(
        state,
        snap("2026-07-26T11:20:00Z", 29, 0.35, 26, 0.65, city="Paris"),
    )

    assert first[0]["stage"] == "possible"
    assert first[0]["transition_kind"] == "non_adjacent"
    assert first[0]["diagnostic_reason"] == "non_adjacent_transition_pending_confirmation"
    assert second[0]["stage"] == "confirmed"
    assert second[0]["old_leader_bucket"] == 29
    assert second[0]["new_neighbor_bucket"] == 26
    assert second[0]["bucket_distance"] == 3
    assert (
        second[0]["diagnostic_reason"]
        == "non_adjacent_transition_confirmed_leader_sync"
    )
    assert state["leaders"]["Paris|2026-07-25"] == 26
    assert old_position["status"] == "closed_replaced"
    replacement = state["positions"][1]
    assert replacement["bucket"] == 26
    assert replacement["status"] == "open"
    assert state["active_exposures"]["Paris|2026-07-25"] == replacement["position_id"]


def test_sequential_depth_and_fees_are_included_in_entry_exit_and_hold() -> None:
    state = empty_state()
    snapshots = [
        snap("2026-07-25T05:00:00Z", 33, 0.60, 34, 0.40),
        snap("2026-07-25T05:05:00Z", 33, 0.45, 34, 0.55),
        snap("2026-07-25T05:10:00Z", 33, 0.40, 34, 0.60),
    ]
    for snapshot in snapshots:
        snapshot["fee_rate"] = 0.05
        snapshot["ladder"][1]["token_id"] = "winner-token"
        snapshot["ladder"][1]["asks"] = [
            {"price": 0.61, "size": 1.0},
            {"price": 0.65, "size": 1.0},
        ]
        snapshot["ladder"][1]["ask_depth"] = 2.0
        observe_snapshot(state, snapshot)
    position = state["positions"][0]
    assert position["entry"]["fill_method"] == "sequential_visible_ask_levels"
    assert position["entry"]["entry_price"] > 0.61
    assert position["entry"]["entry_fee_usd"] == pytest.approx(0.05)
    assert position["entry"]["total_cost_usd"] == pytest.approx(1.05)
    assert position["entry"]["book_evidence"]["asks"][0] == {
        "price": 0.61,
        "size": 1.0,
    }

    update_exit_comparisons(
        position,
        {
            "best_bid": 0.80,
            "bid_depth": 2.0,
            "bids": [{"price": 0.80, "size": 1.0}, {"price": 0.75, "size": 1.0}],
        },
        "2026-07-25T06:00:00Z",
        fee_rate=0.05,
    )
    quote = position["latest_executable_quote"]
    assert quote["fill_method"] == "sequential_visible_bid_levels"
    assert quote["average_exit_price"] < 0.80
    assert quote["gross_proceeds_usd"] > quote["proceeds_usd"]
    assert quote["exit_fee_usd"] > 0
    assert quote["pnl_usd"] == pytest.approx(quote["proceeds_usd"] - 1.05)
    assert position["execution_timeline"][-1]["bids"][0] == {
        "price": 0.80,
        "size": 1.0,
    }

    settle_position_token(state, position, 1.0, "2026-07-25T20:00:00Z")
    assert position["hold"]["pnl_usd"] == pytest.approx(
        position["entry"]["shares"] - position["entry"]["total_cost_usd"]
    )


@pytest.mark.parametrize(
    ("city", "station", "old_bucket", "new_bucket"),
    [
        ("Munich", "EDDM", 28, 27),
        ("Guangzhou", "ZGGG", 31, 32),
        ("Shenzhen", "ZGSZ", 30, 31),
    ],
)
def test_forecast_warning_preserves_hold_and_all_exit_results_are_independent(
    city: str,
    station: str,
    old_bucket: int,
    new_bucket: int,
) -> None:
    state, position = open_training_position(
        city,
        station,
        old_bucket,
        new_bucket,
    )
    assert position["settlement_station"] == station
    assert position["entry"]["book_evidence"]["best_ask"] == pytest.approx(0.51)
    assert position["entry"]["book_evidence"]["ask_depth"] == 100

    update_exit_comparisons(
        position,
        {
            "best_bid": 0.99,
            "best_ask": 1.0,
            "bid_depth": 100,
            "ask_depth": 100,
            "bids": [{"price": 0.99, "size": 100}],
            "asks": [{"price": 1.0, "size": 100}],
        },
        "2026-07-27T06:00:00Z",
        fee_rate=0.01,
        management_signal={
            "source": "forecast",
            "reason": "MODEL_ZONE_INVALIDATED_TWICE",
        },
        weather_facts={
            "day_state": "HEATING_CONTINUES",
            "temperature_phase": "rising",
        },
    )

    for name in ("quick", "profit_25", "profit_75"):
        lane = position["exit_lanes"][name]
        assert lane["status"] == "closed_simulated"
        assert lane["exit"]["exit_fee_usd"] > 0
        assert lane["exit"]["pnl_usd"] == pytest.approx(
            lane["exit"]["proceeds_usd"]
            - position["entry"]["total_cost_usd"]
        )
    assert position["exit_lanes"]["physical_confirmation"]["status"] == "open"
    assert position["hold"]["status"] == "official_pending"
    assert position["hold"]["policy"] == "forecast_warning_cannot_close_hold"
    assert len(position["hold"]["forecast_warnings_ignored"]) == 1

    update_exit_comparisons(
        position,
        {
            "best_bid": 0.95,
            "best_ask": 0.97,
            "bid_depth": 100,
            "ask_depth": 100,
            "bids": [{"price": 0.95, "size": 100}],
            "asks": [{"price": 0.97, "size": 100}],
        },
        "2026-07-27T06:30:00Z",
        fee_rate=0.01,
        physical_confirmation={
            "confirmed": True,
            "settlement_station": station,
            "observation_station": station,
            "settlement_station_match": True,
            "weather_date_aligned": True,
            "weather_fresh": True,
        },
        weather_facts={
            "day_state": "HEATING_CONTINUES",
            "observed_max_market_unit": new_bucket,
        },
    )
    physical = position["exit_lanes"]["physical_confirmation"]
    assert physical["status"] == "closed_simulated"
    assert physical["exit_reason"] == "settlement_station_physical_confirmation"
    assert physical["physical_confirmation"]["observation_station"] == station
    assert position["hold"]["status"] == "official_pending"
    assert position["status"] == "open"
    assert state["active_exposures"] == {
        f"{city}|2026-07-27": position["position_id"],
    }

    # A rain/cloud dip may be recorded after confirmation, but it must not
    # destroy either the completed physical lane or the official hold lane.
    update_exit_comparisons(
        position,
        {
            "best_bid": 0.40,
            "best_ask": 0.45,
            "bid_depth": 100,
            "ask_depth": 100,
        },
        "2026-07-27T07:00:00Z",
        fee_rate=0.01,
        management_signal={
            "source": "forecast",
            "reason": "SHORT_CONVECTIVE_DIP",
        },
        weather_facts={
            "day_state": "HEATING_LIMITED",
            "temperature_phase": "temporary_dip",
        },
    )
    assert physical["status"] == "closed_simulated"
    assert position["hold"]["status"] == "official_pending"


def test_hong_kong_nearby_vhhh_cannot_trigger_hko_physical_exit() -> None:
    state, position = open_training_position("Hong Kong", "HKO", 29, 28)

    update_open_positions(
        state,
        {
            "captured_at_utc": "2026-07-27T06:00:00Z",
            "city": "Hong Kong",
            "station": "VHHH",
            "market_date": "2026-07-27",
            "fee_rate": 0.01,
            "physical_confirmed": True,
            "weather_facts": {
                "observed_max_market_unit": 30,
                "day_state": "HEATING_CONTINUES",
                "date_aligned": True,
                "fresh": True,
            },
            "ladder": [{
                "bucket": 28,
                "best_bid": 0.70,
                "best_ask": 0.73,
                "bid_depth": 100,
                "ask_depth": 100,
                "bids": [{"price": 0.70, "size": 100}],
                "asks": [{"price": 0.73, "size": 100}],
            }],
        },
    )
    physical = position["exit_lanes"]["physical_confirmation"]
    assert physical["status"] == "open"
    assert position["physical_reference_rejections"][-1]["observation_station"] == "VHHH"
    assert position["physical_reference_rejections"][-1]["settlement_station"] == "HKO"
    assert position["hold"]["status"] == "official_pending"

    update_open_positions(
        state,
        {
            "captured_at_utc": "2026-07-27T06:30:00Z",
            "city": "Hong Kong",
            "station": "HKO",
            "market_date": "2026-07-27",
            "fee_rate": 0.01,
            "physical_confirmed": True,
            "weather_facts": {
                "observed_max_market_unit": 28,
                "day_state": "HEATING_LIMITED",
                "date_aligned": True,
                "fresh": True,
            },
            "ladder": [{
                "bucket": 28,
                "best_bid": 0.80,
                "best_ask": 0.82,
                "bid_depth": 100,
                "ask_depth": 100,
                "bids": [{"price": 0.80, "size": 100}],
                "asks": [{"price": 0.82, "size": 100}],
            }],
        },
    )
    assert physical["status"] == "closed_simulated"
    assert physical["physical_confirmation"]["observation_station"] == "HKO"
    assert position["hold"]["status"] == "official_pending"


def test_position_audit_timelines_are_deduplicated_and_bounded() -> None:
    _, position = open_training_position("Guangzhou", "ZGGG", 31, 32)
    book = {
        "best_bid": 0.40,
        "best_ask": 0.45,
        "bid_depth": 100,
        "ask_depth": 100,
        "bids": [{"price": 0.40, "size": 100}],
        "asks": [{"price": 0.45, "size": 100}],
    }
    total_updates = POSITION_TIMELINE_LIMIT + 44
    for index in range(total_updates):
        update_exit_comparisons(
            position,
            book,
            f"2026-07-27T{index // 60:02d}:{index % 60:02d}:00Z",
            fee_rate=0.01,
            management_signal={
                "source": "forecast",
                "reason": "MODEL_ZONE_INVALIDATED_TWICE",
                "sequence": index,
            },
        )

    assert len(position["execution_timeline"]) == POSITION_TIMELINE_LIMIT
    assert len(position["management_timeline"]) == POSITION_TIMELINE_LIMIT
    assert (
        len(position["hold"]["forecast_warnings_ignored"])
        == POSITION_TIMELINE_LIMIT
    )
    assert position["management_timeline"][0]["sequence"] == 44
    assert position["management_timeline"][-1]["sequence"] == total_updates - 1

    # Replaying the exact same captured record is idempotent.
    last_management = len(position["management_timeline"])
    last_execution = len(position["execution_timeline"])
    update_exit_comparisons(
        position,
        book,
        f"2026-07-27T{(total_updates - 1) // 60:02d}:"
        f"{(total_updates - 1) % 60:02d}:00Z",
        fee_rate=0.01,
        management_signal={
            "source": "forecast",
            "reason": "MODEL_ZONE_INVALIDATED_TWICE",
            "sequence": total_updates - 1,
        },
    )
    assert len(position["management_timeline"]) == last_management
    assert len(position["execution_timeline"]) == last_execution


def test_manila_blocked_replacement_is_kept_as_independent_comparison() -> None:
    state = empty_state()
    first_snapshots = (
        snap("2026-07-27T02:00:00Z", 31, 0.60, 32, 0.40, city="Manila", date="2026-07-27"),
        snap("2026-07-27T02:05:00Z", 31, 0.45, 32, 0.55, city="Manila", date="2026-07-27"),
        snap("2026-07-27T02:10:00Z", 31, 0.40, 32, 0.60, city="Manila", date="2026-07-27"),
    )
    for snapshot in first_snapshots:
        snapshot["station"] = "RPLL"
        for row in snapshot["ladder"]:
            row["token_id"] = f"RPLL-{int(row['bucket'])}"
        observe_snapshot(state, snapshot)
    assert state["positions"][0]["bucket"] == 32

    later_snapshots = (
        snap("2026-07-27T03:50:00Z", 32, 0.55, 33, 0.45, city="Manila", date="2026-07-27"),
        snap("2026-07-27T03:55:00Z", 32, 0.38, 33, 0.62, city="Manila", date="2026-07-27"),
        snap("2026-07-27T04:00:00Z", 32, 0.35, 33, 0.65, city="Manila", date="2026-07-27"),
    )
    for snapshot in later_snapshots:
        snapshot["station"] = "RPLL"
        snapshot["weather_facts"] = {
            "day_state": "HEATING_CONTINUES",
            "current_temp_market_unit": 31,
            "observed_max_market_unit": 31,
            "remaining_gain_c": 1.0,
        }
        snapshot["management_signal"] = {
            "source": "aviation_weather",
            "signal": "protect_hold_lane",
        }
        for row in snapshot["ladder"]:
            row["token_id"] = f"RPLL-{int(row['bucket'])}"
            if row["bucket"] == 32:
                row["best_bid"] = None
                row["bid_depth"] = 0
        observe_snapshot(state, snapshot)

    assert len(state["positions"]) == 1
    assert state["positions"][0]["bucket"] == 32
    assert len(state["comparison_positions"]) == 1
    comparison = state["comparison_positions"][0]
    assert comparison["bucket"] == 33
    assert comparison["paper_size_usd"] == 0
    assert comparison["comparison_notional_usd"] == 1
    assert comparison["non_portfolio_comparison"] is True
    assert comparison["weather_facts"]["day_state"] == "HEATING_CONTINUES"
    assert state["observations"][-1]["comparison_position_id"] == comparison["position_id"]

    settle_position_token(
        state,
        comparison,
        1.0,
        "2026-07-27T20:00:00Z",
    )
    payload = report(state)
    assert payload["summary"]["one_city_rule_comparisons_officially_closed"] == 1
    assert payload["summary"]["one_city_rule_comparison_hold_pnl_usd"] > 0
    assert len(state["active_exposures"]) == 1


def test_singapore_early_entry_keeps_independent_hold_result() -> None:
    state, position = open_training_position("Singapore", "WSSS", 31, 32)
    position["entry"]["shares"] = 5.88235294
    position["entry"]["entry_cash_usd"] = 1.0
    position["entry"]["entry_fee_usd"] = 0.05
    position["entry"]["total_cost_usd"] = 1.05

    update_exit_comparisons(
        position,
        {
            "best_bid": 0.19,
            "best_ask": 0.20,
            "bid_depth": 100,
            "ask_depth": 100,
            "bids": [{"price": 0.19, "size": 100}],
            "asks": [{"price": 0.20, "size": 100}],
        },
        "2026-07-27T03:00:00Z",
        fee_rate=0.05,
    )
    quick_pnl = position["exit_lanes"]["quick"]["exit"]["pnl_usd"]
    settle_position_token(state, position, 1.0, "2026-07-27T20:00:00Z")

    assert quick_pnl > 0
    assert position["hold"]["pnl_usd"] > quick_pnl
    assert position["hold"]["pnl_usd"] == pytest.approx(4.83235294)
    assert position["realized_pnl_usd"] == pytest.approx(4.83235294)
    assert position["accounting_status"] == "official_reconciled"
    assert position["paper_contract_version"]


def test_legacy_official_position_gets_audit_fields_without_inventing_history() -> None:
    state, position = open_training_position("Manila", "RPLL", 32, 33)
    settle_position_token(state, position, 1.0, "2026-07-30T20:00:00Z")
    for key in (
        "realized_pnl_usd", "official_payout_usd", "accounting_status",
        "paper_contract_version", "decision_passport",
    ):
        position.pop(key, None)

    assert reconcile_legacy_official_positions(state) == 1
    assert position["realized_pnl_usd"] == position["hold"]["pnl_usd"]
    assert position["official_payout_usd"] == position["hold"]["payout_usd"]
    assert position["paper_contract_version"] == "legacy_unversioned"
    assert position["decision_passport"]["status"] == "not_captured_at_entry"


def test_closed_positions_keep_selected_evidence_but_bound_raw_book_history() -> None:
    state, position = open_training_position("Seoul", "RKSS", 30, 31)
    for minute in range(40):
        update_exit_comparisons(
            position,
            {
                "best_bid": 0.60,
                "best_ask": 0.62,
                "bid_depth": 100,
                "ask_depth": 100,
                "bids": [{"price": 0.60, "size": 100}],
                "asks": [{"price": 0.62, "size": 100}],
            },
            f"2026-07-30T10:{minute:02d}:00Z",
        )
    settle_position_token(state, position, 1.0, "2026-07-30T20:00:00Z")

    assert compact_position_history(state) >= 34
    assert len(position["execution_timeline"]) == 6
    assert position["entry"]["book_evidence"]["best_ask"] == pytest.approx(0.51)
    assert position["hold"]["status"] == "closed_official"


def test_historical_book_compaction_keeps_best_visible_levels_and_fill_result() -> None:
    state, position = open_training_position("Seoul", "RKSS", 30, 31)
    evidence = position["entry"]["book_evidence"]
    evidence["asks"] = [
        {"price": 0.51 + index / 1000, "size": 1.0}
        for index in range(12)
    ]
    position["entry"]["entry_price"] = 0.51

    assert compact_historical_order_books(state) == 4
    assert len(evidence["asks"]) == 8
    assert evidence["asks"][0] == {"price": 0.51, "size": 1.0}
    assert position["entry"]["entry_price"] == pytest.approx(0.51)


def test_legacy_position_station_is_backfilled_from_same_city_date_snapshot() -> None:
    state, position = open_training_position("Singapore", "WSSS", 31, 32)
    position["settlement_station"] = None
    position["exit_lanes"].pop("physical_confirmation")

    update_open_positions(
        state,
        {
            "captured_at_utc": "2026-07-27T06:30:00Z",
            "city": "Singapore",
            "station": "WSSS",
            "market_date": "2026-07-27",
            "weather_facts": {
                "observed_max_market_unit": 32,
                "day_state": "HEATING_CONTINUES",
                "date_aligned": True,
                "fresh": True,
            },
            "ladder": [{
                "bucket": 32,
                "best_bid": 0.90,
                "best_ask": 0.92,
                "bid_depth": 100,
                "ask_depth": 100,
                "bids": [{"price": 0.90, "size": 100}],
                "asks": [{"price": 0.92, "size": 100}],
            }],
        },
    )

    assert position["settlement_station"] == "WSSS"
    assert (
        position["settlement_station_provenance"]
        == "same_city_date_ladder_snapshot_backfill"
    )
    assert position["exit_lanes"]["physical_confirmation"]["legacy_lane_backfilled"] is True
    assert position["exit_lanes"]["physical_confirmation"]["status"] == "closed_simulated"
    assert position["physical_confirmation"]["settlement_station_match"] is True


def test_legacy_physical_lane_is_backfilled_on_later_cycle_too() -> None:
    state, position = open_training_position("Manila", "RPLL", 31, 32)
    position["exit_lanes"].pop("physical_confirmation")
    assert position["settlement_station"] == "RPLL"

    update_open_positions(
        state,
        {
            "captured_at_utc": "2026-07-27T06:35:00Z",
            "city": "Manila",
            "station": "RPLL",
            "market_date": "2026-07-27",
            "weather_facts": {
                "observed_max_market_unit": 32,
                "day_state": "HEATING_CONTINUES",
                "date_aligned": True,
                "fresh": True,
            },
            "ladder": [{
                "bucket": 32,
                "best_bid": 0.90,
                "best_ask": 0.92,
                "bid_depth": 100,
                "ask_depth": 100,
                "bids": [{"price": 0.90, "size": 100}],
                "asks": [{"price": 0.92, "size": 100}],
            }],
        },
    )

    physical = position["exit_lanes"]["physical_confirmation"]
    assert physical["legacy_lane_backfilled"] is True
    assert physical["settlement_station"] == "RPLL"
    assert physical["status"] == "closed_simulated"


@pytest.mark.parametrize(("token_payout", "expected_sign"), [(1.0, 1), (0.0, -1)])
def test_runner_officially_settles_exact_yes_token(
    tmp_path,
    token_payout: float,
    expected_sign: int,
) -> None:
    state = empty_state()
    for timestamp, old_probability, new_probability in (
        ("2026-07-25T05:00:00Z", 0.60, 0.40),
        ("2026-07-25T05:05:00Z", 0.45, 0.55),
        ("2026-07-25T05:10:00Z", 0.40, 0.60),
    ):
        observe_snapshot(
            state,
            real_snapshot(
                "Panama", "MPTO", timestamp,
                {32: old_probability, 33: new_probability},
            ),
        )
    position = state["positions"][0]
    cache = tmp_path / "pair_market_settlement_cache.json"
    cache.write_text(json.dumps({
        "panama-event": {
            "resolution_status": "resolved",
            "closed_time": "2026-07-25T20:00:00Z",
            "token_settlements": {position["token_id"]: token_payout},
        },
    }), encoding="utf-8")
    assert apply_official_settlements(state, cache) == 1
    assert position["hold"]["settlement_evidence"] == "official_exact_token_payout"
    assert position["hold"]["official_token_payout"] == token_payout
    assert position["hold"]["pnl_usd"] * expected_sign > 0
