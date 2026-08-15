from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path


WORK = Path(__file__).resolve().parents[1] / "work"
sys.path.insert(0, str(WORK))

import build_weatherbuck as weatherbuck  # noqa: E402


def test_early_exit_api_does_not_turn_an_open_mark_into_a_closed_result() -> None:
    open_case = {"status": "OPEN", "dynamic_mark_pnl_usd": 1.25}
    exited_case = {"status": "DYNAMICALLY_CLOSED", "dynamic_mark_pnl_usd": 1.25}

    assert weatherbuck.early_exit_pnl(open_case) is None
    assert weatherbuck.early_exit_pnl(exited_case) == 1.25
    assert weatherbuck.closed_paper_pnl(exited_case) == 1.25


def test_cumulative_summary_keeps_legacy_early_exit_fields_for_dependents() -> None:
    state = {
        "cases": {
            "test": {
                "date": "2026-07-29",
                "status": "DYNAMICALLY_CLOSED",
                "dynamic_mark_pnl_usd": 1.25,
                "legs": [],
            }
        }
    }

    summary = weatherbuck.cumulative_summary(state)

    assert summary["early_exit_cases"] == 1
    assert summary["closed_paper_cases"] == 1
    assert summary["closed_paper_pnl_usd"] == 1.25
import refresh_pair_market_settlements as settlement_refresh  # noqa: E402
from settlement_guard import settlement_time_gate  # noqa: E402


def test_duplicate_passport_prefers_closed_official_row(tmp_path: Path) -> None:
    passports = {
        "rows": [
            {
                "station": "LTFM",
                "audit_status": "closed",
                "official_source_status": "confirmed",
                "source_lag_official_max_c": 31.0,
                "official_provider": "Wunderground",
            },
            {
                "station": "LTFM",
                "audit_status": "yellow",
                "official_source_status": "confirmed",
                "source_lag_official_max_c": 17.0,
                "official_provider": "Wunderground",
            },
        ]
    }
    (tmp_path / "weather_city_passports_2026-07-24.json").write_text(
        json.dumps(passports),
        encoding="utf-8",
    )
    state = {
        "cases": {
            "LTFM|2026-07-24": {
                "station": "LTFM",
                "date": "2026-07-24",
                "entry_total_cost_usd": 1.05,
                "legs": [
                    {
                        "shares": 4.0,
                        "interval_low_c": 30.5,
                        "interval_high_c": 31.5,
                        "status": "OPEN",
                    }
                ],
            }
        }
    }

    weatherbuck.apply_settlements(
        state,
        tmp_path,
        now=datetime(2026, 7, 25, 12, tzinfo=timezone.utc),
    )

    case = state["cases"]["LTFM|2026-07-24"]
    assert case["settlement_status"] == "SETTLED"
    assert case["settlement_truth_c"] == 31.0
    assert case["dynamic_settlement_pnl_usd"] == 2.95


def test_hong_kong_legacy_vhhh_case_settles_only_from_hko_final_max(tmp_path: Path) -> None:
    passports = {
        "rows": [
            {
                "station": "VHHH",
                "audit_status": "closed",
                "official_source_status": "confirmed",
                "source_lag_official_max_c": 33.0,
                "official_provider": "VHHH nearby aviation reference",
            },
            {
                "station": "HKO",
                "audit_status": "closed",
                "official_source_status": "confirmed",
                "source_lag_official_max_c": 34.0,
                "official_provider": "HKO Daily Extract",
            },
        ]
    }
    (tmp_path / "weather_city_passports_2026-07-25.json").write_text(
        json.dumps(passports),
        encoding="utf-8",
    )
    state = {
        "cases": {
            "VHHH|2026-07-25": {
                "station": "VHHH",
                "city": "Hong Kong",
                "date": "2026-07-25",
                "entry_total_cost_usd": 1.0,
                "latest_physical_pass_source_check": {
                    "observation_source_station": "VHHH",
                    "snapshot_observed_max_c": 33.0,
                },
                "legs": [{
                    "shares": 5.0,
                    "interval_low_c": 33.5,
                    "interval_high_c": 34.5,
                    "status": "OPEN",
                }],
            }
        }
    }

    weatherbuck.apply_settlements(
        state,
        tmp_path,
        now=datetime(2026, 7, 26, 12, tzinfo=timezone.utc),
    )

    case = state["cases"]["VHHH|2026-07-25"]
    assert case["settlement_source_station"] == "HKO"
    assert case["settlement_truth_c"] == 34.0
    assert case["settlement_source"] == "HKO Daily Extract"
    assert case["latest_physical_pass_source_check"]["snapshot_observed_max_c"] == 33.0


def test_cumulative_summary_includes_cases_outside_current_window() -> None:
    state = {
        "research_started_at_utc": "2026-07-23T00:00:00+00:00",
        "cases": {
            "old": {
                "date": "2026-07-23",
                "city": "Old",
                "entry_cash_usd": 1.0,
                "legs": [{}],
                "settlement_status": "SETTLED",
                "dynamic_settlement_pnl_usd": 2.0,
                "hold_settlement_pnl_usd": 3.0,
            },
            "current": {
                "date": "2026-07-25",
                "city": "Current",
                "entry_cash_usd": 1.0,
                "legs": [{}],
            },
        },
    }

    summary = weatherbuck.cumulative_summary(state)

    assert summary["cases"] == 2
    assert summary["settled_cases"] == 1
    assert summary["wins"] == 1
    assert summary["dynamic_pnl_usd"] == 2.0
    assert summary["by_date"]["2026-07-23"]["settled_cases"] == 1


def test_resolved_market_tokens_settle_without_weather_passport(tmp_path: Path) -> None:
    event_url = "https://polymarket.com/event/test-weather-market"
    token_id = "123"
    (tmp_path / "pair_market_settlement_cache.json").write_text(
        json.dumps(
            {
                "test-weather-market": {
                    "resolution_status": "resolved",
                    "closed_time": "2026-07-24T23:00:00+00:00",
                    "token_settlements": {token_id: 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    state = {
        "cases": {
            "UNKNOWN|2026-07-24": {
                "station": "UNKNOWN",
                "date": "2026-07-24",
                "event_url": event_url,
                "entry_total_cost_usd": 1.05,
                "legs": [{"token_id": token_id, "shares": 4.0, "status": "OPEN"}],
            }
        }
    }

    weatherbuck.apply_settlements(
        state,
        tmp_path,
        now=datetime(2026, 7, 25, 12, tzinfo=timezone.utc),
    )

    case = state["cases"]["UNKNOWN|2026-07-24"]
    assert case["settlement_status"] == "SETTLED"
    assert case["settlement_evidence"] == "polymarket_resolved_token_outcomes"
    assert case["dynamic_settlement_pnl_usd"] == 2.95


def test_settlement_refresh_includes_weatherbuck_events(tmp_path: Path) -> None:
    (tmp_path / "weatherbuck_state.json").write_text(
        json.dumps(
            {
                "cases": {
                    "case": {
                        "date": "2026-07-24",
                        "event_url": "https://polymarket.com/event/weatherbuck-case",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 25, tzinfo=timezone.utc).date(),
    )

    assert "weatherbuck-case" in slugs


def test_settlement_refresh_includes_active_weather_reprice_strategy_lab_events(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "weather_reprice_strategy_lab_v1"
    state_dir.mkdir()
    amsterdam = "highest-temperature-in-amsterdam-on-august-13-2026"
    hong_kong = "highest-temperature-in-hong-kong-on-august-14-2026"
    mismatched = "highest-temperature-in-amsterdam-on-august-12-2026"
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active_positions": {
                    "amsterdam-hold": {
                        "local_date": "2026-08-13",
                        "event_slug": amsterdam,
                        "token_id": "amsterdam-yes-33",
                    },
                    "amsterdam-tp25-alternative": {
                        "local_date": "2026-08-13",
                        "event_slug": amsterdam,
                        "token_id": "amsterdam-yes-33",
                    },
                    "hong-kong": {
                        "local_date": "2026-08-14",
                        "event_slug": hong_kong,
                        "token_id": "hong-kong-yes-32",
                    },
                    "date-mismatch": {
                        "local_date": "2026-08-13",
                        "event_slug": mismatched,
                        "token_id": "must-not-expand-refresh-surface",
                    },
                },
                "closed_positions": {
                    "closed": {
                        "local_date": "2026-08-12",
                        "event_slug": "closed-event-must-not-fetch",
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 8, 15, tzinfo=timezone.utc).date(),
    )

    assert slugs == {amsterdam, hong_kong}


def test_settlement_refresh_includes_explicit_past_control_event(tmp_path: Path) -> None:
    manifest = tmp_path / "controls.json"
    manifest.write_text(json.dumps({"requests": [
        {
            "market_date": "2026-07-31",
            "event_slug": "highest-temperature-in-hong-kong-on-july-31-2026",
        },
        {
            "market_date": "2026-08-07",
            "event_slug": "future-event-must-not-fetch",
        },
        {
            "market_date": "2026-07-31",
            "event_slug": "https://invalid/event",
        },
    ]}), encoding="utf-8")

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 8, 6, tzinfo=timezone.utc).date(),
        control_manifest=manifest,
    )

    assert slugs == {
        "highest-temperature-in-hong-kong-on-july-31-2026"
    }


def test_settlement_refresh_includes_same_utc_day_airport_position(tmp_path: Path) -> None:
    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps({
            "active_positions": {
                "ZGGG|2026-08-06": {
                    "settlement_station": "ZGGG",
                    "market_date": "2026-08-06",
                    "token_id": "guangzhou-no-37",
                }
            },
            "closed_positions": {},
        }),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 8, 6, 19, tzinfo=timezone.utc).date(),
    )

    assert "highest-temperature-in-guangzhou-on-august-6-2026" in slugs
    readiness = settlement_refresh.airport_transition_settlement_readiness(tmp_path)
    assert readiness["active_positions"] == 1
    assert readiness["discoverable_positions"] == 1
    assert readiness["exact_identity_positions"] == 0
    assert readiness["status"] == "NO_EVIDENCE"
    assert readiness["ready"] is False
    assert readiness["observation_collection_blocked"] is False
    assert readiness["no_evidence_positions"] == [
        "ZGGG|2026-08-06:exact_token_membership_not_yet_proven"
    ]


def test_airport_settlement_readiness_proves_exact_token_slug_and_date(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    slug = "highest-temperature-in-guangzhou-on-august-6-2026"
    (state_dir / "state.json").write_text(
        json.dumps({
            "active_positions": {
                "ZGGG|2026-08-06": {
                    "settlement_station": "ZGGG",
                    "market_date": "2026-08-06",
                    "token_id": "guangzhou-no-37",
                    "event_slug": slug,
                }
            },
        }),
        encoding="utf-8",
    )
    (tmp_path / settlement_refresh.CACHE_NAME).write_text(
        json.dumps({slug: {
            "event_slug": slug,
            "resolution_status": "open_or_unconfirmed",
            "event_token_ids": ["guangzhou-yes-37", "guangzhou-no-37"],
            "market_token_ids": [{
                "market_slug": f"{slug}-37c",
                "token_ids": ["guangzhou-yes-37", "guangzhou-no-37"],
            }],
        }}),
        encoding="utf-8",
    )

    readiness = settlement_refresh.airport_transition_settlement_readiness(
        tmp_path,
    )

    assert readiness["status"] == "PROVEN"
    assert readiness["ready"] is True
    assert readiness["exact_identity_positions"] == 1
    assert readiness["exact_identity_position_keys"] == ["ZGGG|2026-08-06"]
    assert readiness["missing_positions"] == []


def test_airport_settlement_readiness_rejects_wrong_token_on_same_slug(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    slug = "highest-temperature-in-guangzhou-on-august-6-2026"
    (state_dir / "state.json").write_text(
        json.dumps({
            "active_positions": {
                "ZGGG|2026-08-06": {
                    "settlement_station": "ZGGG",
                    "market_date": "2026-08-06",
                    "token_id": "wrong-active-token",
                    "event_slug": slug,
                }
            },
        }),
        encoding="utf-8",
    )
    (tmp_path / settlement_refresh.CACHE_NAME).write_text(
        json.dumps({slug: {
            "event_slug": slug,
            "resolution_status": "open_or_unconfirmed",
            "event_token_ids": ["guangzhou-yes-37", "guangzhou-no-37"],
        }}),
        encoding="utf-8",
    )

    readiness = settlement_refresh.airport_transition_settlement_readiness(
        tmp_path,
    )

    assert readiness["status"] == "BROKEN"
    assert readiness["ready"] is False
    assert readiness["observation_collection_blocked"] is False
    assert readiness["broken_positions"] == [
        "ZGGG|2026-08-06:active_token_not_in_fetched_event"
    ]


def test_airport_settlement_readiness_rejects_state_key_identity_mismatch(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps({
            "active_positions": {
                "HKO|2026-08-06": {
                    "settlement_station": "HKO",
                    "market_date": "2026-08-07",
                    "token_id": "hong-kong-token",
                },
                "ZGGG|2026-08-06": {
                    "settlement_station": "ZGSZ",
                    "market_date": "2026-08-06",
                    "token_id": "shenzhen-token",
                },
            },
        }),
        encoding="utf-8",
    )

    readiness = settlement_refresh.airport_transition_settlement_readiness(
        tmp_path,
    )

    assert readiness["status"] == "BROKEN"
    assert readiness["ready"] is False
    assert readiness["exact_identity_positions"] == 0
    assert readiness["broken_positions"] == [
        "HKO|2026-08-06:state_key_market_date_mismatch",
        "ZGGG|2026-08-06:state_key_settlement_station_mismatch",
    ]


def test_refresh_proves_active_token_identity_in_the_same_fetch_cycle(
    tmp_path: Path, monkeypatch,
) -> None:
    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    slug = "highest-temperature-in-guangzhou-on-august-6-2026"
    (state_dir / "state.json").write_text(
        json.dumps({
            "active_positions": {
                "ZGGG|2026-08-06": {
                    "settlement_station": "ZGGG",
                    "market_date": "2026-08-06",
                    "token_id": "guangzhou-no-37",
                    "event_slug": slug,
                }
            },
        }),
        encoding="utf-8",
    )

    def fake_fetch(event_slug: str) -> dict:
        assert event_slug == slug
        return {
            "settlement_schema_version": 2,
            "resolution_status": "open_or_unconfirmed",
            "checked_at_utc": "2026-08-06T19:00:00+00:00",
            "event_slug": slug,
            "event_token_ids": ["guangzhou-yes-37", "guangzhou-no-37"],
            "market_token_ids": [{
                "market_slug": f"{slug}-37c",
                "token_ids": ["guangzhou-yes-37", "guangzhou-no-37"],
            }],
            "token_settlements": {},
            "winning_yes_markets": [],
        }

    monkeypatch.setattr(settlement_refresh, "fetch", fake_fetch)

    summary = settlement_refresh.refresh(tmp_path, max_fetch=1)

    identity = summary["airport_transition_shadow_v1"]
    assert identity["status"] == "PROVEN"
    assert identity["exact_identity_positions"] == 1
    assert identity["ready"] is True
    cached = json.loads(
        (tmp_path / settlement_refresh.CACHE_NAME).read_text(encoding="utf-8")
    )[slug]
    assert cached["event_token_ids"] == [
        "guangzhou-yes-37", "guangzhou-no-37",
    ]


def test_gamma_fetch_records_winning_yes_market(monkeypatch) -> None:
    event_slug = "highest-temperature-in-hong-kong-on-july-31-2026"
    payload = [{"slug": event_slug, "markets": [{
        "slug": "highest-temperature-in-hong-kong-on-july-31-2026-27c",
        "question": "Will the highest temperature be 27°C?",
        "groupItemTitle": "27°C",
        "closed": True,
        "umaResolutionStatus": "resolved",
        "closedTime": "2026-08-03T07:22:41Z",
        "outcomes": json.dumps(["Yes", "No"]),
        "outcomePrices": json.dumps(["1", "0"]),
        "clobTokenIds": json.dumps(["yes-27", "no-27"]),
    }]}]

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(payload).encode("utf-8")

    monkeypatch.setattr(
        settlement_refresh.urllib.request, "urlopen", lambda *_a, **_kw: Response()
    )

    row = settlement_refresh.fetch(
        event_slug
    )

    assert row["resolution_status"] == "resolved"
    assert row["settlement_schema_version"] == 2
    assert row["token_settlements"] == {"yes-27": 1.0, "no-27": 0.0}
    assert row["event_token_ids"] == ["no-27", "yes-27"]
    assert row["market_token_ids"] == [{
        "market_slug": "highest-temperature-in-hong-kong-on-july-31-2026-27c",
        "label": "27°C",
        "token_ids": ["yes-27", "no-27"],
    }]
    assert row["winning_yes_markets"] == [{
        "market_slug": "highest-temperature-in-hong-kong-on-july-31-2026-27c",
        "label": "27°C",
        "question": "Will the highest temperature be 27°C?",
        "yes_token_id": "yes-27",
        "closed_time": "2026-08-03T07:22:41Z",
    }]


def test_gamma_fetch_rejects_wrong_event_slug_and_empty_roster(
    tmp_path: Path, monkeypatch,
) -> None:
    requested = "highest-temperature-in-hong-kong-on-july-31-2026"
    payload_holder = {"value": [{
        "slug": "highest-temperature-in-hong-kong-on-july-30-2026",
        "markets": [{
            "slug": "wrong-event-27c",
            "closed": True,
            "umaResolutionStatus": "resolved",
            "clobTokenIds": json.dumps(["yes-27", "no-27"]),
            "outcomePrices": json.dumps(["1", "0"]),
        }],
    }]}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps(payload_holder["value"]).encode("utf-8")

    monkeypatch.setattr(
        settlement_refresh.urllib.request,
        "urlopen",
        lambda *_a, **_kw: Response(),
    )

    wrong_slug = settlement_refresh.fetch(requested)
    assert wrong_slug["resolution_status"] == "event_slug_mismatch"
    assert wrong_slug["requested_event_slug"] == requested
    assert wrong_slug["event_slug"] == (
        "highest-temperature-in-hong-kong-on-july-30-2026"
    )
    assert wrong_slug["event_token_ids"] == []

    state_dir = tmp_path / "airport_degree_transition_shadow_v1"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(json.dumps({
        "active_positions": {
            "HKO|2026-07-31": {
                "settlement_station": "HKO",
                "market_date": "2026-07-31",
                "token_id": "yes-27",
                "event_slug": requested,
            },
        },
    }), encoding="utf-8")
    (tmp_path / settlement_refresh.CACHE_NAME).write_text(
        json.dumps({requested: wrong_slug}),
        encoding="utf-8",
    )
    assert settlement_refresh.airport_transition_settlement_readiness(
        tmp_path,
    )["status"] == "BROKEN"

    payload_holder["value"] = [{"slug": requested, "markets": []}]
    empty_roster = settlement_refresh.fetch(requested)
    assert empty_roster["resolution_status"] == "event_roster_unavailable"
    assert empty_roster["event_slug"] == requested
    assert empty_roster["token_settlements"] == {}
    assert empty_roster["event_token_ids"] == []
    assert empty_roster["market_token_ids"] == []
    (tmp_path / settlement_refresh.CACHE_NAME).write_text(
        json.dumps({requested: empty_roster}),
        encoding="utf-8",
    )
    assert settlement_refresh.airport_transition_settlement_readiness(
        tmp_path,
    )["status"] == "NO_EVIDENCE"


def test_refresh_enriches_legacy_resolved_control_once(
    tmp_path: Path, monkeypatch,
) -> None:
    slug = "highest-temperature-in-hong-kong-on-july-31-2026"
    manifest = tmp_path / "controls.json"
    manifest.write_text(json.dumps({"requests": [{
        "market_date": "2026-07-31",
        "event_slug": slug,
    }]}), encoding="utf-8")
    cache = tmp_path / settlement_refresh.CACHE_NAME
    cache.write_text(json.dumps({slug: {
        "resolution_status": "resolved",
        "token_settlements": {"yes-27": 1.0},
    }}), encoding="utf-8")
    calls: list[str] = []

    def fake_fetch(event_slug: str):
        calls.append(event_slug)
        return {
            "settlement_schema_version": 2,
            "resolution_status": "resolved",
            "winning_yes_markets": [{"label": "27°C"}],
            "token_settlements": {"yes-27": 1.0},
        }

    monkeypatch.setattr(settlement_refresh, "fetch", fake_fetch)

    first = settlement_refresh.refresh(
        tmp_path, max_fetch=50, control_manifest=manifest,
    )
    second = settlement_refresh.refresh(
        tmp_path, max_fetch=50, control_manifest=manifest,
    )

    assert calls == [slug]
    assert first["fetched_this_run"] == 1
    assert second["fetched_this_run"] == 0
    enriched = json.loads(cache.read_text(encoding="utf-8"))[slug]
    assert enriched["winning_yes_markets"] == [{"label": "27°C"}]


def test_settlement_refresh_includes_compact_executor_events(tmp_path: Path) -> None:
    (tmp_path / "compact_portfolio_execution_shadow_state.json").write_text(
        json.dumps(
            {
                "orders": [
                    {
                        "market_date": "2026-07-24",
                        "event_slug": "temperature-in-ankara-on-july-24",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 25, tzinfo=timezone.utc).date(),
    )

    assert "temperature-in-ankara-on-july-24" in slugs


def test_settlement_refresh_includes_degree_transition_event(tmp_path: Path) -> None:
    state_dir = tmp_path / "degree_transition_fee_v4"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {},
                "awaiting_settlement": {
                    "case": {
                        "market_date": "2026-07-24",
                        "token_id": "yes-helsinki",
                        "event_slug": (
                            "highest-temperature-in-helsinki-on-july-24"
                        ),
                    }
                },
                "closed": {},
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 25, tzinfo=timezone.utc).date(),
    )

    assert "highest-temperature-in-helsinki-on-july-24" in slugs


def test_settlement_refresh_prioritizes_current_v9_cohort(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v9"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {},
                "awaiting_settlement": {
                    "case": {
                        "market_date": "2026-07-30",
                        "token_id": "yes-paris",
                        "event_slug": (
                            "highest-temperature-in-paris-on-july-30-2026"
                        ),
                    }
                },
                "closed": {},
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 31, tzinfo=timezone.utc).date(),
    )

    assert (
        "highest-temperature-in-paris-on-july-30-2026"
        in slugs
    )


def test_settlement_readiness_proves_completed_v9_position_is_discoverable(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v9"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {
                    "paris": {
                        "market_date": "2026-07-30",
                        "token_id": "yes-paris",
                        "event_slug": (
                            "highest-temperature-in-paris-on-july-30-2026"
                        ),
                    },
                    "tomorrow": {
                        "market_date": "2026-07-31",
                        "token_id": "not-eligible-yet",
                    },
                },
                "awaiting_settlement": {},
                "closed": {},
            }
        ),
        encoding="utf-8",
    )

    readiness = settlement_refresh.cohort_settlement_readiness(
        tmp_path,
        datetime(2026, 7, 31, tzinfo=timezone.utc).date(),
    )

    assert readiness == {
        "cohort_dir": "degree_transition_fee_v9",
        "positions_considered": 2,
        "eligible_positions": 1,
        "not_yet_eligible_positions": 1,
        "discoverable_positions": 1,
        "invalid_market_date_positions": [],
        "missing_positions": [],
        "ready": True,
    }


def test_settlement_readiness_names_unrecoverable_v9_position(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v9"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {},
                "awaiting_settlement": {
                    "unknown": {
                        "market_date": "2026-07-30",
                        "token_id": "unknown-token",
                    }
                },
                "closed": {},
            }
        ),
        encoding="utf-8",
    )

    readiness = settlement_refresh.cohort_settlement_readiness(
        tmp_path,
        datetime(2026, 7, 31, tzinfo=timezone.utc).date(),
    )

    assert readiness["ready"] is False
    assert readiness["missing_positions"] == [
        "awaiting_settlement:unknown"
    ]


def test_settlement_readiness_reports_invalid_market_date(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v9"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {
                    "broken": {
                        "market_date": "not-a-date",
                        "token_id": "broken-token",
                    }
                },
                "awaiting_settlement": {},
                "closed": {},
            }
        ),
        encoding="utf-8",
    )

    readiness = settlement_refresh.cohort_settlement_readiness(
        tmp_path,
        datetime(2026, 7, 31, tzinfo=timezone.utc).date(),
    )

    assert readiness["ready"] is False
    assert readiness["positions_considered"] == 1
    assert readiness["invalid_market_date_positions"] == ["active:broken"]


def test_settlement_refresh_health_names_current_v9_cohort(
    tmp_path: Path,
) -> None:
    summary = settlement_refresh.refresh(tmp_path, max_fetch=0)

    assert summary["degree_transition_v9"] == {
        "cohort_dir": "degree_transition_fee_v9",
        "positions_considered": 0,
        "eligible_positions": 0,
        "not_yet_eligible_positions": 0,
        "discoverable_positions": 0,
        "invalid_market_date_positions": [],
        "missing_positions": [],
        "ready": True,
    }
    assert "degree_transition_v8" not in summary
    assert summary["airport_transition_shadow_v1"] == {
        "state_path": "airport_degree_transition_shadow_v1/state.json",
        "active_positions": 0,
        "discoverable_positions": 0,
        "exact_identity_positions": 0,
        "exact_identity_position_keys": [],
        "missing_positions": [],
        "no_evidence_positions": [],
        "broken_positions": [],
        "status": "PROVEN",
        "reason": "all_active_tokens_match_fetched_event_slug_and_date",
        "ready": True,
        "observation_collection_blocked": False,
    }


def test_settlement_refresh_recovers_legacy_transition_slug_by_token(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v4"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {},
                "awaiting_settlement": {
                    "case": {
                        "market_date": "2026-07-24",
                        "token_id": "legacy-token",
                    }
                },
                "closed": {},
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "prefilter_signals.jsonl").write_text(
        json.dumps(
            {
                "token_id": "legacy-token",
                "event_slug": "legacy-helsinki-july-24",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 25, tzinfo=timezone.utc).date(),
    )

    assert "legacy-helsinki-july-24" in slugs


def test_settlement_refresh_recovers_transition_slug_from_outcome_cache(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v4"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {
                    "case": {
                        "market_date": "2026-07-24",
                        "token_id": "known-resolved-token",
                    }
                },
                "awaiting_settlement": {},
                "closed": {},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "pair_market_settlement_cache.json").write_text(
        json.dumps(
            {
                "known-event": {
                    "resolution_status": "resolved",
                    "token_settlements": {"known-resolved-token": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 25, tzinfo=timezone.utc).date(),
    )

    assert "known-event" in slugs
    identity = json.loads(
        (
            state_dir / "settlement_identity_cache.json"
        ).read_text(encoding="utf-8")
    )
    assert identity["known-resolved-token"] == "known-event"


def test_settlement_refresh_builds_untrusted_legacy_city_date_candidate(
    tmp_path: Path,
) -> None:
    state_dir = tmp_path / "degree_transition_fee_v4"
    state_dir.mkdir()
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "active": {
                    "case": {
                        "city": "Munich 🇩🇪",
                        "market_date": "2026-07-27",
                        "token_id": "legacy-munich-token",
                    }
                },
                "awaiting_settlement": {},
                "closed": {},
            }
        ),
        encoding="utf-8",
    )
    archive = state_dir / "census_archive"
    archive.mkdir()
    (archive / "large.jsonl").write_text("{not-json}\n", encoding="utf-8")

    slugs = settlement_refresh.candidate_slugs(
        tmp_path,
        datetime(2026, 7, 30, tzinfo=timezone.utc).date(),
    )

    assert slugs == {
        "highest-temperature-in-munich-on-july-27-2026"
    }
    # The address is only a candidate.  Identity is persisted later only when
    # the official event contains the exact position token.
    assert not (state_dir / "settlement_identity_cache.json").exists()


def test_settlement_timezones_cover_istanbul_and_moscow() -> None:
    now = datetime(2026, 7, 25, 12, tzinfo=timezone.utc)

    for station in ("LTFM", "UUWW"):
        gate = settlement_time_gate(station, "2026-07-24", now=now)
        assert gate["allowed"] is True
        assert gate["reason"] == "local_day_complete"
