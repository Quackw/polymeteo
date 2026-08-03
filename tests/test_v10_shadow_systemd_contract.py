from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-degree-transition-v10-shadow.service"
TIMER = ROOT / "deploy/systemd/weather-degree-transition-v10-shadow.timer"
FORWARD_SERVICE = ROOT / "deploy/systemd/weather-degree-transition-v10-forward.service"
FORWARD_TIMER = ROOT / "deploy/systemd/weather-degree-transition-v10-forward.timer"
CAPTURE_OVERRIDE = (
    ROOT
    / "deploy/systemd/weather-temperature-ladder-books.service.d"
    / "60-v10-source-contract.conf"
)


def test_capture_reads_automatic_wu_snapshot_without_changing_decisions():
    text = CAPTURE_OVERRIDE.read_text(encoding="utf-8")

    assert "WEATHER_WU_HISTORY_CONFIRM_PATH=" in text
    assert "/outputs/wu_history_source/wu_daily_history_confirm.json" in text
    assert "ReadOnlyPaths=" in text
    assert "ExecStart" not in text


def test_v10_board_service_is_offline_paper_only_and_bounded():
    text = SERVICE.read_text(encoding="utf-8")

    assert "build_degree_transition_v10_shadow.py" in text
    assert "PrivateNetwork=true" in text
    assert "CPUQuota=15%" in text
    assert "MemoryMax=256M" in text
    assert "NoNewPrivileges=true" in text
    assert "ReadOnlyPaths=" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/degree_transition_v10_shadow" in text
    assert "telegram" not in text.lower()
    assert "orders" not in text.lower()
    assert "risk" not in text.lower()


def test_v10_board_timer_runs_after_five_minute_capture():
    text = TIMER.read_text(encoding="utf-8")

    assert "OnCalendar=*:01,06,11,16,21,26,31,36,41,46,51,56" in text
    assert "Persistent=true" in text


def test_v10_forward_accountant_is_offline_paper_only_and_bounded():
    text = FORWARD_SERVICE.read_text(encoding="utf-8")

    assert "account_degree_transition_v10_forward.py" in text
    assert "pair_market_settlement_cache.json" in text
    assert "PrivateNetwork=true" in text
    assert "CPUQuota=10%" in text
    assert "MemoryMax=192M" in text
    assert "NoNewPrivileges=true" in text
    assert "ReadOnlyPaths=" in text
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/degree_transition_v10_forward" in text
    assert "--required-closed 20 --required-days 3" in text
    assert "--new-position-mode observation_only" in text
    assert "--quarantine-reason v10_unfitted_probability_forward_failure_0_of_26" in text
    assert "telegram" not in text.lower()
    assert "orders" not in text.lower()
    assert "risk" not in text.lower()


def test_v10_forward_timer_runs_after_shadow_board():
    text = FORWARD_TIMER.read_text(encoding="utf-8")

    assert "OnCalendar=*:02,07,12,17,22,27,32,37,42,47,52,57" in text
    assert "Persistent=true" in text
    assert "Unit=weather-degree-transition-v10-forward.service" in text
