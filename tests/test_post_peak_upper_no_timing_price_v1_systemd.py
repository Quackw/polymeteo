from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_timing_price_unit_is_observer_only_and_isolated() -> None:
    service = (
        ROOT
        / "deploy/systemd/weather-post-peak-upper-no-timing-price-v1.service"
    ).read_text(encoding="utf-8")
    timer = (
        ROOT / "deploy/systemd/weather-post-peak-upper-no-timing-price-v1.timer"
    ).read_text(encoding="utf-8")

    assert "post_peak_upper_no_timing_price_v1.py" in service
    assert "--journal-lookback-files 1" in service
    assert "--start-at-end-if-new" in service
    assert "--bootstrap-board" in service
    assert "airport_degree_transition_shadow_v1/journal" in service
    assert "pair_market_settlement_cache.json" in service
    assert "post_peak_upper_no_v11_forward" not in service
    assert "new-position-mode" not in service
    assert "PrivateNetwork=true" in service
    assert "NoNewPrivileges=true" in service
    assert "CPUQuota=10%" in service
    assert "OnUnitInactiveSec=10min" in timer


def test_timing_price_unit_cannot_write_strategy_or_accounting_state() -> None:
    service = (
        ROOT
        / "deploy/systemd/weather-post-peak-upper-no-timing-price-v1.service"
    ).read_text(encoding="utf-8")
    read_write = next(
        line for line in service.splitlines() if line.startswith("ReadWritePaths=")
    )

    assert read_write == (
        "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/"
        "post_peak_upper_no_timing_price_v1"
    )
    assert "airport_degree_transition_shadow_v1" not in read_write
    assert "post_peak_upper_no_v11_forward" not in read_write


def test_timing_price_output_directory_has_tmpfiles_contract() -> None:
    tmpfiles = (
        ROOT
        / "deploy/tmpfiles/weather-post-peak-upper-no-timing-price-v1.conf"
    ).read_text(encoding="utf-8")

    assert tmpfiles.strip() == (
        "d /opt/weather-hunt/state/server68/outputs/"
        "post_peak_upper_no_timing_price_v1 0755 502 50 -"
    )
