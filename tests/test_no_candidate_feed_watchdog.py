from __future__ import annotations

from scripts.no_candidate_feed_watchdog import build_rows, city_rows_with_source_scan, summarize, topology_status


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


def test_topology_degrades_instead_of_global_fetch_failed_when_quote_scan_exists() -> None:
    status = topology_status(
        {
            "summary": {
                "visible_slugs": 0,
                "hidden_api_slugs": 0,
                "open_child_markets": 0,
                "visible_page_status": "fetch_failed",
                "generated_station_slugs": 24,
            }
        },
        source_thermal_rows=[
            {
                "icao": "LFPB",
                "scanned_strikes": "19|20|21",
                "actual_bucket_scanned": "true",
            }
        ],
    )

    assert status == "quote_rows_present_topology_degraded"


def test_generated_probe_failed_is_not_reported_as_topology_available() -> None:
    status = topology_status(
        {
            "summary": {
                "visible_slugs": 0,
                "hidden_api_slugs": 0,
                "open_child_markets": 0,
                "visible_page_status": "fetch_failed",
                "generated_station_slugs": 24,
                "generated_validated": 0,
            }
        },
        source_thermal_rows=[],
    )

    assert status == "generated_probe_failed"


def test_city_rows_add_source_scan_only_city() -> None:
    rows = city_rows_with_source_scan(
        [{"icao": "LFPG", "city": "Paris"}],
        [
            {"icao": "LFPB", "city": "Paris / Le Bourget", "source_grade": "A"},
            {"icao": "ZGSZ", "city": "Shenzhen", "source_grade": "B"},
        ],
    )

    by_icao = {row["icao"]: row for row in rows}
    assert sorted(by_icao) == ["LFPG", "ZGSZ"]
    assert by_icao["ZGSZ"]["city_status"] == "source_scan_only"
