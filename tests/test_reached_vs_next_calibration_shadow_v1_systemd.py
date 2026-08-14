from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_reached_vs_next_service_is_bounded_offline_and_non_monetary() -> None:
    service = (
        ROOT
        / "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.service"
    ).read_text(encoding="utf-8")

    assert "build_reached_vs_next_calibration_shadow_v1.py" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=3%" in service
    assert "MemoryMax=96M" in service
    assert "MemorySwapMax=32M" in service
    assert "ProtectSystem=strict" in service
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in service
    assert "outputs/weather_architecture_repair_shadow_v1/latest.json" in service
    assert "outputs/official_weather_closeouts/latest.json" in service
    assert "--send" not in service
    assert "telegram" not in service.lower()
    assert "order" not in service.lower()
    assert "live" not in service.lower()


def test_reached_vs_next_path_and_timer_are_safe_backstops() -> None:
    path = (
        ROOT / "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.path"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-reached-vs-next-calibration-shadow-v1.timer"
    ).read_text(encoding="utf-8")

    assert "weather_architecture_repair_shadow_v1/latest.json" in path
    assert "official_weather_closeouts/latest.json" in path
    assert "Unit=weather-reached-vs-next-calibration-shadow-v1.service" in path
    assert "Persistent=false" in timer
    assert "OnBootSec=" not in timer
    assert "Unit=weather-reached-vs-next-calibration-shadow-v1.service" in timer


def test_reached_vs_next_tmpfiles_only_owns_its_output_directory() -> None:
    config = (
        ROOT / "deploy/tmpfiles/weather-reached-vs-next-calibration-shadow-v1.conf"
    ).read_text(encoding="utf-8").strip()

    assert config == (
        "d /opt/weather-hunt/new-chat/outputs/"
        "reached_vs_next_calibration_shadow_v1 0755 root root -"
    )
