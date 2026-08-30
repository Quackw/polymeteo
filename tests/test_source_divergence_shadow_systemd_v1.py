from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_source_divergence_shadow_has_isolated_writers_and_bounded_runtime():
    service = (ROOT / "deploy/systemd/weather-source-divergence-shadow-v1.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-source-divergence-shadow-v1.timer").read_text()
    assert "run_source_divergence_shadow_v1.py" in service
    assert "outputs/source_divergence_shadow_v1" in service
    assert "transition_v2_natural_paper" not in service
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/source_divergence_shadow_v1" in service
    assert "--archive-dir /opt/weather-hunt/state/server68/outputs/source_divergence_shadow_v1/terminal_event_archive" in service
    assert "MemoryMax=160M" in service and "CPUQuota=10%" in service
    assert "OnCalendar=*-*-* *:*:35 UTC" in timer
