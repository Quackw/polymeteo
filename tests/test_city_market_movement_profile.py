from scripts.city_market_movement_profile import build_profile, movement_class


def row(generation: str, bucket: str, mark: float) -> dict:
    return {
        "side": "YES", "local_date": "2026-08-03", "capture_generation_id": generation,
        "icao": "TEST", "city": "Test", "bucket_label": bucket,
        "best_bid": mark - 0.01, "best_ask": mark + 0.01,
    }


def test_classification_thresholds_are_observational() -> None:
    assert movement_class(snapshots=23, leader_switches=20, max_bucket_move=0.9) == "insufficient_intraday_coverage"
    assert movement_class(snapshots=30, leader_switches=8, max_bucket_move=0.8) == "high_reversal_day"
    assert movement_class(snapshots=30, leader_switches=0, max_bucket_move=0.1) == "quiet_day"


def test_profile_counts_leader_changes_and_bucket_move() -> None:
    rows = []
    for index in range(30):
        first = 0.8 if index % 2 == 0 else 0.2
        rows.extend([row(str(index), "28", first), row(str(index), "29", 1.0 - first)])
    payload = build_profile(rows, local_date="2026-08-03")
    result = payload["rows"][0]
    assert result["snapshot_count"] == 30
    assert result["leader_bucket_switches"] == 29
    assert result["max_single_bucket_mark_move"] == 0.6
    assert result["movement_class"] == "high_reversal_day"
    assert result["decision_influence"] is False
