from __future__ import annotations

import json
from pathlib import Path

from scripts.ensemble_operator_audit import build_payload


def test_ensemble_operator_audit_reports_runtime_weight_coverage(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime.json"
    weights = tmp_path / "weights.json"
    thermal = tmp_path / "thermal.json"
    runtime.write_text(
        json.dumps(
            {
                "overall_status": "healthy",
                "cities": {
                    "LLBG": {"name": "Tel Aviv", "status": "fresh", "age_seconds": 20, "model_available": True},
                    "ZSPD": {"name": "Shanghai", "status": "fresh", "age_seconds": 30, "model_available": True},
                },
            }
        ),
        encoding="utf-8",
    )
    weights.write_text(
        json.dumps(
            {
                "stations": {
                    "LLBG": {
                        "weights": {"ecmwf_ifs025": 0.7, "gfs_seamless": 0.3},
                        "fallback_required": False,
                        "quality_flag": "weighted_consensus_candidate",
                    },
                    "ZSPD": {
                        "weights": {},
                        "fallback_required": True,
                        "quality_flag": "fallback_primary_backup",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    thermal.write_text(json.dumps({"summary": {"pass_live_corridor": 1, "pass_shadow_corridor": 2}}), encoding="utf-8")

    payload = build_payload(runtime_json=runtime, weights_json=weights, thermal_corridor_json=thermal)

    assert payload["summary"]["runtime_city_count"] == 2
    assert payload["summary"]["dynamic_weighted_cities"] == 1
    assert payload["summary"]["dynamic_fallback_cities"] == 1
    assert payload["summary"]["dynamic_missing_cities"] == 0
    assert payload["five_step_status"]["dynamic_weights_all_runtime_cities"] is True
