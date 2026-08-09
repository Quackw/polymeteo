from __future__ import annotations

from datetime import datetime, timedelta, timezone

import polymeteo_unified as pm


def test_init_heavy_data_staggers_heavy_steps(monkeypatch) -> None:
    calls: list[str] = []
    sleeps: list[float] = []

    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: (
            "1.5"
            if key == "POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC"
            else "0"
            if key == "POLYMETEO_HEAVY_INIT_INITIAL_DELAY_SEC"
            else default
        ),
    )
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

    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: (
            "0" if key in {"POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC", "POLYMETEO_HEAVY_INIT_INITIAL_DELAY_SEC"} else default
        ),
    )
    monkeypatch.setattr(pm, "load_all_models", lambda: None)
    monkeypatch.setattr(pm, "load_all_forecasts", lambda: None)
    monkeypatch.setattr(pm, "load_all_satellite_radiation", lambda: None)
    monkeypatch.setattr(pm, "fetch_all_live_odds", lambda: None)
    monkeypatch.setattr(pm, "fetch_all_pws", lambda: None)
    monkeypatch.setattr(pm.time, "sleep", lambda sec: sleeps.append(sec))

    pm.init_heavy_data()

    assert sleeps == []


def test_heavy_init_initial_delay_defaults_to_30_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._heavy_init_initial_delay_sec() == 30


def test_heavy_init_initial_delay_defaults_to_zero_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._heavy_init_initial_delay_sec() == 0


def test_heavy_init_initial_delay_allows_env_override(monkeypatch) -> None:
    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: "12" if key == "POLYMETEO_HEAVY_INIT_INITIAL_DELAY_SEC" else default,
    )

    assert pm._heavy_init_initial_delay_sec() == 12


def test_init_heavy_data_applies_initial_delay_before_loading(monkeypatch) -> None:
    calls: list[str] = []
    sleeps: list[float] = []

    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: (
            "7"
            if key == "POLYMETEO_HEAVY_INIT_INITIAL_DELAY_SEC"
            else "0"
            if key == "POLYMETEO_HEAVY_INIT_STEP_DELAY_SEC"
            else default
        ),
    )
    monkeypatch.setattr(pm, "load_all_models", lambda: calls.append("models"))
    monkeypatch.setattr(pm, "load_all_forecasts", lambda: calls.append("forecasts"))
    monkeypatch.setattr(pm, "load_all_satellite_radiation", lambda: calls.append("satellite"))
    monkeypatch.setattr(pm, "fetch_all_live_odds", lambda: calls.append("odds"))
    monkeypatch.setattr(pm, "fetch_all_pws", lambda: calls.append("pws"))
    monkeypatch.setattr(pm.time, "sleep", lambda sec: sleeps.append(sec))

    pm.init_heavy_data()

    assert sleeps == [7]
    assert calls == ["models", "forecasts", "satellite", "odds", "pws"]


def test_heavy_refresh_defaults_off_for_collector(monkeypatch) -> None:
    monkeypatch.setattr(pm, "SERVER_SAFE_COLLECTOR_ONLY", True)
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)

    assert pm.heavy_refresh_enabled() is False


def test_heavy_refresh_defaults_on_outside_collector(monkeypatch) -> None:
    monkeypatch.setattr(pm, "SERVER_SAFE_COLLECTOR_ONLY", False)
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)

    assert pm.heavy_refresh_enabled() is True


def test_heavy_refresh_explicit_override_wins(monkeypatch) -> None:
    monkeypatch.setattr(pm, "SERVER_SAFE_COLLECTOR_ONLY", True)
    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: (
            "true" if key == "POLYMETEO_HEAVY_REFRESH_ENABLED" else default
        ),
    )

    assert pm.heavy_refresh_enabled() is True


def test_heavy_context_applies_only_proven_exact_station_rows(monkeypatch) -> None:
    monkeypatch.setattr(pm, "state", {"CYYZ": {}})
    payload = {
        "schema_version": "executor_heavy_weather_context_v1",
        "live_trading_allowed": False,
        "orders_allowed": False,
        "rows": {
            "CYYZ": {
                "station": "CYYZ",
                "status": "PROVEN",
                "decision_influence": False,
                "refreshed_at_utc": datetime.now(timezone.utc).isoformat(),
                "model_max_avg": 27.5,
                "forecast_full": {"temperature_2m": [27.5]},
            }
        },
    }

    result = pm.apply_heavy_weather_context(payload)

    assert result["status"] == "PROVEN"
    assert result["applied"] == ["CYYZ"]
    assert pm.state["CYYZ"]["model_max_avg"] == 27.5
    assert pm.state["CYYZ"]["forecast_full"] == {"temperature_2m": [27.5]}


def test_heavy_context_rejects_future_or_wrong_station_without_mutation(monkeypatch) -> None:
    monkeypatch.setattr(pm, "state", {"CYYZ": {"model_max_avg": 19.0}})
    future = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    payload = {
        "schema_version": "executor_heavy_weather_context_v1",
        "live_trading_allowed": False,
        "orders_allowed": False,
        "rows": {
            "CYYZ": {
                "station": "EDDM",
                "status": "PROVEN",
                "decision_influence": False,
                "refreshed_at_utc": future,
                "model_max_avg": 99.0,
            }
        },
    }

    result = pm.apply_heavy_weather_context(payload)

    assert result["status"] == "NO_EVIDENCE"
    assert result["applied"] == []
    assert pm.state["CYYZ"]["model_max_avg"] == 19.0


def test_heavy_context_rejects_unsafe_action_contract(monkeypatch) -> None:
    monkeypatch.setattr(pm, "state", {"CYYZ": {}})

    result = pm.apply_heavy_weather_context(
        {
            "schema_version": "executor_heavy_weather_context_v1",
            "live_trading_allowed": True,
            "orders_allowed": False,
            "rows": {},
        }
    )

    assert result == {
        "status": "NO_EVIDENCE",
        "reason": "unsafe_payload_contract",
        "applied": [],
    }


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


def test_trade_feed_heartbeat_initial_delay_defaults_to_45_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._trade_feed_heartbeat_initial_delay_sec() == 45


def test_trade_feed_heartbeat_initial_delay_defaults_to_20_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._trade_feed_heartbeat_initial_delay_sec() == 20


def test_trade_feed_heartbeat_initial_delay_allows_env_override(monkeypatch) -> None:
    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: "0" if key == "POLYMETEO_TRADE_FEED_HEARTBEAT_INITIAL_DELAY_SEC" else default,
    )

    assert pm._trade_feed_heartbeat_initial_delay_sec() == 0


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


def test_trade_feed_odds_tail_refresh_limit_defaults_to_one_on_single_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 1)

    assert pm._trade_feed_odds_tail_refresh_limit() == 1


def test_trade_feed_odds_tail_refresh_limit_defaults_to_two_on_multi_cpu(monkeypatch) -> None:
    monkeypatch.setattr(pm, "get_env", lambda key, default=None: default)
    monkeypatch.setattr(pm.os, "cpu_count", lambda: 4)

    assert pm._trade_feed_odds_tail_refresh_limit() == 2


def test_trade_feed_odds_tail_refresh_limit_allows_env_override(monkeypatch) -> None:
    monkeypatch.setattr(
        pm,
        "get_env",
        lambda key, default=None: "0" if key == "POLYMETEO_TRADE_FEED_ODDS_TAIL_REFRESH_LIMIT" else default,
    )

    assert pm._trade_feed_odds_tail_refresh_limit() == 0


def test_refresh_trade_feed_odds_tail_refreshes_oldest_due_rows(monkeypatch) -> None:
    now = pm.datetime(2026, 6, 16, 17, 0, tzinfo=pm.timezone.utc)
    refreshed: list[str] = []

    monkeypatch.setattr(pm, "_ordered_station_poll_icaos", lambda: ["KLAX", "KSEA", "RJTT"])
    monkeypatch.setattr(pm, "fetch_live_odds", lambda icao, force=False: refreshed.append(f"{icao}:{force}"))
    monkeypatch.setattr(
        pm,
        "state",
        {
            "KLAX": {
                "odds_status": "live_quotes",
                "live_odds": {"yes_70": 0.42},
                "odds_updated_at": now - pm.timedelta(minutes=10),
                "odds_last_checked_at": now - pm.timedelta(minutes=10),
            },
            "KSEA": {
                "odds_status": "live_quotes",
                "live_odds": {"no_68": 0.64},
                "odds_updated_at": now - pm.timedelta(hours=2),
                "odds_last_checked_at": now - pm.timedelta(hours=2),
            },
            "RJTT": {
                "odds_status": "cached_context_only",
                "live_odds": {},
                "odds_updated_at": None,
                "odds_last_checked_at": now - pm.timedelta(hours=3),
            },
        },
    )

    class FrozenDateTime(pm.datetime):
        @classmethod
        def now(cls, tz=None):
            return now if tz is not None else now.replace(tzinfo=None)

    monkeypatch.setattr(pm, "datetime", FrozenDateTime)

    result = pm._refresh_trade_feed_odds_tail(limit=2, max_age_sec=1800)

    assert result == ["RJTT", "KSEA"]
    assert refreshed == ["RJTT:True", "KSEA:True"]


def test_trade_feed_heartbeat_publisher_waits_before_first_export(monkeypatch) -> None:
    calls: list[str] = []
    sleeps: list[int] = []

    monkeypatch.setattr(pm, "_trade_feed_heartbeat_interval_sec", lambda: 120)
    monkeypatch.setattr(pm, "_trade_feed_heartbeat_initial_delay_sec", lambda: 45)
    monkeypatch.setattr(pm, "export_trade_feed", lambda *args, **kwargs: calls.append("export") or {})
    monkeypatch.setattr(pm, "sync_odds_source_from_trade_feed", lambda *args, **kwargs: calls.append("sync"))
    monkeypatch.setattr(pm, "build_minute_runtime_snapshot", lambda *args, **kwargs: {"ok": True})
    monkeypatch.setattr(pm, "publish_runtime_monitoring_snapshot", lambda *args, **kwargs: calls.append("publish"))
    monkeypatch.setattr(pm, "summarize_runtime_network_health", lambda: {"status": "ok", "degraded_lines": [], "snapshot": {}})
    monkeypatch.setattr(pm, "_refresh_trade_feed_odds_tail", lambda: calls.append("refresh"))
    monkeypatch.setattr(pm, "log_event_throttled", lambda *args, **kwargs: None)

    def fake_sleep(sec: int) -> None:
        sleeps.append(sec)
        if len(sleeps) >= 2:
            raise RuntimeError("stop loop")

    monkeypatch.setattr(pm.time, "sleep", fake_sleep)

    try:
        pm.trade_feed_heartbeat_publisher()
    except RuntimeError as exc:
        assert str(exc) == "stop loop"

    assert sleeps == [45, 120]
    assert calls == ["export", "sync", "publish", "refresh"]
