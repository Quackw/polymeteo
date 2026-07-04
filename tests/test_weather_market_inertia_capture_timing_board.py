from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_capture_timing_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def raw_closeout_row(**overrides: object) -> dict:
    row = {
        "raw_watch_case_key": "HKO|2026-06-28|pre_peak_stall_upper_NO|NO|32",
        "first_seen_at_utc": "2026-06-28T10:52:53+00:00",
        "last_seen_at_utc": "2026-06-28T14:43:44+00:00",
        "closeout_status": "pending_truth",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-28",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "entry_no_price": 0.002,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "quote_capture_status": "blocked_after_fact",
        "quote_capture_blocker_reason": "after_fact_market_moved",
    }
    row.update(overrides)
    return row


def quote_row(**overrides: object) -> dict:
    row = {
        "capture_status": "blocked_late_hold",
        "capture_blocker_reason": "late_hold:cancelled",
        "icao": "RJTT",
        "city": "Tokyo",
        "local_date": "2026-06-28",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 27,
        "entry_no_price": 0.01,
        "paper_permission": "paper_blocked_by_signal_state",
    }
    row.update(overrides)
    return row


def test_capture_timing_board_separates_after_fact_and_late_rows(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": [raw_closeout_row()]})
    write_json(quote, {"generated_at_utc": "2026-06-28T11:00:00+00:00", "rows": [quote_row()]})
    write_json(early, {"rows": []})
    loop.write_text(
        "\n".join(
            [
                "[2026-06-28T10:40:00Z] market_inertia_early_capture_loop start interval=300s max_runs=72 max_load_1m=1.75",
                "[2026-06-28T10:52:53Z] run=11 trigger_done",
                "[2026-06-28T11:02:53Z] run=12 skipped_high_load",
                "[2026-06-28T11:20:00Z] market_inertia_early_capture_loop start interval=180s max_runs=120 max_load_1m=2.75",
                "[2026-06-28T11:22:53Z] run=1 trigger_done",
            ]
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        raw_closeout_json=raw,
        quote_capture_json=quote,
        early_watch_json=early,
        loop_log=loop,
        generated_at_utc="2026-06-28T12:00:00+00:00",
    )

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["by_capture_timing_status"] == {"after_fact": 1, "late": 1}
    assert payload["summary"]["loop_trigger_runs"] == 2
    assert payload["summary"]["loop_skipped_high_load"] == 1
    assert payload["summary"]["latest_session_started_at_utc"] == "2026-06-28T11:20:00+00:00"
    assert payload["summary"]["latest_session_interval_seconds"] == 180
    assert payload["summary"]["latest_session_max_load_1m"] == 2.75
    assert payload["summary"]["latest_session_trigger_runs"] == 1
    assert payload["summary"]["latest_session_skipped_high_load"] == 0
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["HKO"]["recommended_capture_shift"] == "start_at_least_30m_before_first_seen"
    assert by_icao["HKO"]["recommended_start_at_utc"] == "2026-06-28T10:22:53+00:00"
    assert by_icao["RJTT"]["recommended_capture_shift"] == "start_at_least_15m_before_first_seen"


def test_capture_timing_board_flags_micro_price_liquidity(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": [raw_closeout_row(entry_no_price=0.0005, closeout_status="raw_watch_win", paper_pnl_usd=1999.0)]})
    write_json(quote, {"rows": []})
    write_json(early, {"rows": []})
    loop.write_text("", encoding="utf-8")

    payload = build_payload(raw_closeout_json=raw, quote_capture_json=quote, early_watch_json=early, loop_log=loop)

    assert payload["summary"]["micro_price_rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["rows"][0]["next_action"] == "verify_micro_price_liquidity_before_any_promotion"


def test_capture_timing_board_classifies_pre_cancelled_reprice_focus(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(
        early,
        {
            "generated_at_utc": "2026-07-04T05:10:00+00:00",
            "rows": [
                {
                    "watch_status": "pre_cancelled_reprice_focus",
                    "watch_reason": "book_visible_after_signal_cancelled_and_no_repriced",
                    "icao": "LEMD",
                    "city": "Madrid",
                    "local_date": "2026-07-04",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 39,
                    "entry_no_price": 0.4,
                    "preflip_signal_status": "cancelled",
                    "quote_capture_status": "no_not_cheap_now",
                    "quote_capture_blocker_reason": "NO ask 0.4000 above radar cheap threshold 0.0200",
                }
            ],
        },
    )
    loop.write_text("", encoding="utf-8")

    payload = build_payload(raw_closeout_json=raw, quote_capture_json=quote, early_watch_json=early, loop_log=loop)

    assert payload["summary"]["by_capture_timing_status"] == {"signal_state_blocked": 1}
    assert payload["summary"]["signal_state_blocked_rows"] == 1
    assert payload["rows"][0]["capture_timing_status"] == "signal_state_blocked"
    assert payload["rows"][0]["recommended_capture_shift"] == "capture_before_signal_cancels"
    assert payload["rows"][0]["next_action"] == "audit why pre-flip signal cancels before paper collection"


def test_capture_timing_board_surfaces_focus_window_coverage(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    radar_jsonl = tmp_path / "radar.jsonl"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(
        early,
        {
            "summary": {
                "active_cheap_quote_focus_window_plan": [
                    {
                        "timezone_group": "ASIAN_MORNING",
                        "recommended_kyiv_watch_window": "02:00-08:00 Kyiv",
                        "recommended_local_watch_window": "08:00-14:00 local",
                        "rows": 2,
                        "top_icaos": ["WSSS"],
                        "min_live_no_price": 0.017,
                    }
                ],
                "pre_cancelled_reprice_focus_window_plan": [
                    {
                        "timezone_group": "EURO_LAG",
                        "recommended_kyiv_watch_window": "10:00-16:00 Kyiv",
                        "recommended_local_watch_window": "08:00-14:00 local",
                        "rows": 1,
                        "top_icaos": ["LEMD"],
                        "min_live_no_price": 0.4,
                    },
                ]
            },
            "rows": [],
        },
    )
    loop.write_text(
        "\n".join(
            [
                "[2026-07-03T23:30:00Z] market_inertia_early_capture_loop start interval=180s max_runs=120 max_load_1m=2.75",
                "[2026-07-03T23:35:00Z] run=1 trigger_done",
                "[2026-07-04T00:00:00Z] run=2 trigger_done",
            ]
        ),
        encoding="utf-8",
    )
    radar_jsonl.write_text(
        json.dumps(
            {
                "icao": "RCSS",
                "snapshot_at_utc": "2026-07-04T00:05:00+00:00",
                "radar_status": "no_not_cheap_now",
                "seed_signal_status": "cancelled",
                "seed_timing_label": "late_hold",
                "entry_no_price": 0.41,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with radar_jsonl.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "icao": "WSSS",
                    "snapshot_at_utc": "2026-07-04T00:04:00+00:00",
                    "radar_status": "cheap_no_visible",
                    "seed_signal_status": "cancelled",
                    "seed_timing_label": "late_hold",
                    "entry_no_price": 0.017,
                }
            )
            + "\n"
        )

    payload = build_payload(
        raw_closeout_json=raw,
        quote_capture_json=quote,
        early_watch_json=early,
        fast_quote_radar_jsonl=radar_jsonl,
        loop_log=loop,
        generated_at_utc="2026-07-04T04:00:00+00:00",
    )

    assert payload["summary"]["focus_window_coverage_rows"] == 2
    assert payload["summary"]["focus_window_coverage_by_status"] == {
        "covered_by_latest_session": 1,
        "upcoming_not_covered": 1,
    }
    by_group = {row["timezone_group"]: row for row in payload["summary"]["focus_window_coverage"]}
    assert by_group["ASIAN_MORNING"]["coverage_status"] == "covered_by_latest_session"
    assert by_group["ASIAN_MORNING"]["focus_plan_source"] == "active_cheap_quote_focus"
    assert by_group["ASIAN_MORNING"]["latest_session_started_at_kyiv"] == "2026-07-04T02:30:00+03:00"
    assert by_group["ASIAN_MORNING"]["first_radar_snapshot_at_kyiv"] == "2026-07-04T03:04:00+03:00"
    assert by_group["ASIAN_MORNING"]["first_radar_snapshot_minutes_after_window_start"] == 64.0
    assert by_group["ASIAN_MORNING"]["first_snapshot_read"] == "first_snapshot_still_cheap"
    assert by_group["ASIAN_MORNING"]["first_live_no_price"] == 0.017
    assert by_group["ASIAN_MORNING"]["preopen_result"] == "preopen_success_cheap_visible"
    assert (
        by_group["ASIAN_MORNING"]["next_action"]
        == "review captured rows from this window before widening anything"
    )
    assert by_group["EURO_LAG"]["coverage_status"] == "upcoming_not_covered"
    assert by_group["EURO_LAG"]["focus_plan_source"] == "pre_cancelled_reprice_focus"
    assert by_group["EURO_LAG"]["next_action"] == "run bounded read-only loop when this window opens"
    assert payload["summary"]["focus_window_first_snapshot_reads"] == {
        "first_snapshot_still_cheap": 1,
        "no_radar_snapshot_inside_window": 1,
    }
    assert payload["summary"]["focus_window_preopen_results"] == {
        "preopen_success_cheap_visible": 1,
        "waiting_for_first_window_snapshot": 1,
    }


def test_capture_timing_board_marks_preopen_success_for_early_cheap_snapshot(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    radar_jsonl = tmp_path / "radar.jsonl"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(
        early,
        {
            "summary": {
                "pre_cancelled_reprice_focus_window_plan": [
                    {
                        "timezone_group": "ASIAN_MORNING",
                        "recommended_kyiv_watch_window": "02:00-08:00 Kyiv",
                        "recommended_local_watch_window": "08:00-14:00 local",
                        "rows": 1,
                        "top_icaos": ["WSSS"],
                        "min_live_no_price": 0.015,
                    }
                ]
            },
            "rows": [],
        },
    )
    loop.write_text(
        "\n".join(
            [
                "[2026-07-03T22:45:00Z] market_inertia_early_capture_loop start profile=asian_preopen interval=180s max_runs=130 max_load_1m=2.75",
                "[2026-07-03T23:03:00Z] run=1 trigger_done",
            ]
        ),
        encoding="utf-8",
    )
    radar_jsonl.write_text(
        json.dumps(
            {
                "icao": "WSSS",
                "snapshot_at_utc": "2026-07-03T23:04:00+00:00",
                "radar_status": "cheap_no_visible",
                "seed_signal_status": "watch",
                "seed_timing_label": "entry_window",
                "entry_no_price": 0.015,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    payload = build_payload(
        raw_closeout_json=raw,
        quote_capture_json=quote,
        early_watch_json=early,
        fast_quote_radar_jsonl=radar_jsonl,
        loop_log=loop,
        generated_at_utc="2026-07-04T01:00:00+00:00",
    )

    row = payload["summary"]["focus_window_coverage"][0]
    assert row["first_radar_snapshot_minutes_after_window_start"] == 4.0
    assert row["first_snapshot_read"] == "first_snapshot_still_cheap"
    assert row["preopen_result"] == "preopen_success_cheap_visible"
    assert payload["summary"]["focus_window_preopen_results"] == {"preopen_success_cheap_visible": 1}


def test_capture_timing_board_infers_latest_session_from_truncated_log(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(early, {"rows": []})
    loop.write_text(
        "\n".join(
            [
                "[2026-07-04T00:03:49Z] run=21 check_load",
                "load_ok load1=2.01 max=2.75",
                "[2026-07-04T00:03:49Z] run=21 trigger_start",
                "[2026-07-04T00:05:01Z] run=21 trigger_done",
                "[2026-07-04T00:08:02Z] run=22 trigger_start",
                "[2026-07-04T00:09:06Z] run=22 trigger_done",
            ]
        ),
        encoding="utf-8",
    )

    payload = build_payload(raw_closeout_json=raw, quote_capture_json=quote, early_watch_json=early, loop_log=loop)

    assert payload["summary"]["latest_session_started_at_utc"] == "2026-07-04T00:05:01+00:00"
    assert payload["summary"]["latest_session_trigger_runs"] == 2
    assert payload["summary"]["latest_session_last_event_at_utc"] == "2026-07-04T00:09:06+00:00"
    assert payload["summary"]["latest_trigger_started_at_utc"] == "2026-07-04T00:08:02+00:00"
    assert payload["summary"]["latest_trigger_done_at_utc"] == "2026-07-04T00:09:06+00:00"
    assert payload["summary"]["latest_trigger_duration_seconds"] == 64.0
    assert payload["summary"]["latest_trigger_in_progress"] is False
    assert payload["summary"]["latest_completed_trigger_started_at_utc"] == "2026-07-04T00:08:02+00:00"
    assert payload["summary"]["latest_completed_trigger_done_at_utc"] == "2026-07-04T00:09:06+00:00"
    assert payload["summary"]["latest_completed_trigger_duration_seconds"] == 64.0


def test_capture_timing_board_marks_latest_trigger_in_progress(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(early, {"rows": []})
    loop.write_text(
        "\n".join(
            [
                "[2026-07-04T00:03:49Z] run=21 trigger_start",
                "[2026-07-04T00:05:01Z] run=21 trigger_done",
                "[2026-07-04T00:08:02Z] run=22 trigger_start",
            ]
        ),
        encoding="utf-8",
    )

    payload = build_payload(raw_closeout_json=raw, quote_capture_json=quote, early_watch_json=early, loop_log=loop)

    assert payload["summary"]["latest_trigger_started_at_utc"] == "2026-07-04T00:08:02+00:00"
    assert payload["summary"]["latest_trigger_done_at_utc"] == "2026-07-04T00:05:01+00:00"
    assert payload["summary"]["latest_trigger_duration_seconds"] is None
    assert payload["summary"]["latest_trigger_in_progress"] is True
    assert payload["summary"]["latest_completed_trigger_started_at_utc"] == "2026-07-04T00:03:49+00:00"
    assert payload["summary"]["latest_completed_trigger_done_at_utc"] == "2026-07-04T00:05:01+00:00"
    assert payload["summary"]["latest_completed_trigger_duration_seconds"] == 72.0


def test_capture_timing_board_summarizes_trigger_lock_busy_status(tmp_path: Path) -> None:
    raw = tmp_path / "raw.json"
    quote = tmp_path / "quote.json"
    early = tmp_path / "early.json"
    loop = tmp_path / "loop.log"
    trigger = tmp_path / "trigger.log"
    write_json(raw, {"rows": []})
    write_json(quote, {"rows": []})
    write_json(early, {"rows": []})
    loop.write_text("", encoding="utf-8")
    trigger.write_text(
        "\n".join(
            [
                "=== 2026-07-04T00:19:19Z weather_market_inertia_daytime_trigger start ===",
                "weather_market_inertia_daytime_trigger status=done mode=fast_quote",
                "=== 2026-07-04T00:19:59Z weather_market_inertia_daytime_trigger done ===",
                "=== 2026-07-04T00:22:06Z weather_market_inertia_daytime_trigger start ===",
                "weather_market_inertia_daytime_trigger status=lock_busy_skip mode=fast_quote",
                "=== 2026-07-04T00:22:06Z weather_market_inertia_daytime_trigger done ===",
                "=== 2026-07-04T00:25:00Z weather_market_inertia_daytime_trigger start ===",
                "weather_market_inertia_daytime_trigger status=failed code=2 mode=fast_quote",
            ]
        ),
        encoding="utf-8",
    )

    payload = build_payload(
        raw_closeout_json=raw,
        quote_capture_json=quote,
        early_watch_json=early,
        loop_log=loop,
        daytime_trigger_log=trigger,
    )

    assert payload["summary"]["trigger_status_done"] == 1
    assert payload["summary"]["trigger_status_lock_busy_skip"] == 1
    assert payload["summary"]["trigger_status_failed"] == 1
    assert payload["summary"]["trigger_status_last_event_at_utc"] == "2026-07-04T00:25:00+00:00"
