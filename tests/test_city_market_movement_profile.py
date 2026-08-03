from scripts.city_market_movement_profile import (
    build_historical_profile,
    build_profile,
    historical_character,
    movement_class,
)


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


def test_historical_profile_requires_repeated_days() -> None:
    rows = []
    for day in ("2026-08-01", "2026-08-02", "2026-08-03"):
        for index in range(30):
            first = 0.8 if index % 2 == 0 else 0.2
            first_row = row(f"{day}-{index}", "28", first)
            second_row = row(f"{day}-{index}", "29", 1.0 - first)
            first_row["local_date"] = day
            second_row["local_date"] = day
            rows.extend([first_row, second_row])
    payload = build_historical_profile(rows)
    result = payload["rows"][0]
    assert result["days_with_sufficient_intraday_coverage"] == 3
    assert result["historical_character"] == "repeated_reversal_prone"
    assert result["decision_influence"] is False


def test_historical_character_does_not_generalize_one_day() -> None:
    assert historical_character(1, 1, 0, 0) == "insufficient_multiday_coverage"


def test_one_sided_quotes_are_retained_but_do_not_create_reversal() -> None:
    rows = []
    for index in range(30):
        item = row(str(index), "28", 0.5)
        if index % 2:
            item["best_bid"] = None
        rows.append(item)
    payload = build_profile(rows, local_date="2026-08-03")
    result = payload["rows"][0]
    assert result["one_sided_quote_point_count"] == 15
    assert result["snapshot_count"] == 15
    assert result["leader_bucket_switches"] == 0
    assert result["movement_class"] == "insufficient_intraday_coverage"
