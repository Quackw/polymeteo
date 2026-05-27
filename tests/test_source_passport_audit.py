import json
from pathlib import Path

from scripts.source_passport_audit import build_source_passport_audit, write_outputs


def test_source_passport_audit_reports_runtime_city_contract(tmp_path: Path):
    runtime = tmp_path / "runtime.json"
    runtime.write_text(
        json.dumps(
            {
                "cities": {
                    "LFPB": {
                        "city": "Paris",
                        "model_maxes": {
                            "gfs_seamless": 20.0,
                            "ecmwf_ifs025": 20.1,
                            "icon_seamless": 19.9,
                        },
                    },
                    "RKSI": {
                        "city": "Seoul",
                        "model_maxes": {
                            "gfs_seamless": 21.0,
                            "ecmwf_ifs025": 20.8,
                            "icon_seamless": 20.9,
                        },
                    },
                }
            }
        ),
        encoding="utf-8",
    )

    payload = build_source_passport_audit(runtime_state_path=runtime)
    assert payload["city_count"] == 2
    assert payload["missing_required_model_city_count"] == 1
    seoul = next(row for row in payload["rows"] if row["icao"] == "RKSI")
    assert seoul["region"] == "korea"
    assert "kma_ldps" in seoul["missing_required_models"]

    outputs = write_outputs(payload, json_path=tmp_path / "audit.json", md_path=tmp_path / "audit.md")
    assert Path(outputs["json"]).exists()
    assert "Source Passport Audit" in Path(outputs["markdown"]).read_text(encoding="utf-8")
