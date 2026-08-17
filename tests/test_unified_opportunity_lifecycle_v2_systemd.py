from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_service_is_paper_only_networkless_and_narrowly_writable():
    text = (ROOT / "deploy/systemd/weather-unified-opportunity-lifecycle-v2.service").read_text()
    assert "build_unified_opportunity_lifecycle_v2.py" in text
    assert "PrivateNetwork=true" in text
    assert "NoNewPrivileges=true" in text
    assert "ProtectSystem=strict" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/unified_opportunity_lifecycle_v2" in text
    forbidden = ("live", "order", "telegram", "risk")
    command = next(line for line in text.splitlines() if line.startswith("ExecStart="))
    assert not any(word in command.lower() for word in forbidden)


def test_path_and_timer_cover_all_causal_inputs_and_catch_up():
    path = (ROOT / "deploy/systemd/weather-unified-opportunity-lifecycle-v2.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-unified-opportunity-lifecycle-v2.timer").read_text()
    assert "opportunity_lifecycle_v1/latest.json" in path
    assert "atomic_probability_passport/latest.json" in path
    assert "official_weather_closeouts/latest.json" in path
    assert "OnUnitActiveSec=5min" in timer
    assert "Persistent=true" in timer
