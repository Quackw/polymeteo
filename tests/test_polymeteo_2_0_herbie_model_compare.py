from scripts.polymeteo_2_0_herbie_model_compare import (
    build_rows,
    classify_disagreement,
    summarize,
)


def test_classify_disagreement_splits_soft_and_hard():
    assert classify_disagreement(0, 0.2) == "agree"
    assert classify_disagreement(1, 1.0) == "soft_disagreement"
    assert classify_disagreement(2, 2.4) == "hard_disagreement"
    assert classify_disagreement(3, 3.0) == "major_disagreement"


def test_build_rows_compares_two_model_voices_with_truth():
    rows = build_rows(
        left_label="GFS",
        right_label="GEFS",
        left_rows=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-09",
                "best_bucket_c": 22,
                "best_probability": 0.3,
                "mean_true_tmax_c": 21.7,
                "probabilities": {"22": 0.3, "24": 0.05},
            }
        ],
        right_rows=[
            {
                "icao": "LTFM",
                "city": "Istanbul",
                "local_date": "2026-05-09",
                "best_bucket_c": 24,
                "best_probability": 0.4,
                "mean_true_tmax_c": 23.8,
                "probabilities": {"22": 0.1, "24": 0.4},
            }
        ],
        snapshots_by_key={
            ("LTFM", "2026-05-09"): {
                "icao": "LTFM",
                "local_date": "2026-05-09",
                "observed": {
                    "temperature_truth_max": 24.0,
                    "temperature_truth_contract_status": "market_confirmed",
                },
                "timestamp_utc": "2026-05-09T18:00:00+00:00",
            }
        },
    )

    assert len(rows) == 1
    assert rows[0]["disagreement_status"] == "hard_disagreement"
    assert rows[0]["right_probability_for_truth"] == 0.4
    assert rows[0]["caution"] == "model_conflict_shadow_only"


def test_summarize_counts_disagreements_and_confirmed_hits():
    summary = summarize(
        [
            {
                "truth_finality": "confirmed",
                "truth_bucket_c": 24,
                "left_best_bucket_c": 22,
                "right_best_bucket_c": 24,
                "disagreement_status": "hard_disagreement",
            },
            {
                "truth_finality": "pending",
                "truth_bucket_c": None,
                "left_best_bucket_c": 18,
                "right_best_bucket_c": 18,
                "disagreement_status": "agree",
            },
        ]
    )

    assert summary["rows"] == 2
    assert summary["confirmed"] == 1
    assert summary["hard_or_major_disagreements"] == 1
    assert summary["left_confirmed_exact_rate"] == 0.0
    assert summary["right_confirmed_exact_rate"] == 1.0
