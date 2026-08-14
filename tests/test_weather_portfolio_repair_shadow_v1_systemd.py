from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_service_is_bounded_offline_and_read_only_to_lab() -> None:
    service = (
        ROOT / "deploy/systemd/weather-portfolio-repair-shadow-v1.service"
    ).read_text(encoding="utf-8")

    assert "build_weather_portfolio_repair_shadow_v1.py" in service
    assert "weather_reprice_strategy_lab_v1/state.json" in service
    assert "PrivateNetwork=true" in service
    assert "CPUQuota=3%" in service
    assert "MemoryMax=256M" in service
    assert "MemorySwapMax=64M" in service
    assert "ProtectSystem=strict" in service
    assert "ReadOnlyPaths=" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/weather_portfolio_repair_shadow_v1" in service
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in service
    assert "--send" not in service
    assert "EnvironmentFile=" not in service


def test_path_and_timer_are_safe_backstops() -> None:
    path = (
        ROOT / "deploy/systemd/weather-portfolio-repair-shadow-v1.path"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-portfolio-repair-shadow-v1.timer"
    ).read_text(encoding="utf-8")

    assert "weather_reprice_strategy_lab_v1/state.json" in path
    assert "Unit=weather-portfolio-repair-shadow-v1.service" in path
    assert "Persistent=false" in timer
    assert "OnBootSec=" not in timer
    assert "Unit=weather-portfolio-repair-shadow-v1.service" in timer


def test_tmpfiles_only_owns_its_output_directory() -> None:
    config = (
        ROOT / "deploy/tmpfiles/weather-portfolio-repair-shadow-v1.conf"
    ).read_text(encoding="utf-8").strip()

    assert config == (
        "d /opt/weather-hunt/new-chat/outputs/"
        "weather_portfolio_repair_shadow_v1 0755 root root -"
    )
