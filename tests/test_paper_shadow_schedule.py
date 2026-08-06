from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
UNITS = ROOT / "ops" / "polymeteo" / "systemd"


def unit(name: str) -> str:
    return (UNITS / name).read_text(encoding="utf-8")


def test_heavy_accounting_does_not_hold_prospective_census_lock() -> None:
    accounting = unit("weather-degree-transition-accounting-shadow.service")
    prospective = unit("weather-degree-transition-prospective-shadow.service")

    assert "/run/weather-degree-transition/accounting.lock" in accounting
    assert "/run/weather-degree-transition/census.lock" not in accounting
    assert "/run/weather-degree-transition/census.lock" in prospective
    assert "paper_signal_settlement_reconciler.py" not in accounting
    assert "degree_transition_fee_v9" in accounting
    assert "degree_transition_accounting_shadow_v7" in accounting
    assert accounting.count("ConditionPathExists=") == 2
    assert "degree_transition_price_guard_v3" not in accounting
    assert "degree_transition_accounting_shadow_v2" not in accounting
    assert "degree_transition_fee_v9" in prospective
    assert "/scripts/degree_transition_shadow_adapter.py" in prospective
    assert "/work/degree_transition_shadow_adapter.py" not in prospective
    assert "--fee-rate 0.05" in prospective


def test_heavy_accounting_skips_busy_collector_without_dropping_census() -> None:
    accounting = unit("weather-degree-transition-accounting-shadow.service")

    assert "/proc/loadavg" in accounting
    assert "skipped reconciliation remains pending" in accounting


def test_duplicate_path_trigger_is_removed_and_accounting_is_spaced_out() -> None:
    assert not (UNITS / "weather-degree-transition-accounting-shadow.path").exists()
    timer = unit("weather-degree-transition-accounting-shadow.timer")
    assert "OnCalendar=*-*-* 01/4:49:00" in timer
    assert "OnUnitInactiveSec" not in timer


def test_official_outcomes_refresh_is_separate_from_heavy_reconciliation() -> None:
    refresh = unit("weather-pair-settlement-refresh-shadow.timer")
    refresh_service = unit("weather-pair-settlement-refresh-shadow.service")
    settlement = unit("weather-degree-transition-settlement-shadow.timer")
    service = unit("weather-degree-transition-settlement-shadow.service")

    assert "OnCalendar=*-*-* *:41:00" in refresh
    assert "--control-manifest /opt/weather-hunt/new-chat/config/screenshot_control_official_closeouts.json" in refresh_service
    assert "/opt/weather-hunt/new-chat/config/screenshot_control_official_closeouts.json" in refresh_service
    assert "OnCalendar=*-*-* 03/6:19:00" in settlement
    assert "pair_market_settlement_cache.json" in service
    assert "/run/weather-degree-transition/settlement.lock" in service
    assert "MemoryMax=512M" in service


def test_light_cohort_reconciliation_is_read_only_and_frequent() -> None:
    service = unit(
        "weather-degree-transition-reconciliation-shadow.service"
    )
    timer = unit(
        "weather-degree-transition-reconciliation-shadow.timer"
    )

    assert "audit_degree_transition_cohort.py" in service
    assert "build_degree_transition_reconciliation.py" in service
    assert "degree_transition_accounting_shadow_v7/report.json" in service
    assert service.count("ConditionPathExists=") == 3
    assert "ReadOnlyPaths=/opt/weather-hunt/new-chat/work" in service
    assert (
        "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/"
        "degree_transition_fee_v9"
    ) in service
    assert "PrivateNetwork=true" in service
    assert "OnCalendar=*-*-* *:13,43:00" in timer
