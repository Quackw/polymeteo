from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_event_driven_unit_is_bounded_and_paper_only() -> None:
    service = (
        ROOT / "deploy/systemd/weather-station-max-jump-atomic-v1.service"
    ).read_text()
    assert "capture_station_max_jump_atomic_v1.py" in service
    assert "--limit 4" in service
    assert "--ingest-limit 2048" in service
    assert "--workers 8" in service
    assert "MemoryMax=384M" in service
    assert "CPUQuota=50%" in service
    assert "CPUWeight=900" in service
    assert "Nice=0" in service
    assert "ProtectSystem=strict" in service
    assert "polymarket_connection_quote_cache.json" in service
    assert "--timing /opt/weather-hunt/new-chat/outputs/peak_timing_shadow_v2/state.json" in service
    assert "After=network-online.target weather-wu-fast-current.service weather-peak-timing-shadow.service weather-city-passport-v2.service" in service
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/peak_timing_shadow_v2/state.json" in service
    assert "/opt/weather-hunt/new-chat/outputs/peak_timing_shadow_v2/state.json" in next(
        line for line in service.splitlines() if line.startswith("ReadOnlyPaths=")
    )
    assert "--city-passport /opt/weather-hunt/new-chat/outputs/city_passport_v2/latest.json" in service
    assert "/opt/weather-hunt/new-chat/outputs/city_passport_v2/latest.json" in next(
        line for line in service.splitlines() if line.startswith("ReadOnlyPaths=")
    )
    assert "Telegram" not in service
    assert "order" not in service.lower()
    assert "risk" not in service.lower()


def test_path_watches_request_journal_and_quote_cache_for_bounded_retry() -> None:
    path = (
        ROOT / "deploy/systemd/weather-station-max-jump-atomic-v1.path"
    ).read_text()
    assert "PathChanged=" in path
    assert "station_max_jump_atomic_v1/requests.jsonl" in path
    assert "PathChanged=/opt/polymeteo_executor/data/polymarket_connection_quote_cache.json" in path
    assert "weather-station-max-jump-atomic-v1.service" in path
