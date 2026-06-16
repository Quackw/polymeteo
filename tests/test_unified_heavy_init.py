from __future__ import annotations

import polymeteo_unified as pm


def test_init_heavy_data_staggers_heavy_steps(monkeypatch) -> None:
    calls: list[str] = []
    sleeps: list[float] = []

    monkeypatch.setattr(pm, "get_env", lambda key, default=None: "1.5" if key == "POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC" else default)
    monkeypatch.setattr(pm, "load_all_models", lambda: calls.append("models"))
    monkeypatch.setattr(pm, "load_all_forecasts", lambda: calls.append("forecasts"))
    monkeypatch.setattr(pm, "load_all_satellite_radiation", lambda: calls.append("satellite"))
    monkeypatch.setattr(pm, "fetch_all_live_odds", lambda: calls.append("odds"))
    monkeypatch.setattr(pm, "fetch_all_pws", lambda: calls.append("pws"))
    monkeypatch.setattr(pm.time, "sleep", lambda sec: sleeps.append(sec))

    pm.init_heavy_data()

    assert calls == ["models", "forecasts", "satellite", "odds", "pws"]
    assert sleeps == [1.5, 1.5, 1.5, 1.5]


def test_init_heavy_data_allows_zero_delay(monkeypatch) -> None:
    sleeps: list[float] = []

    monkeypatch.setattr(pm, "get_env", lambda key, default=None: "0" if key == "POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC" else default)
    monkeypatch.setattr(pm, "load_all_models", lambda: None)
    monkeypatch.setattr(pm, "load_all_forecasts", lambda: None)
    monkeypatch.setattr(pm, "load_all_satellite_radiation", lambda: None)
    monkeypatch.setattr(pm, "fetch_all_live_odds", lambda: None)
    monkeypatch.setattr(pm, "fetch_all_pws", lambda: None)
    monkeypatch.setattr(pm.time, "sleep", lambda sec: sleeps.append(sec))

    pm.init_heavy_data()

    assert sleeps == []


def test_hot_market_max_extra_passes_defaults_to_one_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._hot_market_max_extra_passes() == 1


def test_hot_market_max_extra_passes_defaults_to_two_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._hot_market_max_extra_passes() == 2


def test_hot_market_max_extra_passes_allows_env_override(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: "0" if key == "POLYMETEO_HOT_MARKET_MAX_EXTRA_PASSES" else default)

    assert pm._hot_market_max_extra_passes() == 0


def test_trade_feed_heartbeat_interval_defaults_to_180_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._trade_feed_heartbeat_interval_sec() == 180


def test_trade_feed_heartbeat_interval_defaults_to_120_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._trade_feed_heartbeat_interval_sec() == 120


def test_trade_feed_heartbeat_interval_allows_env_override(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: "240" if key == "POLYMETEO_TRADE_FEED_HEARTBEAT_SEC" else default)

    assert pm._trade_feed_heartbeat_interval_sec() == 240


def test_trade_feed_refresh_every_cities_defaults_to_8_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._trade_feed_refresh_every_cities_default() == 8


def test_trade_feed_refresh_every_cities_defaults_to_6_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._trade_feed_refresh_every_cities_default() == 6


def test_trade_feed_refresh_every_sec_defaults_to_180_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._trade_feed_refresh_every_sec_default() == 180


def test_trade_feed_refresh_every_sec_defaults_to_120_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._trade_feed_refresh_every_sec_default() == 120
