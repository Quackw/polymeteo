import json
from pathlib import Path

from scripts.aviation_weather_shadow import load_cloud_rows


def test_newest_cloud_source_wins_per_station(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    new = tmp_path / "new.json"
    old.write_text(
        json.dumps(
            {"rows": {"EDDM": {"observed_at_utc": "2026-07-27T13:30:00+00:00"}}}
        )
    )
    new.write_text(
        json.dumps(
            {"rows": {"EDDM": {"observed_at_utc": "2026-07-27T13:40:00+00:00"}}}
        )
    )
    merged = load_cloud_rows([old, new])
    assert merged["EDDM"]["observed_at_utc"].endswith("13:40:00+00:00")
