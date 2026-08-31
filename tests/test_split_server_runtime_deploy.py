from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_executor_unit_explicitly_disables_every_external_action():
    unit = read("deploy/systemd/polymeteo-executor-174.service")
    for setting in (
        "POLYMETEO_AUTO_BOT_ENABLED=false",
        "POLYMETEO_LIVE_TRADING_ENABLED=false",
        "POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false",
        "POLYMETEO_TELEGRAM_LISTENER_ENABLED=false",
        "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false",
        "POLYMETEO_HEAVY_REFRESH_ENABLED=false",
    ):
        assert f"Environment={setting}" in unit
    assert "/opt/polymeteo_releases/current/polymeteo_unified.py" in unit


def test_executor_unit_does_not_force_periodic_runtime_restarts():
    unit = read("deploy/systemd/polymeteo-executor-174.service")
    assert "RuntimeMaxSec=" not in unit
    assert "MemoryHigh=2500M" in unit
    assert "MemoryMax=4G" in unit


def test_weather_hunt_observer_is_decoupled_from_executor_python():
    unit = read("deploy/systemd/weather-hunt.service")
    assert "WEATHER_HUNT_PYTHON=/usr/bin/python3" in unit
    assert "/opt/polymeteo_executor/.venv" not in unit
    assert "POLYMETEO_LIVE_TRADING_ENABLED=false" in unit
    assert "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false" in unit
    assert "WEATHER_HUNT_HOT_INTERVAL_SEC=600" in unit
    assert "WEATHER_HUNT_HOT_IDLE_INTERVAL_SEC=600" in unit
    assert "WEATHER_HUNT_HOT_MAX_LOAD=2.0" in unit


def test_weather_hunt_dropin_cannot_restore_old_fast_duplicate_loop():
    override = read(
        "deploy/systemd/weather-hunt.service.d/50-safe-observer-cadence.conf"
    )
    assert "WEATHER_HUNT_HOT_INTERVAL_SEC=600" in override
    assert "WEATHER_HUNT_HOT_IDLE_INTERVAL_SEC=600" in override
    assert "WEATHER_HUNT_HOT_MAX_LOAD=2.0" in override
    assert "WEATHER_HUNT_HOT_INTERVAL_SEC=120" not in override


def test_release_activation_verifies_all_safety_flags():
    activator = read("deploy/bin/activate_polymeteo_executor_release.sh")
    for setting in (
        "POLYMETEO_AUTO_BOT_ENABLED=false",
        "POLYMETEO_LIVE_TRADING_ENABLED=false",
        "POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM=false",
        "POLYMETEO_TELEGRAM_LISTENER_ENABLED=false",
        "POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false",
    ):
        assert setting in activator


def test_release_activator_installs_bounded_heavy_context_timer():
    activator = read("deploy/bin/activate_polymeteo_executor_release.sh")
    assert (
        '"polymeteo-heavy-context-refresh.service:polymeteo-heavy-context-refresh.service"'
        in activator
    )
    assert (
        '"polymeteo-heavy-context-refresh.timer:polymeteo-heavy-context-refresh.timer"'
        in activator
    )
    assert "systemctl restart polymeteo-heavy-context-refresh.timer" in activator
    assert "systemctl is-active --quiet polymeteo-heavy-context-refresh.timer" in activator


def test_release_activator_installs_event_driven_high_water_receipt_publisher():
    activator = read("deploy/bin/activate_polymeteo_executor_release.sh")
    assert (
        '"polymeteo-source-high-water-receipt-publish.service:'
        'polymeteo-source-high-water-receipt-publish.service"'
        in activator
    )
    assert (
        '"polymeteo-source-high-water-receipt-publish.path:'
        'polymeteo-source-high-water-receipt-publish.path"'
        in activator
    )
    assert "systemctl restart polymeteo-source-high-water-receipt-publish.path" in activator


def test_state_pull_uses_canonical_executor_host_and_safe_contract():
    puller = read("deploy/bin/pull_executor_state.py")
    assert 'host = "174.138.0.113"' in puller
    assert 'manifest.get("shadow_only") is not True' in puller
    assert 'manifest.get("live_trading_allowed") is not False' in puller
    assert "checksum mismatch" in puller


def test_release_builder_rejects_every_persistent_top_level_directory():
    builder = read("deploy/bin/build_polymeteo_executor_release.sh")
    assert "rev-parse --is-inside-work-tree" in builder
    assert '[[ ! -d "${source_repo}/.git" ]]' not in builder
    for name in (
        "data",
        "reports",
        "runtime",
        "logs",
        "outputs",
        "archive",
        "backups",
        "cache",
    ):
        assert f"-name {name}" in builder
    assert "COPYFILE_DISABLE=1 tar --no-xattrs" in builder
    assert '"release_name"' in builder
    assert '"commit"' in builder
    installer = read("deploy/bin/install_polymeteo_executor_release.sh")
    assert "release metadata is missing or invalid" in installer
