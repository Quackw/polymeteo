from scripts.build_polymarket_day_ladder_replay import (
    build,
    classify,
    classify_summaries,
    outcome_index,
    update_summary,
)


def outcome(*, status, bucket="35", settlement_source=""):
    return {
        "station": "ZGSZ",
        "date": "2026-07-24",
        "latest_bucket": bucket,
        "latest_observed_max_c": bucket,
        "outcome_status": status,
        "settlement_source": settlement_source,
    }


def execution():
    return {
        "token_id": "yes35",
        "generated_at_utc": "2026-07-24T05:00:00Z",
        "best_ask": "0.20",
        "station": "ZGSZ",
        "city": "Shenzhen",
        "date": "2026-07-24",
        "side": "BUY YES",
        "bucket": "35",
        "can_fill_1usd": "yes",
        "book_depth_usd": "10",
    }


def test_provisional_weather_bucket_is_not_an_official_final():
    indexed = outcome_index([outcome(status="provisional_win", bucket="33")])
    row = indexed[("ZGSZ", "2026-07-24")]
    assert row["latest_observed_bucket"] == "33"
    assert row["official_final_bucket"] == ""
    assert row["truth_status"] == "open_or_provisional"

    rows, _ = build(
        "2026-07-24",
        [execution()],
        [],
        [outcome(status="provisional_win", bucket="33")],
    )
    assert rows[0]["final_bucket"] == ""
    assert rows[0]["latest_observed_bucket"] == "33"
    assert rows[0]["outcome_truth_status"] == "open_or_provisional"
    assert rows[0]["pattern"] != "FALSE_MIDDLE"


def test_official_settlement_can_label_the_winning_bucket():
    rows, _ = build(
        "2026-07-24",
        [execution()],
        [],
        [outcome(status="official_settled", bucket="35")],
    )
    assert rows[0]["final_bucket"] == "35"
    assert rows[0]["outcome_truth_status"] == "official"


def test_online_summary_matches_point_classification():
    points = [
        {
            "timestamp": "2026-07-24T05:00:00Z",
            "station": "ZGSZ", "city": "Shenzhen", "date": "2026-07-24",
            "side": "BUY YES", "bucket": "35", "token_id": "yes35",
            "ask": 0.20, "can_fill_1usd": True, "event_url": "example",
        },
        {
            "timestamp": "2026-07-24T06:00:00Z",
            "station": "ZGSZ", "city": "Shenzhen", "date": "2026-07-24",
            "side": "BUY YES", "bucket": "35", "token_id": "yes35",
            "ask": 0.75, "can_fill_1usd": True, "event_url": "example",
        },
    ]
    summaries = {"all": None, "executable": None}
    for point in points:
        summaries["all"] = update_summary(summaries["all"], point)
        summaries["executable"] = update_summary(
            summaries["executable"], point
        )
    expected = classify(points, "35", truth_status="official")
    actual = classify_summaries(summaries, "35", truth_status="official")
    assert actual == expected
