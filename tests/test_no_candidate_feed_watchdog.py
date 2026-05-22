from __future__ import annotations

from scripts.no_candidate_feed_watchdog import build_rows, summarize


def test_no_candidate_feed_watchdog_reports_ready_queue() -> None:
    rows = build_rows(
        city_rows=[{"icao": "ZSPD", "city": "Shanghai", "city_status": "search_no"}],
        preview_rows=[
            {
                "icao": "ZSPD",
                "contract_label": "27",
                "edge_pct": "-0.55",
                "preview_verdict": "needs_review",
                "updated_at_utc": "2026-05-20T12:00:00Z",
            }
        ],
        scanner_rows=[],
        desk_rows=[],
        shortlist_rows_source=[],
        queue_rows=[
            {
                "icao": "ZSPD",
                "bucket_c": 27,
                "status": "ready_to_send",
                "primary_reason": "ready",
            }
        ],
        topology="available",
        scanner="has_rows",
    )

    assert rows[0]["status"] == "ready_to_trade"
    assert rows[0]["queue_state"] == "ready_to_send"
    assert rows[0]["has_strong_no_edge"] is True
    assert summarize(rows, topology="available", scanner="has_rows")["ready_to_trade"] == 1


def test_no_candidate_feed_watchdog_reports_scanner_missing_before_guessing() -> None:
    rows = build_rows(
        city_rows=[{"icao": "RKPK", "city": "Busan"}],
        preview_rows=[
            {
                "icao": "RKPK",
                "contract_label": "19",
                "edge_pct": "-0.75",
                "preview_verdict": "needs_review",
                "blocking_gates": "promotion_review_required",
                "updated_at_utc": "2026-05-20T12:00:00Z",
            }
        ],
        scanner_rows=[],
        desk_rows=[],
        shortlist_rows_source=[],
        queue_rows=[],
        topology="available",
        scanner="missing_report",
    )

    assert rows[0]["status"] == "scanner_missing"
    assert "all_city_no_probe_scanner" in rows[0]["reason"]


def test_no_candidate_feed_watchdog_reports_strong_edge_without_quote_candidate() -> None:
    rows = build_rows(
        city_rows=[{"icao": "RKPK", "city": "Busan"}],
        preview_rows=[
            {
                "icao": "RKPK",
                "contract_label": "19",
                "edge_pct": "-0.75",
                "preview_verdict": "needs_review",
                "blocking_gates": "promotion_review_required",
                "updated_at_utc": "2026-05-20T12:00:00Z",
            }
        ],
        scanner_rows=[],
        desk_rows=[],
        shortlist_rows_source=[],
        queue_rows=[],
        topology="available",
        scanner="empty",
    )

    assert rows[0]["status"] == "strong_no_edge_but_no_quote_candidate"
    assert rows[0]["preview_edge_pp"] == -75.0
    assert "promotion_review_required" in rows[0]["next_action"]


def test_no_candidate_feed_watchdog_reports_scanner_live_eligible_not_shortlisted() -> None:
    rows = build_rows(
        city_rows=[{"icao": "ZSPD", "city": "Shanghai"}],
        preview_rows=[
            {
                "icao": "ZSPD",
                "contract_label": "27",
                "edge_pct": "-0.55",
                "updated_at_utc": "2026-05-20T12:00:00Z",
            }
        ],
        scanner_rows=[
            {
                "icao": "ZSPD",
                "bucket_c": 27,
                "scanner_live_eligible": True,
            }
        ],
        desk_rows=[],
        shortlist_rows_source=[],
        queue_rows=[],
        topology="available",
        scanner="has_rows",
    )

    assert rows[0]["status"] == "scanner_live_eligible_not_shortlisted"


def test_no_candidate_feed_watchdog_reports_wait_no_condition() -> None:
    rows = build_rows(
        city_rows=[{"icao": "LFPG", "city": "Paris"}],
        preview_rows=[
            {
                "icao": "LFPG",
                "contract_label": "15",
                "edge_pct": "0.28",
                "preview_verdict": "block_preview",
                "updated_at_utc": "2026-05-20T12:00:00Z",
            }
        ],
        scanner_rows=[],
        desk_rows=[],
        shortlist_rows_source=[{"icao": "LFPG", "side": "WAIT"}],
        queue_rows=[],
        topology="available",
        scanner="empty",
    )

    assert rows[0]["status"] == "wait_no_no_condition"
    assert rows[0]["shortlist_state"] == "shortlist_wait"
