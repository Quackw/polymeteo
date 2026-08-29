from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def unit(name: str) -> str:
    return (ROOT / "deploy/systemd" / name).read_text(encoding="utf-8")


def test_remote_source_lead_has_immutable_three_phase_route() -> None:
    request = unit("weather-source-lead-remote-request-v1.service")
    compute = unit("polymeteo-source-lead-remote-compute-v1.service")
    pull = unit("weather-source-lead-remote-pull-v1.service")
    assert " request " in request
    assert "After=network-online.target\n" in request
    assert "After=network-online.target weather-" not in request
    assert "--push-path /srv/weather-compute/incoming/source_lead_remote_v1/request.tar.gz" in request
    assert "--source-lead-contract /opt/weather-hunt/new-chat/config/source_lead_shadow_v1.json" in request
    assert "--lifecycle-contract /opt/weather-hunt/new-chat/config/transition_v2_natural_paper_lifecycle_v1.json" in request
    assert (ROOT / "config/source_lead_shadow_v1.json").is_file()
    assert (ROOT / "config/transition_v2_natural_paper_lifecycle_v1.json").is_file()
    assert "User=weather_compute" in compute and " compute " in compute
    assert " pull " in pull and "--max-age-seconds 180" in pull
    assert "--state-root /opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1" in pull
    assert "--report-root /opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1" in pull
    assert "/opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1" not in compute
    assert "/opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1" not in compute


def test_remote_source_lead_phases_do_not_overlap() -> None:
    assert "OnCalendar=*-*-* *:*:25" in unit("weather-source-lead-remote-request-v1.timer")
    assert "OnCalendar=*-*-* *:*:35" in unit("polymeteo-source-lead-remote-compute-v1.timer")
    assert "OnCalendar=*-*-* *:*:50" in unit("weather-source-lead-remote-pull-v1.timer")


def test_remote_source_lead_cannot_write_economy_or_trade_state() -> None:
    combined = "\n".join(
        unit(name)
        for name in (
            "weather-source-lead-remote-request-v1.service",
            "polymeteo-source-lead-remote-compute-v1.service",
            "weather-source-lead-remote-pull-v1.service",
        )
    )
    for forbidden in ("paper_positions", "economic_owner", "daily_pnl", "orders", "telegram"):
        assert forbidden not in combined.lower()
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/source_lead_remote_v1" in combined
    assert "ReadWritePaths=/opt/weather-hunt/state/server68/outputs/source_lead_remote_v1/staging /opt/weather-hunt/state/server68/outputs/source_lead_shadow_v1 /opt/weather-hunt/new-chat/outputs/source_lead_shadow_v1" in combined
