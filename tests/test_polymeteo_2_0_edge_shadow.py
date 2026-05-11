from scripts.polymeteo_2_0_edge_shadow import (
    build_edge_rows,
    classify_edge_row,
    parse_market_label,
    probability_for_contract,
)


def test_parse_market_label_variants():
    assert parse_market_label("19") == ("exact", 19.0)
    assert parse_market_label("19°C") == ("exact", 19.0)
    assert parse_market_label("≥27") == ("gte", 27.0)
    assert parse_market_label("29 or higher") == ("gte", 29.0)
    assert parse_market_label("≤17") == ("lte", 17.0)


def test_probability_for_contract_exact_and_tail():
    probabilities = {"18": 0.2, "19": 0.5, "20": 0.3}

    assert probability_for_contract(probabilities, "exact", 19.0) == 0.5
    assert probability_for_contract(probabilities, "gte", 19.0) == 0.8
    assert probability_for_contract(probabilities, "lte", 19.0) == 0.7


def test_build_edge_rows_compares_weather_to_market():
    surfaces = {
        "ZSPD": {
            "icao": "ZSPD",
            "city": "Shanghai",
            "forecast_tmax_c": 19.7,
            "best_bucket_c": 19,
            "best_probability": 0.6,
            "probabilities": {"18": 0.1, "19": 0.6, "20": 0.3},
        }
    }
    snapshots = {
        "ZSPD": {
            "icao": "ZSPD",
            "city": "Shanghai",
            "timestamp_utc": "2026-05-08T10:00:00+00:00",
            "local_date": "2026-05-08",
            "local_time": "18:00",
            "market": {
                "odds": {"19": 0.4, "≥20": 0.2},
                "polymarket_url": "https://polymarket.com/event/example",
            },
        }
    }

    rows = build_edge_rows(surfaces, snapshots)
    by_label = {row["market_label"]: row for row in rows}

    assert by_label["19"]["edge"] == 0.2
    assert by_label["≥20"]["weather_probability"] == 0.3
    assert by_label["≥20"]["edge"] == 0.1


def test_classify_edge_row_blocks_dead_exact_contract_below_observed_max():
    status, flags = classify_edge_row(
        {
            "edge": 0.18,
            "operator": "exact",
            "bucket_c": 24,
            "observed_max_c": 25.0,
            "market_probability": 0.02,
            "weather_probability": 0.2,
            "calibration_sample_size": 64,
            "calibration_method": "month",
            "market_leader_probability": 0.5,
            "market_leader_label": "26",
            "market_label": "24",
            "day_state": "NEUTRAL",
            "source_divergence_status": "aligned",
        }
    )

    assert status == "study_only"
    assert "contract_below_observed_max" in flags


def test_classify_edge_row_blocks_far_upper_tail_against_leader():
    status, flags = classify_edge_row(
        {
            "edge": 0.16,
            "operator": "exact",
            "bucket_c": 18,
            "observed_max_c": 14.0,
            "market_probability": 0.008,
            "weather_probability": 0.17,
            "calibration_sample_size": 64,
            "calibration_method": "month",
            "market_leader_probability": 0.48,
            "market_leader_label": "15",
            "market_label": "18",
            "day_state": "ACCELERATING",
            "source_divergence_status": "aligned",
        }
    )

    assert status == "study_only"
    assert "far_above_market_leader" in flags
    assert "far_above_observed_max" in flags
