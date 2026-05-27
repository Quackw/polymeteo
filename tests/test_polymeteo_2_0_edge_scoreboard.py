from scripts.polymeteo_2_0_edge_scoreboard import (
    contract_yes_resolved,
    round_half_up,
    score_edge_rows,
    summarize,
    truth_for_snapshot,
)


def test_round_half_up_matches_temperature_bucket_policy():
    assert round_half_up(18.4) == 18
    assert round_half_up(18.5) == 19
    assert round_half_up(18.6) == 19


def test_contract_yes_resolved_for_exact_and_tail_contracts():
    assert contract_yes_resolved(19.4, "exact", 19)
    assert not contract_yes_resolved(19.5, "exact", 19)
    assert contract_yes_resolved(20.0, "gte", 20)
    assert not contract_yes_resolved(19.9, "gte", 20)
    assert contract_yes_resolved(17.0, "lte", 18)
    assert not contract_yes_resolved(18.1, "lte", 18)


def test_truth_for_snapshot_marks_confirmed_and_provisional():
    confirmed = truth_for_snapshot(
        {
            "observed": {
                "temperature_truth_max": 25.0,
                "temperature_truth_status": "direct_observation",
                "temperature_truth_contract_status": "market_confirmed",
            }
        }
    )
    assert confirmed["truth_finality"] == "confirmed"
    assert confirmed["truth_bucket_c"] == 25

    provisional = truth_for_snapshot(
        {
            "observed": {
                "temperature_truth_max": 19.0,
                "temperature_truth_status": "proxy_only_open_day",
                "temperature_truth_contract_status": "display_only",
            }
        }
    )
    assert provisional["truth_finality"] == "provisional"


def test_score_edge_rows_and_summary():
    edge_rows = [
        {"icao": "ZSPD", "city": "Shanghai", "market_label": "19", "edge": 0.2, "edge_pct": 20.0},
        {"icao": "ZSPD", "city": "Shanghai", "market_label": "20", "edge": 0.1, "edge_pct": 10.0},
        {"icao": "ZSPD", "city": "Shanghai", "market_label": "21", "edge": -0.3, "edge_pct": -30.0},
    ]
    snapshots = {
        "ZSPD": {
            "observed": {
                "temperature_truth_max": 19.0,
                "temperature_truth_status": "direct_observation",
                "temperature_truth_contract_status": "market_confirmed",
            }
        }
    }

    rows = score_edge_rows(edge_rows, snapshots)
    by_label = {row["market_label"]: row for row in rows}
    assert by_label["19"]["score_bucket"] == "positive_hit"
    assert by_label["20"]["score_bucket"] == "positive_miss"
    assert by_label["21"]["score_bucket"] == "negative_correct_avoid"

    summary = summarize(rows)
    assert summary["positive_edges"] == 2
    assert summary["positive_hit_rate_confirmed"] == 0.5
