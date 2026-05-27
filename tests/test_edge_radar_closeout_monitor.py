import json

from scripts.edge_radar_closeout_monitor import build_monitor


def test_edge_radar_closeout_monitor_resolves_win_loss_and_pending() -> None:
    firehose_rows = [
        {
            "bucket_c": 24,
            "edge_radar_labels": ["cheap_tail_NO|city"],
            "edge_radar_watchlist": True,
            "icao": "LFPG",
            "local_date": "2026-05-20",
            "side": "NO",
        },
        {
            "bucket_c": 25,
            "edge_radar_labels": ["cheap_tail_NO|city"],
            "edge_radar_watchlist": True,
            "icao": "LFPG",
            "local_date": "2026-05-21",
            "side": "NO",
        },
        {
            "bucket_c": 26,
            "edge_radar_labels": ["cheap_tail_NO|city"],
            "edge_radar_watchlist": True,
            "icao": "LFPG",
            "local_date": "2026-05-22",
            "side": "NO",
        },
    ]
    closeout_payload = {
        "rows": [
            {"bucket_c": 24, "icao": "LFPG", "local_date": "2026-05-20", "settlement_yes": False},
            {"bucket_c": 25, "icao": "LFPG", "local_date": "2026-05-21", "settlement_yes": True},
        ]
    }

    payload = build_monitor(firehose_rows, closeout_payload)
    group = payload["groups"][0]

    assert payload["by_status"] == {"win": 1, "loss": 1, "pending_closeout": 1}
    assert group["closed"] == 2
    assert group["wins"] == 1
    assert group["losses"] == 1
    assert group["pending"] == 1
    assert group["win_rate"] == 0.5


def test_edge_radar_closeout_monitor_prefers_pending_when_bucket_context_exists() -> None:
    payload = build_monitor(
        [
            {
                "bucket_c": 24,
                "edge_radar_labels": ["boundary_rounding_trap|city"],
                "edge_radar_watchlist": True,
                "icao": "LFPG",
                "local_date": "2026-05-20",
                "shadow_closeout_side": "NO",
                "side": "WAIT",
                "strategy": "boundary_rounding_trap",
                "strategy_code": "EDGE_RADAR_WATCHLIST",
            },
            {
                "edge_radar_labels": ["boundary_rounding_trap|city"],
                "edge_radar_watchlist": True,
                "icao": "LFPG",
                "side": "WAIT",
            },
        ],
        {"rows": []},
    )

    group = payload["groups"][0]
    assert payload["by_status"] == {"pending_closeout": 1, "missing_contract_context": 1}
    assert group["recommendation"] == "pending_closeout"
    assert payload["rows"][0]["closeout_side"] == "NO"
    assert payload["rows"][0]["strategy_code"] == "EDGE_RADAR_WATCHLIST"


def test_edge_radar_closeout_monitor_keeps_missing_contract_context_visible() -> None:
    payload = build_monitor(
        [
            {
                "edge_radar_labels": ["boundary_rounding_trap|city"],
                "edge_radar_watchlist": True,
                "icao": "LFPG",
                "side": "WAIT",
            }
        ],
        {"rows": []},
    )

    assert payload["by_status"] == {"missing_contract_context": 1}
    assert payload["groups"][0]["recommendation"] == "needs_contract_context"
