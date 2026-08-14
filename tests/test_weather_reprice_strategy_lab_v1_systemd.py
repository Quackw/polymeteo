from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SERVICE = ROOT / "deploy/systemd/weather-reprice-strategy-lab-v1.service"
PATH_UNIT = ROOT / "deploy/systemd/weather-reprice-strategy-lab-v1.path"
TIMER = ROOT / "deploy/systemd/weather-reprice-strategy-lab-v1.timer"
TMPFILES = ROOT / "deploy/tmpfiles/weather-reprice-strategy-lab-v1.conf"


def test_service_is_isolated_paper_only_and_reads_one_atomic_generation() -> None:
    text = SERVICE.read_text(encoding="utf-8")
    assert "Description=Compare eleven weather signals" in text
    assert "PrivateNetwork=true" in text
    assert "ProtectSystem=strict" in text
    assert "NoNewPrivileges=true" in text
    assert "MemoryMax=512M" in text
    assert "MemorySwapMax=128M" in text
    assert "CPUQuota=8%" in text
    assert "TimeoutStartSec=360" in text
    assert "TimeoutStartSec=180" not in text
    assert "TimeoutStartSec=90" not in text
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in text
    assert "--atomic /opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in text
    assert "--timing /opt/weather-hunt/new-chat/outputs/peak_timing_shadow_v2/state.json" in text
    assert "--source-authority /opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in text
    assert "After=weather-atomic-probability-passport.service weather-peak-timing-shadow.service weather-source-authority-audit-v1.service" in text
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/weather_source_authority_audit_v1/latest.json" in text
    assert "--settlement-cache /opt/weather-hunt/new-chat/outputs/pair_market_settlement_cache.json" in text
    assert "EnvironmentFile=" not in text
    assert "--send" not in text


def test_path_tracks_atomic_replacement_and_timer_is_only_a_backstop() -> None:
    path_text = PATH_UNIT.read_text(encoding="utf-8")
    timer_text = TIMER.read_text(encoding="utf-8")
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/atomic_probability_passport/latest.json" in path_text
    assert "Unit=weather-reprice-strategy-lab-v1.service" in path_text
    assert "OnCalendar=*-*-* *:03,08,13,18,23,28,33,38,43,48,53,58:30" in timer_text
    assert "Description=Backstop the 55-line weather reprice paper lab" in timer_text
    assert "Persistent=true" in timer_text
    assert "Unit=weather-reprice-strategy-lab-v1.service" in timer_text


def test_state_must_be_initialized_explicitly_before_scheduler_can_run() -> None:
    service = SERVICE.read_text(encoding="utf-8")
    assert "ConditionPathExists=/opt/weather-hunt/new-chat/outputs/weather_reprice_strategy_lab_v1/state.json" in service
    assert "--initialize" not in service


def test_tmpfiles_owns_only_the_new_paper_output_directory() -> None:
    assert TMPFILES.read_text(encoding="utf-8").strip() == (
        "d /opt/weather-hunt/new-chat/outputs/weather_reprice_strategy_lab_v1 0755 root root -"
    )
