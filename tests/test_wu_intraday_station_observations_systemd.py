from pathlib import Path

from work.audit_runtime_topology import classify, inspect_unit


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-wu-intraday-station-observations.service"
LADDER_DROPIN = (
    ROOT
    / "deploy/systemd/weather-temperature-ladder-books.service.d"
    / "55-wu-intraday-settlement-station.conf"
)
TMPFILES = ROOT / "deploy/tmpfiles/weather-wu-intraday-station-observations.conf"


def _exec_start(service: str) -> str:
    return next(
        line.split("=", 1)[1]
        for line in service.splitlines()
        if line.startswith("ExecStart=")
    )


def test_service_is_bounded_paper_only_and_loads_dedicated_api_credential() -> None:
    service = SERVICE.read_text(encoding="utf-8")
    command = _exec_start(service)

    assert "capture_wu_intraday_station_observations.py" in command
    assert "--active-targets " in command
    assert "--state " in command
    assert "--output " in command
    assert "--journal " in command
    assert command.count("--priority-events ") == 3
    assert "/outputs/single_owner_proposal_board_v2/latest.json" in command
    assert "/outputs/airport_degree_transition_shadow_v1/latest.json" in command
    assert "/outputs/weather_architecture_repair_shadow_v1/latest.json" in command
    assert "--limit 12" in command
    assert "--timeout 20" in command
    assert "--max-observation-age-seconds 5400" in command
    assert "ConditionPathExists=/etc/polymeteo/wu_history_api_key" in service
    assert (
        "LoadCredential=wu_history_api_key:/etc/polymeteo/wu_history_api_key"
        in service
    )
    assert "EnvironmentFile=" not in service
    assert "/opt/polymeteo_executor/.env" not in service
    assert "WU_HISTORY_API_KEY=" not in service
    assert "apiKey=" not in service
    assert "CPUQuota=15%" in service
    assert "MemoryMax=192M" in service
    assert "TimeoutStartSec=3min" in service
    assert "Before=weather-temperature-ladder-books.service" in service
    assert "After=network-online.target" in service
    assert "After=network-online.target weather-temperature-ladder-books.service" not in service
    assert "NoNewPrivileges=true" in service
    assert "ProtectSystem=strict" in service
    assert "ProtectHome=true" in service
    assert "RuntimeDirectory=weather-wu-intraday-station-observations" in service
    assert "/run/weather-wu-intraday-station-observations/capture.lock" in command
    assert (
        "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/"
        "wu_intraday_station_observations"
    ) in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs\n" not in service
    for forbidden in ("telegram", "orders", "risk", "live"):
        assert forbidden not in command.lower()


def test_ladder_transaction_fetches_and_waits_for_exact_source_once() -> None:
    dropin = LADDER_DROPIN.read_text(encoding="utf-8")

    assert "Wants=weather-wu-intraday-station-observations.service" in dropin
    assert "After=weather-wu-intraday-station-observations.service" in dropin
    assert "OnCalendar=" not in dropin
    assert not (
        ROOT
        / "deploy/systemd/weather-wu-intraday-station-observations.timer"
    ).exists()


def test_tmpfiles_bootstraps_the_only_writable_output_directory() -> None:
    assert TMPFILES.read_text(encoding="utf-8") == (
        "d /opt/weather-hunt/new-chat/outputs/wu_intraday_station_observations "
        "0755 root root -\n"
    )


def test_runtime_topology_registers_collector_as_non_money_source() -> None:
    service_name = "weather-wu-intraday-station-observations.service"
    service = SERVICE.read_text(encoding="utf-8")
    command = _exec_start(service)

    assert classify(service_name) == "SOURCE"
    unit = inspect_unit(
        {
            "service": service_name,
            "timer": service_name.replace(".service", ".timer"),
            "active": True,
            "exec_start": command,
            "environment": ["PYTHONDONTWRITEBYTECODE=1"],
        },
        ROOT,
    )

    assert unit["role"] == "SOURCE"
    assert unit["evidence_state"] == "PROVEN"
    assert unit["money_capable"] is False
    assert unit["external_side_effects_allowed"] is False
    assert unit["explicit_write_targets"] == [
        "/opt/weather-hunt/new-chat/outputs/wu_intraday_station_observations/journal.jsonl",
        "/opt/weather-hunt/new-chat/outputs/wu_intraday_station_observations/latest.json",
        "/opt/weather-hunt/new-chat/outputs/wu_intraday_station_observations/state.json",
    ]
    assert all(
        target.startswith(
            "/opt/weather-hunt/new-chat/outputs/wu_intraday_station_observations/"
        )
        for target in unit["write_targets"]
    )
