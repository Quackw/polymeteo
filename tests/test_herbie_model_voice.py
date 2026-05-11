from __future__ import annotations

import json
from pathlib import Path

from forecast.herbie_model_voice import model_voice_context_for


def test_model_voice_context_marks_hard_conflict(tmp_path: Path) -> None:
    compare_json = tmp_path / "compare.json"
    compare_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "generated_at_utc": "2026-05-09T12:00:00+00:00",
                        "icao": "LTFM",
                        "local_date": "2026-05-09",
                        "left_label": "GFS",
                        "right_label": "GEFS6",
                        "left_best_bucket_c": 24,
                        "right_best_bucket_c": 20,
                        "left_mean_true_tmax_c": 23.8,
                        "right_mean_true_tmax_c": 20.1,
                        "bucket_delta_left_minus_right": 4,
                        "mean_delta_left_minus_right_c": 3.7,
                        "disagreement_status": "major_disagreement",
                        "caution": "model_conflict_shadow_only",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    voice = model_voice_context_for("LTFM", "2026-05-09", compare_json=compare_json)

    assert voice is not None
    assert voice["status"] == "conflict"
    assert voice["recommendation"] == "confidence_down"
    assert voice["left_bucket_c"] == 24
    assert voice["right_bucket_c"] == 20
    assert "конфликт" in voice["short_reason"]


def test_model_voice_context_marks_agreement(tmp_path: Path) -> None:
    compare_json = tmp_path / "compare.json"
    compare_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LLBG",
                        "local_date": "2026-05-09",
                        "left_label": "GFS",
                        "right_label": "GEFS6",
                        "left_best_bucket_c": 27,
                        "right_best_bucket_c": 27,
                        "bucket_delta_left_minus_right": 0,
                        "mean_delta_left_minus_right_c": 0.1,
                        "disagreement_status": "agree",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    voice = model_voice_context_for("llbg", "2026-05-09", compare_json=compare_json)

    assert voice is not None
    assert voice["status"] == "ok"
    assert voice["recommendation"] == "confidence_flat"
