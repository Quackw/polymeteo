from datetime import datetime, timezone

from scripts.edge_radar_watchlist_candidates import build_candidates


def test_edge_radar_watchlist_candidates_emit_wait_only_bucket_rows() -> None:
    rows = build_candidates(
        feature_rows=[
            {
                "boundary_bucket": "near_boundary",
                "boundary_margin_c": 0.2,
                "city": "Paris",
                "confidence": 62,
                "edge_pct": -0.61,
                "icao": "LFPG",
                "market_prob": 0.96,
                "strike_c": 20,
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T08:00:00Z",
            }
        ],
        regime_payload={
            "regime_rows": [
                {
                    "recommendation": "shadow_watchlist",
                    "strategy": "cheap_tail_NO",
                    "scope": "city_edge_market",
                    "icao": "LFPG",
                    "edge_band": "edge_-80_to_-60pp",
                    "market_prob_band": "market_95_100",
                    "boundary_band": "all_boundaries",
                    "confidence_band": "all_confidence",
                    "closed": 5,
                    "win_rate": 0.8,
                }
            ]
        },
        current=datetime(2026, 5, 20, 9, 0, tzinfo=timezone.utc),
    )

    assert len(rows) == 1
    assert rows[0]["side"] == "WAIT"
    assert rows[0]["shadow_closeout_side"] == "NO"
    assert rows[0]["entry_command"] is None
    assert rows[0]["edge_radar_watchlist"] is True
    assert rows[0]["edge_radar_labels"] == [
        "cheap_tail_NO|city_edge_market|edge_-80_to_-60pp|market_95_100|all_boundaries|all_confidence"
    ]


def test_edge_radar_watchlist_candidates_deduplicate_latest_contract() -> None:
    rows = build_candidates(
        feature_rows=[
            {
                "city": "Paris",
                "confidence": 62,
                "edge_pct": -0.61,
                "icao": "LFPG",
                "market_prob": 0.96,
                "strike_c": 20,
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T08:00:00Z",
            },
            {
                "city": "Paris",
                "confidence": 62,
                "edge_pct": -0.62,
                "icao": "LFPG",
                "market_prob": 0.97,
                "strike_c": 20,
                "target_local_date": "2026-05-20",
                "timestamp_utc": "2026-05-20T08:10:00Z",
            },
        ],
        regime_payload={
            "regime_rows": [
                {
                    "recommendation": "shadow_watchlist",
                    "strategy": "cheap_tail_NO",
                    "scope": "city",
                    "icao": "LFPG",
                    "edge_band": "all_edges",
                    "market_prob_band": "all_markets",
                    "boundary_band": "all_boundaries",
                    "confidence_band": "all_confidence",
                }
            ]
        },
        current=datetime(2026, 5, 20, 9, 0, tzinfo=timezone.utc),
    )

    assert len(rows) == 1
    assert rows[0]["source_timestamp_utc"] == "2026-05-20T08:10:00Z"
    assert rows[0]["yes_probability"] == 0.97
