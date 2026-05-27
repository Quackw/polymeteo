from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_2_0_bma_lite_weights import run_bma_lite_weights


def test_bma_lite_weights_exports_shadow_offsets(tmp_path: Path):
    trust_json = tmp_path / "trust.json"
    trust_json.write_text(
        json.dumps(
            {
                "summary": {"trust_rows": 1, "replay_confirmed_scored": 10},
                "trust_table": [
                    {
                        "city_id": "LTFM",
                        "city": "Istanbul",
                        "window_type": "T_minus_30h",
                        "regime": "boundary_or_source_trap",
                        "sample_size": 10,
                        "herbie_reliability_score": 0.62,
                        "recommended_weight": 0.35,
                        "herbie_bias_direction": "under",
                        "constant_correction_c": 1.4,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = run_bma_lite_weights(
        trust_json=trust_json,
        bias_json=None,
        json_path=tmp_path / "weights.json",
        csv_path=tmp_path / "weights.csv",
        md_path=tmp_path / "weights.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    assert result["status"] == "ok"
    payload = json.loads((tmp_path / "weights.json").read_text(encoding="utf-8"))
    row = payload["weights"][0]
    assert row["source"] == "herbie_gefs_gfs"
    assert row["city_id"] == "LTFM"
    assert row["recommended_weight"] == 0.2
    assert row["raw_recommended_weight"] == 0.35
    assert row["bias_correction_offset_c"] == 1.4
    assert row["bma_status"] == "low_weight_voice"
    assert row["bias_gate_status"] == "no_bias_gate_yet"
    assert row["shadow_only"] is True
    assert "Bias-gate" in row["comments"]


def test_bma_lite_weights_caps_weight_when_bias_gate_fails(tmp_path: Path):
    trust_json = tmp_path / "trust.json"
    trust_json.write_text(
        json.dumps(
            {
                "summary": {"trust_rows": 1, "replay_confirmed_scored": 18},
                "trust_table": [
                    {
                        "city_id": "LTFM",
                        "city": "Istanbul",
                        "window_type": "all_cycles",
                        "regime": "all_regimes",
                        "sample_size": 18,
                        "herbie_reliability_score": 0.7,
                        "recommended_weight": 0.5,
                        "herbie_bias_direction": "under",
                        "constant_correction_c": 1.7,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bias_json = tmp_path / "bias.json"
    bias_json.write_text(
        json.dumps(
            {
                "summary": {
                    "by_city": [
                        {
                            "icao": "LTFM",
                            "use_correction_candidate": False,
                            "recommendation": "observe_only",
                            "raw_exact_rate": 0.22,
                            "corrected_exact_rate": 0.11,
                            "raw_within_one_rate": 0.67,
                            "corrected_within_one_rate": 0.56,
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    run_bma_lite_weights(
        trust_json=trust_json,
        bias_json=bias_json,
        json_path=tmp_path / "weights.json",
        csv_path=tmp_path / "weights.csv",
        md_path=tmp_path / "weights.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "weights.json").read_text(encoding="utf-8"))
    row = payload["weights"][0]
    assert row["raw_recommended_weight"] == 0.5
    assert row["recommended_weight"] == 0.1
    assert row["bias_gate_status"] == "observe_only"
    assert row["bma_status"] == "observe_only_bias_gate"
    assert payload["summary"]["bias_gated_rows"] == 1
    assert "не усиливаем" in row["comments"]


def test_bma_lite_weights_uses_window_regime_bias_gate(tmp_path: Path):
    trust_json = tmp_path / "trust.json"
    trust_json.write_text(
        json.dumps(
            {
                "summary": {"trust_rows": 1, "replay_confirmed_scored": 20},
                "trust_table": [
                    {
                        "city_id": "EHAM",
                        "city": "Amsterdam",
                        "window_type": "T_minus_12h",
                        "regime": "capped_or_stalling",
                        "sample_size": 13,
                        "herbie_reliability_score": 0.72,
                        "recommended_weight": 0.5,
                        "herbie_bias_direction": "under",
                        "constant_correction_c": 0.8,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    bias_json = tmp_path / "bias.json"
    bias_json.write_text(
        json.dumps(
            {
                "summary": {
                    "by_city": [
                        {
                            "icao": "EHAM",
                            "window_type": "all_cycles",
                            "regime": "all_regimes",
                            "use_correction_candidate": False,
                            "recommendation": "observe_only",
                        }
                    ],
                    "by_detail": [
                        {
                            "icao": "EHAM",
                            "window_type": "T_minus_12h",
                            "regime": "capped_or_stalling",
                            "use_correction_candidate": True,
                            "recommendation": "candidate_for_bma_weight",
                        }
                    ],
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    run_bma_lite_weights(
        trust_json=trust_json,
        bias_json=bias_json,
        json_path=tmp_path / "weights.json",
        csv_path=tmp_path / "weights.csv",
        md_path=tmp_path / "weights.md",
        runs_jsonl=tmp_path / "runs.jsonl",
    )

    payload = json.loads((tmp_path / "weights.json").read_text(encoding="utf-8"))
    row = payload["weights"][0]
    assert row["bias_gate_status"] == "candidate_for_bma_weight"
    assert row["recommended_weight"] == 0.5
    assert row["bma_status"] == "weighted_voice"
