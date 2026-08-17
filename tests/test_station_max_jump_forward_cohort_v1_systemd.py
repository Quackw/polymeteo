from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_forward_cohort_runtime_is_isolated_and_paper_only() -> None:
    service = (
        ROOT / "deploy/systemd/weather-station-max-jump-forward-cohort-v1.service"
    ).read_text()
    path = (
        ROOT / "deploy/systemd/weather-station-max-jump-forward-cohort-v1.path"
    ).read_text()
    timer = (
        ROOT / "deploy/systemd/weather-station-max-jump-forward-cohort-v1.timer"
    ).read_text()
    tmpfiles = (
        ROOT / "deploy/tmpfiles/weather-station-max-jump-forward-cohort-v1.conf"
    ).read_text()

    assert "build_station_max_jump_forward_cohort_v1.py" in service
    assert "After=weather-station-max-jump-atomic-v1.service" in service
    assert "PrivateNetwork=true" in service
    assert "InaccessiblePaths=/root/.ssh /root/.config /opt/polymeteo_executor/.env" in service
    assert "pair_market_settlement_cache.json" in service
    assert "outputs/station_max_jump_forward_cohort_v1" in service
    assert "CPUQuota=10%" in service
    assert "MemoryMax=192M" in service
    assert "TimeoutStartSec=180" in service
    assert "telegram" not in service.lower()
    assert "PathChanged=/opt/weather-hunt/new-chat/outputs/station_max_jump_atomic_v1/captures" in path
    assert "Unit=weather-station-max-jump-forward-cohort-v1.service" in path
    assert "OnCalendar=*-*-* *:02,17,32,47:00" in timer
    assert "Persistent=true" in timer
    assert "station_max_jump_forward_cohort_v1" in tmpfiles


def test_forward_source_has_no_live_order_or_telegram_authority() -> None:
    text = (
        ROOT / "work/build_station_max_jump_forward_cohort_v1.py"
    ).read_text()
    forbidden = ("requests.post", "sendMessage", "create_order", "place_order", "LIVE_TRADING")
    assert all(token not in text for token in forbidden)
    assert '"decision_influence": False' in text
    assert '"telegram_sent": False' in text
