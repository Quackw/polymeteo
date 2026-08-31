from pathlib import Path

from core import runtime_memory_guard


def test_memory_guard_trims_and_records_release(tmp_path: Path) -> None:
    readings = iter(
        [
            {"VmRSS": 2600.0, "RssAnon": 2580.0, "VmSwap": 500.0},
            {"VmRSS": 900.0, "RssAnon": 880.0, "VmSwap": 100.0},
        ]
    )
    latest = tmp_path / "memory.json"

    result = runtime_memory_guard.maintain_runtime_memory(
        enabled=True,
        reason="test",
        latest_path=latest,
        min_interval_sec=0,
        recycle_rss_mib=2200,
        process_started_monotonic=0,
        status_reader=lambda: next(readings),
        collector=lambda: 17,
        trimmer=lambda: True,
        monotonic=lambda: 600,
    )

    assert result["status"] == "ok"
    assert result["rss_released_mib"] == 1700.0
    assert result["gc_collected"] == 17
    assert result["allocator_trimmed"] is True
    assert result["recycle_required"] is False
    assert '"rss_after_mib": 900.0' in latest.read_text(encoding="utf-8")


def test_memory_guard_requests_recycle_only_after_trim_and_minimum_uptime() -> None:
    readings = iter([{"VmRSS": 2500.0}, {"VmRSS": 2300.0}])

    result = runtime_memory_guard.maintain_runtime_memory(
        enabled=True,
        reason="test",
        min_interval_sec=0,
        recycle_rss_mib=2200,
        process_started_monotonic=0,
        recycle_min_uptime_sec=300,
        status_reader=lambda: next(readings),
        collector=lambda: 0,
        trimmer=lambda: False,
        monotonic=lambda: 600,
    )

    assert result["status"] == "recycle_required"
    assert result["recycle_required"] is True


def test_memory_guard_is_noop_when_disabled() -> None:
    assert runtime_memory_guard.maintain_runtime_memory(
        enabled=False,
        reason="test",
    ) == {"status": "disabled", "recycle_required": False}


def test_server174_unit_enables_allocator_maintenance_without_trading() -> None:
    root = Path(__file__).resolve().parents[1]
    unit = (root / "deploy/systemd/polymeteo-executor-174.service").read_text(
        encoding="utf-8"
    )

    assert "Environment=MALLOC_ARENA_MAX=2" in unit
    assert "Environment=MALLOC_TRIM_THRESHOLD_=131072" in unit
    assert "Environment=POLYMETEO_MEMORY_MAINTENANCE_ENABLED=true" in unit
    assert "Environment=POLYMETEO_MEMORY_RECYCLE_RSS_MIB=2200" in unit
    assert "Environment=POLYMETEO_COLLECTOR_ONLY=true" in unit
    assert "Environment=POLYMETEO_DISABLE_STRATEGY_SURFACES=true" in unit
    assert "Environment=POLYMETEO_HIDE_CITY_LIST=true" in unit
    assert "Environment=POLYMETEO_LIVE_TRADING_ENABLED=false" in unit
    assert "Environment=POLYMETEO_AUTO_BOT_ENABLED=false" in unit
    assert "Environment=POLYMETEO_TELEGRAM_OUTBOUND_ENABLED=false" in unit
