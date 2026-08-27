from __future__ import annotations

from scripts import resource_growth_radar as radar


def test_append_only_journal_mtime_change_is_not_a_full_rewrite(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(radar, "BASE_DIR", tmp_path)
    monkeypatch.setattr(
        radar,
        "FILE_POLICIES",
        {"data/example.jsonl": 1024 * 1024},
    )
    path = tmp_path / "data" / "example.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("{}\n", encoding="utf-8")

    rows = radar.collect_files(
        {"files": {"data/example.jsonl": {"size_bytes": 0, "mtime_ns": 1}}},
        radar.MIN_SLOPE_INTERVAL_SEC,
    )

    assert rows[0]["rewrite_detected"] is False
    assert rows[0]["projected_rewrite_bytes_per_day"] is None
    assert rows[0]["projected_growth_bytes_per_day"] is not None


def test_designated_projection_mtime_change_is_a_full_rewrite(tmp_path, monkeypatch) -> None:
    relative = "reports/analysis/weather_brain_truth_audit.json"
    monkeypatch.setattr(radar, "BASE_DIR", tmp_path)
    monkeypatch.setattr(radar, "FILE_POLICIES", {relative: 1024 * 1024})
    path = tmp_path / relative
    path.parent.mkdir(parents=True)
    path.write_text("{}\n", encoding="utf-8")

    rows = radar.collect_files(
        {"files": {relative: {"size_bytes": path.stat().st_size, "mtime_ns": 1}}},
        radar.MIN_SLOPE_INTERVAL_SEC,
    )

    assert rows[0]["rewrite_detected"] is True
    assert rows[0]["projected_rewrite_bytes_per_day"] is not None
