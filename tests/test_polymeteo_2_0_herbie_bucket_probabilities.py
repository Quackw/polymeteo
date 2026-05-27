import tempfile
import json
from pathlib import Path

from scripts.polymeteo_2_0_herbie_bucket_probabilities import (
    build_probability_surfaces,
    member_values_by_city_date,
    run_herbie_bucket_probabilities,
)


def test_member_values_by_city_date_collects_member_tmax():
    payload = {
        "tmax_summary": [
            {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 17.8},
            {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 18.2},
            {"icao": "EHAM", "local_date": "2026-05-08", "tmax_c": 17.5},
        ]
    }

    values = member_values_by_city_date(payload)

    assert values[("EGLC", "2026-05-08")] == [17.8, 18.2]
    assert values[("EHAM", "2026-05-08")] == [17.5]


def test_build_probability_surfaces_uses_herbie_ensemble_summary():
    payload = {
        "cycle_utc": "2026-05-08T06:00:00+00:00",
        "model_ids": ["gefs_c00_atmos25", "gefs_p01_atmos25"],
        "tmax_summary": [
            {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 17.8},
            {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 18.2},
        ],
        "ensemble_tmax_summary": [
            {
                "icao": "EGLC",
                "city": "London",
                "local_date": "2026-05-08",
                "cycle_utc": "2026-05-08T06:00:00+00:00",
                "member_count": 2,
                "tmax_p50_c": 18.0,
                "tmax_mean_c": 18.0,
                "tmax_min_c": 17.8,
                "tmax_max_c": 18.2,
                "bucket_probabilities": {"18": 1.0},
            }
        ],
    }

    surfaces = build_probability_surfaces(payload)

    assert len(surfaces) == 1
    assert surfaces[0]["icao"] == "EGLC"
    assert surfaces[0]["ensemble_count"] == 2
    assert surfaces[0]["best_bucket_c"] is not None
    assert surfaces[0]["probabilities"]


def test_run_herbie_bucket_probabilities_writes_outputs():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        source = tmp_path / "herbie.json"
        source.write_text(
            """
{
  "cycle_utc": "2026-05-08T06:00:00+00:00",
  "model_ids": ["gefs_c00_atmos25", "gefs_p01_atmos25"],
  "tmax_summary": [
    {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 17.8},
    {"icao": "EGLC", "local_date": "2026-05-08", "tmax_c": 18.2}
  ],
  "ensemble_tmax_summary": [
    {
      "icao": "EGLC",
      "city": "London",
      "local_date": "2026-05-08",
      "cycle_utc": "2026-05-08T06:00:00+00:00",
      "member_count": 2,
      "tmax_p50_c": 18.0,
      "tmax_mean_c": 18.0,
      "tmax_min_c": 17.8,
      "tmax_max_c": 18.2,
      "bucket_probabilities": {"18": 1.0}
    }
  ]
}
""".strip(),
            encoding="utf-8",
        )

        result = run_herbie_bucket_probabilities(
            herbie_json=source,
            jsonl_path=tmp_path / "rows.jsonl",
            json_path=tmp_path / "latest.json",
            csv_path=tmp_path / "rows.csv",
            markdown_path=tmp_path / "report.md",
        )

        assert result["surface_count"] == 1
        assert (tmp_path / "latest.json").exists()
        assert (tmp_path / "rows.csv").exists()
        assert (tmp_path / "report.md").exists()
        assert (tmp_path / "rows.jsonl").exists()


def test_run_herbie_bucket_probabilities_skips_empty_source_outputs():
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        source = tmp_path / "herbie.json"
        source.write_text(json.dumps({"ensemble_tmax_summary": []}), encoding="utf-8")
        latest = tmp_path / "latest.json"
        latest.write_text("keep", encoding="utf-8")

        result = run_herbie_bucket_probabilities(
            herbie_json=source,
            jsonl_path=tmp_path / "rows.jsonl",
            json_path=latest,
            csv_path=tmp_path / "rows.csv",
            markdown_path=tmp_path / "report.md",
        )

        assert result["status"] == "no_data"
        assert result["surface_count"] == 0
        assert latest.read_text(encoding="utf-8") == "keep"
        assert not (tmp_path / "rows.jsonl").exists()
