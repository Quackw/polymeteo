from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_control_case_manifest_resolves_without_rewriting_evidence():
    manifest = json.loads((ROOT / "config/transition_calibration_edge_control_cases_manifest_v1.json").read_text())
    assert manifest["schema_version"] == "transition_calibration_edge_control_cases_manifest_v1"
    assert len(manifest["cases"]) == 4
    for case in manifest["cases"]:
        source = ROOT / case["source_path"]
        assert source.is_file()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == case["source_sha256"]
        assert case["expected_invariants"]
    assert manifest["safety"]["economic_authority"] is False


def test_historical_narratives_are_not_misrepresented_as_golden_raw_fixtures():
    manifest = json.loads((ROOT / "config/transition_calibration_edge_control_cases_manifest_v1.json").read_text())
    historical = [case for case in manifest["cases"] if case["role"] != "SYNTHETIC_POSITIVE_CONTROL"]
    assert all(case["golden_output_status"] == "BLOCKING_FIXTURE_GAP" for case in historical)
    assert all(case["blocking_reason"] for case in historical)
    munich = next(case for case in historical if case["station"] == "EDDM")
    assert "NOT_NATURAL_V1_CANARY" in munich["role"]

