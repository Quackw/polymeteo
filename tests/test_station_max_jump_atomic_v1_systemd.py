from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_event_driven_unit_is_bounded_and_paper_only() -> None:
    service = (
        ROOT / "deploy/systemd/weather-station-max-jump-atomic-v1.service"
    ).read_text()
    assert "capture_station_max_jump_atomic_v1.py" in service
    assert "--limit 4" in service
    assert "--workers 8" in service
    assert "MemoryMax=384M" in service
    assert "CPUQuota=30%" in service
    assert "ProtectSystem=strict" in service
    assert "polymarket_connection_quote_cache.json" in service
    assert "Telegram" not in service
    assert "order" not in service.lower()
    assert "risk" not in service.lower()


def test_path_watches_only_append_only_jump_request_journal() -> None:
    path = (
        ROOT / "deploy/systemd/weather-station-max-jump-atomic-v1.path"
    ).read_text()
    assert "PathChanged=" in path
    assert "station_max_jump_atomic_v1/requests.jsonl" in path
    assert "weather-station-max-jump-atomic-v1.service" in path
