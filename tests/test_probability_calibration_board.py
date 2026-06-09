from __future__ import annotations

import json
from pathlib import Path

from scripts import probability_calibration_board as pcb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def append_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")


def bucket_probability_payload() -> dict:
    return {
        "generated_at_utc": "2026-06-02T12:25:00+00:00",
        "rows": [
            {
                "icao": "EPWA",
                "city": "Warsaw",
                "local_date": "2026-06-02",
                "market_unit": "C",
                "probability_method": "herbie_probability_surface",
                "bucket_posture": "strong_bucket_focus",
                "best_bucket": 21,
                "next_bucket": 22,
                "probabilities": {"20": 0.10, "21": 0.70, "22": 0.20},
                "core_confidence": "core_confidence_high",
                "heating_path": "building",
                "weather_trust_verdict": "supports_early_heating_path",
            }
        ],
    }


def test_probability_calibration_scores_probability_bins(tmp_path: Path) -> None:
    bucket_json = tmp_path / "bucket_probability_core_board.json"
    feature_log = tmp_path / "weather_core_feature_log.jsonl"
    journal = tmp_path / "bucket_probability_core_journal.jsonl"
    write_json(bucket_json, bucket_probability_payload())
    append_jsonl(
        feature_log,
        [
            {
                "icao": "EPWA",
                "local_date": "2026-06-02",
                "truth_bucket": 22,
                "truth_max_c": 22.0,
                "truth_status": "direct_observation",
                "timestamp_utc": "2026-06-02T18:00:00+00:00",
            }
        ],
    )

    payload = pcb.build_payload(
        bucket_probability_json=bucket_json,
        feature_log_jsonl=feature_log,
        closeout_json=tmp_path / "thermal_core_paper_order_closeout.json",
        journal_jsonl=journal,
        generated_at_utc="2026-06-02T19:00:00+00:00",
    )

    assert payload["summary"]["new_snapshots_appended"] == 3
    assert payload["summary"]["scored_observations"] == 3
    assert payload["summary"]["high_probability_misses"] == 1
    high_bin = next(row for row in payload["by_probability_bin"] if row["probability_bin"] == "70-79")
    assert high_bin["observed_hit_rate"] == 0.0
    assert high_bin["quality"] == "too_few_samples"
    assert payload["recent_high_probability_misses"][0]["bucket"] == 21
    assert payload["recent_high_probability_misses"][0]["truth_bucket"] == 22


def test_probability_calibration_dedupes_same_hour_snapshot(tmp_path: Path) -> None:
    bucket_json = tmp_path / "bucket_probability_core_board.json"
    feature_log = tmp_path / "weather_core_feature_log.jsonl"
    closeout = tmp_path / "thermal_core_paper_order_closeout.json"
    journal = tmp_path / "bucket_probability_core_journal.jsonl"
    write_json(bucket_json, bucket_probability_payload())
    append_jsonl(feature_log, [])

    first = pcb.build_payload(
        bucket_probability_json=bucket_json,
        feature_log_jsonl=feature_log,
        closeout_json=closeout,
        journal_jsonl=journal,
    )
    second = pcb.build_payload(
        bucket_probability_json=bucket_json,
        feature_log_jsonl=feature_log,
        closeout_json=closeout,
        journal_jsonl=journal,
    )

    assert first["summary"]["new_snapshots_appended"] == 3
    assert second["summary"]["new_snapshots_appended"] == 0
    assert len(list(pcb.iter_jsonl(journal))) == 3


def test_probability_calibration_scores_from_closeout_truth(tmp_path: Path) -> None:
    bucket_json = tmp_path / "bucket_probability_core_board.json"
    feature_log = tmp_path / "weather_core_feature_log.jsonl"
    closeout = tmp_path / "thermal_core_paper_order_closeout.json"
    journal = tmp_path / "bucket_probability_core_journal.jsonl"
    write_json(bucket_json, bucket_probability_payload())
    append_jsonl(feature_log, [])
    write_json(
        closeout,
        {
            "generated_at_utc": "2026-06-02T21:00:00+00:00",
            "rows": [
                {
                    "status": "win",
                    "icao": "EPWA",
                    "local_date": "2026-06-02",
                    "actual_market_bucket": 21,
                    "actual_max_c": 21.4,
                    "resolution_basis": "official_closeout",
                }
            ],
        },
    )

    payload = pcb.build_payload(
        bucket_probability_json=bucket_json,
        feature_log_jsonl=feature_log,
        closeout_json=closeout,
        journal_jsonl=journal,
        generated_at_utc="2026-06-02T22:00:00+00:00",
    )

    assert payload["summary"]["scored_observations"] == 3
    assert payload["summary"]["high_probability_misses"] == 0
    scored = pcb.scored_rows(journal, feature_log, closeout)
    assert {row["truth_source"] for row in scored} == {"thermal_core_paper_order_closeout"}
    assert next(row for row in scored if row["bucket"] == 21)["hit"] == 1


def test_probability_calibration_does_not_score_closeout_from_other_date(tmp_path: Path) -> None:
    bucket_json = tmp_path / "bucket_probability_core_board.json"
    feature_log = tmp_path / "weather_core_feature_log.jsonl"
    closeout = tmp_path / "thermal_core_paper_order_closeout.json"
    journal = tmp_path / "bucket_probability_core_journal.jsonl"
    write_json(bucket_json, bucket_probability_payload())
    append_jsonl(feature_log, [])
    write_json(
        closeout,
        {
            "generated_at_utc": "2026-06-03T21:00:00+00:00",
            "rows": [
                {
                    "status": "win",
                    "icao": "EPWA",
                    "local_date": "2026-06-03",
                    "actual_market_bucket": 21,
                }
            ],
        },
    )

    payload = pcb.build_payload(
        bucket_probability_json=bucket_json,
        feature_log_jsonl=feature_log,
        closeout_json=closeout,
        journal_jsonl=journal,
        generated_at_utc="2026-06-02T22:00:00+00:00",
    )

    assert payload["summary"]["scored_observations"] == 0
