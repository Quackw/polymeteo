from __future__ import annotations

import json
from pathlib import Path

from core.project_thermal_core import annotate_rows


def test_thermal_core_annotation_filters_feature_log_to_needed_keys(tmp_path: Path) -> None:
    feature_log = tmp_path / "features.jsonl"
    day_state = tmp_path / "day_state.json"
    feature_log.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "icao": "KSEA",
                        "target_local_date": "2026-05-31",
                        "timestamp_utc": "2026-05-31T12:00:00+00:00",
                        "current_temp_c": 20.0,
                        "day_max_c": 20.0,
                    },
                    sort_keys=True,
                ),
                json.dumps(
                    {
                        "icao": "KDEN",
                        "target_local_date": "2026-05-31",
                        "timestamp_utc": "2026-05-31T12:00:00+00:00",
                        "current_temp_c": 99.0,
                        "day_max_c": 99.0,
                    },
                    sort_keys=True,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    day_state.write_text("{}", encoding="utf-8")

    rows = annotate_rows(
        [{"icao": "KSEA", "local_date": "2026-05-31", "bucket_c": 21, "side": "NO"}],
        feature_log_jsonl=feature_log,
        day_state_json=day_state,
    )

    assert rows[0]["icao"] == "KSEA"
    assert rows[0].get("thermal_core_day_max_c") != 99.0
