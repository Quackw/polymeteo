from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_cycle5_evidence_v2_service_is_bounded_offline_and_paper_only():
    service = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5-evidence-v2.service").read_text()
    assert "build_weather_exact_next_degree_cycle5_evidence_v2.py" in service
    assert "weather_exact_next_degree_cycle5_evidence_v2.json" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=4%" in service
    assert "MemoryMax=128M" in service
    assert "EnvironmentFile=" not in service
    assert "--live" not in service
    assert "telegram" not in service.lower()


def test_cycle5_evidence_v2_path_timer_and_tmpfiles_are_isolated():
    path = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5-evidence-v2.path").read_text()
    timer = (ROOT / "deploy/systemd/weather-exact-next-degree-cycle5-evidence-v2.timer").read_text()
    tmpfiles = (ROOT / "deploy/tmpfiles/weather-exact-next-degree-cycle5-evidence-v2.conf").read_text().strip()
    assert "weather-exact-next-degree-cycle5-evidence-v2.service" in path
    assert "OnCalendar=*:2/15" in timer
    assert tmpfiles == "d /opt/weather-hunt/new-chat/outputs/weather_exact_next_degree_cycle5_evidence_v2 0755 root root -"
