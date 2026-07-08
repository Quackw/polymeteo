from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_early_watch_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def pending_candidate(**overrides: object) -> dict:
    row = {
        "outcome_class": "pending_truth",
        "lane": "soft_supported",
        "icao": "RJTT",
        "city": "Tokyo",
        "local_date": "2026-06-24",
        "strategy": "pre_peak_stall_upper_NO",
        "strategy_bucket": 27,
        "weather_primary_bucket": 26,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.01,
        "paper_permission": "paper_sim_weather_supported_soft",
        "timing_label": "entry_window",
        "preflip_signal_status": "watch",
        "preflip_bucket_link_status": "candidate_aligned",
        "weather_brain_gate": "runner_visible_but_brain_uncertain",
        "blocker_flags": [],
        "paper_case_history_key": "RJTT|2026-06-24|pre_peak_stall_upper_NO|NO|27",
    }
    row.update(overrides)
    return row


def raw_quote_capture(**overrides: object) -> dict:
    row = {
        "capture_status": "blocked_after_fact",
        "capture_blocker_reason": "after_fact_market_moved",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-06-26",
        "strategy": "pre_peak_stall_upper_NO",
        "side": "NO",
        "strategy_bucket": 32,
        "weather_primary_bucket": 31,
        "bucket_gap_above_primary": 1,
        "entry_no_price": 0.0185,
        "liquidity_snapshot_status": "ok",
        "liquidity_snapshot_at_utc": "2026-06-26T06:50:03+00:00",
        "event_url": "https://polymarket.com/event/test",
        "yes_token_id": "yes-1",
        "no_token_id": "no-1",
        "best_yes_ask": 0.982,
        "best_no_ask": 0.018,
        "yes_pool_size": 10.0,
        "no_pool_size": 2.5,
        "paper_permission": "paper_blocked_after_fact_market_moved",
        "paper_timing_label": "late_hold",
        "preflip_signal_status": "cancelled",
        "preflip_bucket_link_status": "candidate_aligned",
        "weather_brain_gate": "weather_brain_runner_supported",
    }
    row.update(overrides)
    return row


def test_early_watch_keeps_clean_pending_candidate(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate()]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 1
    assert payload["summary"]["total_watch_rows"] == 1
    assert payload["rows"][0]["watch_reason"] == "clean_early_upper_no_watch"


def test_early_watch_filters_late_cancelled_rows(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate(timing_label="late_hold", preflip_signal_status="cancelled")]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["top_non_watch_reasons"]["timing_not_early:late_hold"] == 1


def test_early_watch_filters_after_fact_rows(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate(paper_permission="paper_blocked_after_fact_market_moved")]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-24T00:00:00+00:00")

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["top_non_watch_reasons"]["after_fact_market_moved"] == 1


def test_early_watch_filters_stale_open_rows(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(
        candidate,
        {
            "rows": [
                pending_candidate(
                    outcome_class="open_or_unscored",
                    icao="VILK",
                    local_date="2026-06-08",
                    paper_permission="paper_trial_weather_supported",
                    timing_label="unknown",
                    preflip_signal_status="not_linked",
                    preflip_bucket_link_status="missing_candidate",
                )
            ]
        },
    )

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-25T13:20:04+00:00")

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["top_non_watch_reasons"]["stale_local_date:2026-06-08"] == 1


def test_early_watch_allows_nearby_local_date_for_timezone_edges(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    write_json(candidate, {"rows": [pending_candidate(local_date="2026-06-24")]})

    payload = build_payload(candidate_json=candidate, generated_at_utc="2026-06-25T05:20:03+00:00")

    assert payload["summary"]["watch_rows"] == 1
    assert payload["summary"]["freshness_window_days"] == {"max_stale": 1, "max_future": 1}


def test_early_watch_adds_raw_after_fact_watch_from_quote_capture(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": [raw_quote_capture()]})

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        generated_at_utc="2026-06-26T06:57:54+00:00",
    )

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["raw_after_fact_watch_rows"] == 1
    assert payload["summary"]["total_watch_rows"] == 1
    assert payload["rows"][0]["watch_status"] == "raw_after_fact_watch"
    assert payload["rows"][0]["watch_reason"] == "market_inertia_raw_after_fact_upper_no"
    assert payload["rows"][0]["no_token_id"] == "no-1"
    assert payload["rows"][0]["best_no_ask"] == 0.018
    assert payload["rows"][0]["no_pool_size"] == 2.5


def test_early_watch_filters_stale_raw_after_fact_quote_capture(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": [raw_quote_capture(local_date="2026-06-08")]})

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        generated_at_utc="2026-06-26T06:57:54+00:00",
    )

    assert payload["summary"]["raw_after_fact_watch_rows"] == 0
    assert payload["summary"]["total_watch_rows"] == 0


def test_early_watch_adds_fast_quote_radar_watch(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    radar = tmp_path / "radar.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": []})
    write_json(
        radar,
        {
            "rows": [
                {
                    "radar_status": "cheap_no_visible",
                    "radar_reason": "fresh cheap NO ask visible before closeout scoring",
                    "radar_target_key": "HKO|2026-06-26|pre_peak_stall_upper_NO|NO|32",
                    "snapshot_at_utc": "2026-06-26T06:30:00+00:00",
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "local_date": "2026-06-26",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 32,
                    "weather_primary_bucket": 31,
                    "bucket_gap_above_primary": 1,
                    "entry_no_price": 0.018,
                    "best_no_ask": 0.018,
                    "no_pool_size": 5.0,
                    "no_token_id": "no-1",
                    "quote_status": "ok",
                }
            ]
        },
    )

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        fast_quote_radar_json=radar,
        generated_at_utc="2026-06-26T06:57:54+00:00",
    )

    assert payload["summary"]["fast_quote_radar_watch_rows"] == 1
    assert payload["summary"]["total_watch_rows"] == 1
    assert payload["rows"][0]["watch_status"] == "fast_quote_radar_watch"
    assert payload["rows"][0]["lane"] == "fast_quote_radar"
    assert payload["rows"][0]["no_token_id"] == "no-1"
    assert payload["summary"]["active_cheap_quote_focus_rows"] == 1
    assert payload["summary"]["active_cheap_quote_focus_window_plan"][0]["top_icaos"] == ["HKO"]


def test_early_watch_active_cheap_quote_plan_keeps_current_books_visible(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    radar = tmp_path / "radar.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": []})
    write_json(
        radar,
        {
            "rows": [
                {
                    "radar_status": "cheap_no_visible",
                    "radar_reason": "fresh cheap NO ask visible before closeout scoring",
                    "radar_target_key": "WSSS|2026-07-04|pre_peak_stall_upper_NO|NO|33",
                    "snapshot_at_utc": "2026-07-04T08:30:00+00:00",
                    "icao": "WSSS",
                    "city": "Singapore",
                    "local_date": "2026-07-04",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 33,
                    "weather_primary_bucket": 32,
                    "bucket_gap_above_primary": 1,
                    "entry_no_price": 0.017,
                    "best_no_ask": 0.017,
                    "no_pool_size": 1579.93,
                    "no_token_id": "no-wsss",
                    "seed_signal_status": "cancelled",
                    "seed_timing_label": "late_hold",
                    "quote_status": "ok",
                }
            ]
        },
    )

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        fast_quote_radar_json=radar,
        generated_at_utc="2026-07-04T08:31:00+00:00",
    )

    assert payload["summary"]["fast_quote_radar_watch_rows"] == 1
    assert payload["summary"]["active_cheap_quote_focus_rows"] == 1
    assert payload["summary"]["active_cheap_quote_focus_by_timezone_group"] == {"ASIAN_MORNING": 1}
    assert payload["summary"]["active_cheap_quote_focus_examples"][0]["icao"] == "WSSS"
    assert payload["summary"]["active_cheap_quote_focus_examples"][0]["entry_no_price"] == 0.017
    assert payload["summary"]["active_cheap_quote_focus_window_plan"] == [
        {
            "timezone_group": "ASIAN_MORNING",
            "recommended_kyiv_watch_window": "02:00-08:00 Kyiv",
            "recommended_local_watch_window": "08:00-14:00 local",
            "recommended_kyiv_watch_day_shift": "same_kyiv_day",
            "rows": 1,
            "top_icaos": ["WSSS"],
            "min_live_no_price": 0.017,
            "max_no_pool_size": 1579.93,
            "timing_counts": {"late_hold": 1},
            "entry_window_rows": 0,
            "watch_only_rows": 0,
            "late_hold_rows": 1,
            "next_action": "run bounded read-only capture inside this window before signal cancellation",
        }
    ]


def test_early_watch_surfaces_pre_cancelled_reprice_focus(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    radar = tmp_path / "radar.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": []})
    write_json(
        radar,
        {
            "rows": [
                {
                    "radar_status": "no_not_cheap_now",
                    "radar_reason": "NO ask 0.4000 above radar cheap threshold 0.0200",
                    "radar_target_key": "LEMD|2026-07-04|pre_peak_stall_upper_NO|NO|39",
                    "snapshot_at_utc": "2026-07-04T05:10:00+00:00",
                    "icao": "LEMD",
                    "city": "Madrid",
                    "local_date": "2026-07-04",
                    "strategy": "pre_peak_stall_upper_NO",
                    "strategy_bucket": 39,
                    "weather_primary_bucket": 38,
                    "bucket_gap_above_primary": 1,
                    "entry_no_price": 0.4,
                    "best_no_ask": 0.4,
                    "no_pool_size": 5000.0,
                    "no_token_id": "no-1",
                    "seed_signal_status": "cancelled",
                    "seed_timing_label": "watch_only",
                    "quote_status": "ok",
                }
            ]
        },
    )

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        fast_quote_radar_json=radar,
        generated_at_utc="2026-07-04T05:12:00+00:00",
    )

    assert payload["summary"]["watch_rows"] == 0
    assert payload["summary"]["pre_cancelled_reprice_focus_rows"] == 1
    assert payload["summary"]["pre_cancelled_reprice_focus_by_timing"] == {"watch_only": 1}
    assert payload["summary"]["pre_cancelled_reprice_focus_by_signal_status"] == {"cancelled": 1}
    assert payload["summary"]["pre_cancelled_reprice_focus_by_timezone_group"] == {"EURO_LAG": 1}
    assert payload["summary"]["pre_cancelled_reprice_focus_examples"][0]["icao"] == "LEMD"
    assert payload["summary"]["pre_cancelled_reprice_focus_examples"][0]["entry_no_price"] == 0.4
    assert payload["summary"]["pre_cancelled_reprice_focus_examples"][0]["recommended_kyiv_watch_window"] == "10:00-16:00 Kyiv"
    assert payload["summary"]["pre_cancelled_reprice_focus_window_plan"] == [
        {
            "timezone_group": "EURO_LAG",
            "recommended_kyiv_watch_window": "10:00-16:00 Kyiv",
            "recommended_local_watch_window": "08:00-14:00 local",
            "recommended_kyiv_watch_day_shift": "same_kyiv_day",
            "rows": 1,
            "top_icaos": ["LEMD"],
            "min_live_no_price": 0.4,
            "max_no_pool_size": 5000.0,
            "timing_counts": {"watch_only": 1},
            "entry_window_rows": 0,
            "watch_only_rows": 1,
            "late_hold_rows": 0,
            "next_action": "run bounded read-only capture inside this window before signal cancellation",
        }
    ]
    assert payload["summary"]["total_watch_rows"] == 0
    assert payload["summary"]["total_output_rows"] == 1
    assert payload["rows"][0]["watch_status"] == "pre_cancelled_reprice_focus"
    assert payload["rows"][0]["lane"] == "fast_quote_pre_cancelled_reprice_focus"
    assert payload["rows"][0]["preflip_signal_status"] == "cancelled"


def test_early_watch_surfaces_pre_signal_radar_watch(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    quote_capture = tmp_path / "quote_capture.json"
    radar = tmp_path / "radar.json"
    pre_signal = tmp_path / "pre_signal.json"
    write_json(candidate, {"rows": []})
    write_json(quote_capture, {"rows": []})
    write_json(radar, {"rows": []})
    write_json(
        pre_signal,
        {
            "rows": [
                {
                    "pre_signal_status": "cheap_no_before_signal",
                    "radar_status": "cheap_no_visible",
                    "radar_reason": "fresh cheap NO ask visible before closeout scoring",
                    "radar_target_key": "HKO|2026-07-08|pre_signal_upper_NO|NO|31",
                    "snapshot_at_utc": "2026-07-08T13:45:00+00:00",
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "local_date": "2026-07-08",
                    "strategy": "pre_signal_upper_NO",
                    "strategy_bucket": 31,
                    "weather_primary_bucket": 30,
                    "bucket_gap_above_primary": 1,
                    "entry_no_price": 0.002,
                    "best_no_ask": 0.002,
                    "no_pool_size": 6260.17,
                    "no_token_id": "no-hko",
                    "seed_signal_status": "candidate_forming",
                    "seed_timing_label": "pre_signal_candidate_forming",
                    "seed_paper_permission": "not_requested_pre_signal",
                    "quote_status": "ok",
                }
            ]
        },
    )

    payload = build_payload(
        candidate_json=candidate,
        quote_capture_json=quote_capture,
        fast_quote_radar_json=radar,
        pre_signal_radar_json=pre_signal,
        generated_at_utc="2026-07-08T13:46:00+00:00",
    )

    assert payload["summary"]["watch_rows"] == 1
    assert payload["summary"]["clean_candidate_watch_rows"] == 0
    assert payload["summary"]["pre_signal_radar_watch_rows"] == 1
    assert payload["summary"]["pre_signal_active_cheap_quote_rows"] == 1
    assert payload["summary"]["pre_signal_active_cheap_quote_examples"][0]["icao"] == "HKO"
    assert payload["summary"]["by_output_watch_status"] == {"pre_signal_radar_watch": 1}
    assert payload["summary"]["total_watch_rows"] == 1
    assert payload["rows"][0]["watch_status"] == "pre_signal_radar_watch"
    assert payload["rows"][0]["lane"] == "pre_signal_radar"
    assert payload["rows"][0]["preflip_signal_status"] == "candidate_forming"
    assert payload["rows"][0]["paper_permission"] == "not_requested_pre_signal"
