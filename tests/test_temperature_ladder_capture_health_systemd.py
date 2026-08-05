from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = (
    ROOT
    / "deploy"
    / "systemd"
    / "weather-temperature-ladder-capture-health.service"
)


def test_health_unit_stays_paper_only_and_uses_bounded_summary() -> None:
    text = SERVICE.read_text(encoding="utf-8")

    assert "verify_temperature_ladder_capture.py" in text
    assert "--summary-only" in text
    assert "MemoryMax=100M" in text
    assert "PrivateNetwork=true" in text
    assert "ReadOnlyPaths=" in text
    assert "ReadWritePaths=" in text
