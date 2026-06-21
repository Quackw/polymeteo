from __future__ import annotations

import asyncio
import json

from scripts.thermal_core_live_review import build_review_rows
from scripts.thermal_core_quote_enricher import enrich_candidates, runtime_live_odds_quote


def base_candidate(**kwargs):
    row = {
        "icao": "LEMD",
        "city": "Madrid",
        "local_date": "2026-05-21",
        "bucket_c": 30.0,
        "side": "NO",
        "thermal_core_label": "post_peak_upper_NO",
        "priority_score": 90,
        "yes_probability": 0.9,
        "no_price": 0.1,
    }
    row.update(kwargs)
    return row


def test_quote_enricher_marks_fresh_post_peak_no_reviewable() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "event_url": "https://polymarket.com/event/test",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.93,
            "best_no_ask": 0.07,
            "source": "gamma+clob",
        }

    rows = asyncio.run(enrich_candidates([base_candidate()], quote_fetcher=fake_quote_fetcher))

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["scanner_live_eligible"] is False
    assert rows[0]["fresh_price"] == 0.07
    assert rows[0]["no_token_id"] == "no-token"


def test_quote_enricher_marks_pre_peak_stall_no_reviewable_shadow_path() -> None:
    captured = {}

    async def fake_quote_fetcher(**_kwargs):
        captured.update(_kwargs)
        return {
            "ok": True,
            "status": "ok",
            "event_url": "https://polymarket.com/event/test",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.72,
            "best_no_ask": 0.28,
            "source": "gamma+clob",
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="ZUUU",
                    city="Chengdu / Shuangliu",
                    thermal_core_label="pre_peak_stall_upper_NO",
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert captured["city_slug"] == "chengdu"
    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_pre_peak_stall_upper_no_shadow_review"
    assert rows[0]["fresh_price"] == 0.28


def test_runtime_fallback_preserves_topology_error_for_missing_tokens(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [{"icao": "KSEA", "live_odds": {"74°F": 0.99}}],
            }
        ),
        encoding="utf-8",
    )

    quote = runtime_live_odds_quote(
        base_candidate(icao="KSEA", bucket_c=74.0),
        runtime_path=runtime_path,
        fallback_error="target_strike_market_not_found",
    )

    assert quote is not None
    assert quote["topology_error"] == "target_strike_market_not_found"


def test_runtime_fallback_can_attach_tokens_from_current_topology(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [{"icao": "KSEA", "live_odds": {"66-67°F": 0.92}}],
            }
        ),
        encoding="utf-8",
    )
    topology_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KSEA",
                        "local_date": "2026-05-21",
                        "slug": "highest-temperature-in-seattle-on-may-21-2026",
                        "event_slug": "highest-temperature-in-seattle-on-may-21-2026",
                        "issues": [],
                        "child_markets": [
                            {
                                "label": "66-67°F",
                                "slug": "highest-temperature-in-seattle-on-may-21-2026-66-67f",
                                "condition_id": "condition-66-67",
                                "yes_token_id": "yes-66-67",
                                "no_token_id": "no-66-67",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    async def missing_quote_fetcher(**_kwargs):
        return {"ok": False, "status": "unavailable", "error": "target_strike_market_not_found"}

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="KSEA",
                    city="Seattle",
                    local_date="2026-05-21",
                    bucket_c=67,
                    side="NO",
                    thermal_core_label="post_peak_upper_NO",
                )
            ],
            quote_fetcher=missing_quote_fetcher,
            runtime_json=runtime_path,
            topology_json=topology_path,
        )
    )

    assert rows[0]["quote_status"] == "runtime_live_odds"
    assert rows[0]["token_bridge_status"] == "attached"
    assert rows[0]["yes_token_id"] == "yes-66-67"
    assert rows[0]["no_token_id"] == "no-66-67"
    assert rows[0]["condition_id"] == "condition-66-67"
    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_post_peak_upper_no_review"


def test_runtime_fallback_keeps_missing_token_reason_when_topology_fetch_failed(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [{"icao": "KSEA", "live_odds": {"74°F": 0.95}}],
            }
        ),
        encoding="utf-8",
    )
    topology_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KSEA",
                        "local_date": "2026-05-21",
                        "issues": ["fetch_failed"],
                        "child_markets": [],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    async def missing_quote_fetcher(**_kwargs):
        return {"ok": False, "status": "unavailable", "error": "target_strike_market_not_found"}

    rows = asyncio.run(
        enrich_candidates(
            [base_candidate(icao="KSEA", local_date="2026-05-21", bucket_c=74)],
            quote_fetcher=missing_quote_fetcher,
            runtime_json=runtime_path,
            topology_json=topology_path,
        )
    )

    assert rows[0]["token_bridge_status"] == "missing"
    assert rows[0]["token_bridge_error"] == "topology_fetch_failed"
    assert rows[0]["thermal_core_review_eligible"] is False
    assert rows[0]["thermal_core_review_reason"] == "missing_token_id:topology_fetch_failed"


def test_quote_enricher_attaches_tokens_from_connection_hub_cache(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    runtime_path.write_text(json.dumps({"cities": []}), encoding="utf-8")
    topology_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    hub_cache_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KSEA",
                        "local_date": "2026-05-21",
                        "side": "YES",
                        "bucket_c": 67,
                        "price": 0.12,
                        "yes_price": 0.12,
                        "no_price": 0.88,
                        "yes_token_id": "hub-yes-67",
                        "no_token_id": "hub-no-67",
                        "condition_id": "hub-cond-67",
                        "event_url": "https://polymarket.com/event/seattle",
                        "market_slug": "seattle-67f",
                    },
                    {
                        "icao": "KSEA",
                        "local_date": "2026-05-21",
                        "side": "NO",
                        "bucket_c": 67,
                        "price": 0.88,
                        "yes_price": 0.12,
                        "no_price": 0.88,
                        "yes_token_id": "hub-yes-67",
                        "no_token_id": "hub-no-67",
                        "condition_id": "hub-cond-67",
                        "event_url": "https://polymarket.com/event/seattle",
                        "market_slug": "seattle-67f",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    from scripts.thermal_core_quote_enricher import attach_topology_tokens

    quote = attach_topology_tokens(
        base_candidate(icao="KSEA", local_date="2026-05-21", bucket_c=67),
        {"ok": False, "status": "unavailable", "error": "target_strike_market_not_found"},
        topology_path=topology_path,
        connection_quote_cache_path=hub_cache_path,
    )

    assert quote["token_bridge_status"] == "attached"
    assert quote["token_bridge_source"] == "polymarket_connection_hub"
    assert quote["yes_token_id"] == "hub-yes-67"
    assert quote["no_token_id"] == "hub-no-67"


def test_quote_enricher_uses_connection_hub_price_before_runtime_fallback(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-28T04:00:00+00:00",
                "cities": [{"icao": "NZWN", "live_odds": {"15C": 1.0}}],
            }
        ),
        encoding="utf-8",
    )
    topology_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    hub_cache_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "NZWN",
                        "local_date": "2026-05-28",
                        "side": "YES",
                        "bucket_c": 14,
                        "price": 0.08,
                        "yes_price": 0.08,
                        "no_price": 0.92,
                        "yes_token_id": "hub-yes-14",
                        "no_token_id": "hub-no-14",
                        "condition_id": "hub-cond-14",
                        "event_url": "https://polymarket.com/event/wellington",
                        "market_slug": "wellington-14c",
                    },
                    {
                        "icao": "NZWN",
                        "local_date": "2026-05-28",
                        "side": "NO",
                        "bucket_c": 14,
                        "price": 0.92,
                        "yes_price": 0.08,
                        "no_price": 0.92,
                        "yes_token_id": "hub-yes-14",
                        "no_token_id": "hub-no-14",
                        "condition_id": "hub-cond-14",
                        "event_url": "https://polymarket.com/event/wellington",
                        "market_slug": "wellington-14c",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    async def missing_quote_fetcher(**_kwargs):
        return {"ok": False, "status": "unavailable", "error": "target_strike_market_not_found"}

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="NZWN",
                    city="Wellington",
                    local_date="2026-05-28",
                    bucket_c=14,
                    side="YES",
                    thermal_core_label="confirmed_bucket_lag",
                    actual_market_bucket=14,
                    current_market_bucket=14,
                    thermal_core_upper_neighbor_yes_probability=0.35,
                )
            ],
            quote_fetcher=missing_quote_fetcher,
            runtime_json=runtime_path,
            topology_json=topology_path,
            connection_quote_cache_json=hub_cache_path,
        )
    )

    assert rows[0]["quote_status"] == "connection_hub_quote_cache"
    assert rows[0]["fresh_price"] == 0.08
    assert rows[0]["yes_token_id"] == "hub-yes-14"
    assert rows[0]["thermal_core_review_reason"] == "fresh_confirmed_bucket_lag_review"


def test_quote_enricher_uses_connection_hub_cache_before_live_fetch(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    runtime_path.write_text(json.dumps({"cities": []}), encoding="utf-8")
    topology_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    hub_cache_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "NZWN",
                        "local_date": "2026-05-28",
                        "side": "YES",
                        "bucket_c": 14,
                        "price": 0.08,
                        "yes_price": 0.08,
                        "no_price": 0.92,
                        "yes_token_id": "hub-yes-14",
                        "no_token_id": "hub-no-14",
                        "condition_id": "hub-cond-14",
                        "event_url": "https://polymarket.com/event/wellington",
                        "market_slug": "wellington-14c",
                    },
                    {
                        "icao": "NZWN",
                        "local_date": "2026-05-28",
                        "side": "NO",
                        "bucket_c": 14,
                        "price": 0.92,
                        "yes_price": 0.08,
                        "no_price": 0.92,
                        "yes_token_id": "hub-yes-14",
                        "no_token_id": "hub-no-14",
                        "condition_id": "hub-cond-14",
                        "event_url": "https://polymarket.com/event/wellington",
                        "market_slug": "wellington-14c",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    async def live_fetch_should_not_run(**_kwargs):
        raise AssertionError("live fetch should not run when the connection hub cache has the quote")

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="NZWN",
                    city="Wellington",
                    local_date="2026-05-28",
                    bucket_c=14,
                    side="YES",
                    thermal_core_label="confirmed_bucket_lag",
                    actual_market_bucket=14,
                    current_market_bucket=14,
                    thermal_core_upper_neighbor_yes_probability=0.35,
                )
            ],
            quote_fetcher=live_fetch_should_not_run,
            runtime_json=runtime_path,
            topology_json=topology_path,
            connection_quote_cache_json=hub_cache_path,
        )
    )

    assert rows[0]["quote_status"] == "connection_hub_quote_cache"
    assert rows[0]["quote_source"] == "polymarket_connection_hub"
    assert rows[0]["fresh_price"] == 0.08
    assert rows[0]["thermal_core_review_reason"] == "fresh_confirmed_bucket_lag_review"


def test_quote_enricher_uses_runtime_live_odds_before_live_fetch(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [{"icao": "KSEA", "live_odds": {"66-67°F": 0.92}}],
            }
        ),
        encoding="utf-8",
    )
    topology_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "KSEA",
                        "local_date": "2026-05-21",
                        "event_slug": "highest-temperature-in-seattle-on-may-21-2026",
                        "issues": [],
                        "child_markets": [
                            {
                                "label": "66-67°F",
                                "condition_id": "condition-66-67",
                                "yes_token_id": "yes-66-67",
                                "no_token_id": "no-66-67",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    hub_cache_path.write_text(json.dumps({"rows": []}), encoding="utf-8")

    async def live_fetch_should_not_run(**_kwargs):
        raise AssertionError("live fetch should not run when runtime live odds have the quote")

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="KSEA",
                    city="Seattle",
                    local_date="2026-05-21",
                    bucket_c=67,
                    side="NO",
                    thermal_core_label="post_peak_upper_NO",
                )
            ],
            quote_fetcher=live_fetch_should_not_run,
            runtime_json=runtime_path,
            topology_json=topology_path,
            connection_quote_cache_json=hub_cache_path,
        )
    )

    assert rows[0]["quote_status"] == "runtime_live_odds"
    assert rows[0]["fresh_price"] == 0.08
    assert rows[0]["yes_token_id"] == "yes-66-67"
    assert rows[0]["thermal_core_review_reason"] == "fresh_post_peak_upper_no_review"


def test_quote_enricher_uses_connection_hub_report_when_cache_missing(tmp_path, monkeypatch) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    topology_path = tmp_path / "topology.json"
    missing_cache_path = tmp_path / "missing_cache.json"
    hub_report_path = tmp_path / "polymarket_connection_hub.json"
    runtime_path.write_text(json.dumps({"cities": []}), encoding="utf-8")
    topology_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    hub_report_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "EDDM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 30,
                        "price": 0.925,
                        "yes_price": 0.925,
                        "no_price": 0.075,
                        "yes_token_id": "report-yes-30",
                        "no_token_id": "report-no-30",
                        "condition_id": "report-cond-30",
                        "event_url": "https://polymarket.com/event/munich",
                        "market_slug": "munich-30c",
                    },
                    {
                        "icao": "EDDM",
                        "local_date": "2026-05-29",
                        "side": "NO",
                        "bucket_c": 30,
                        "price": 0.075,
                        "yes_price": 0.925,
                        "no_price": 0.075,
                        "yes_token_id": "report-yes-30",
                        "no_token_id": "report-no-30",
                        "condition_id": "report-cond-30",
                        "event_url": "https://polymarket.com/event/munich",
                        "market_slug": "munich-30c",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    import scripts.thermal_core_quote_enricher as enricher

    monkeypatch.setattr(enricher, "CONNECTION_HUB_REPORT_JSON", hub_report_path)

    async def missing_quote_fetcher(**_kwargs):
        return {"ok": False, "status": "unavailable", "error": "target_strike_market_not_found"}

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="EDDM",
                    city="Munich",
                    local_date="2026-05-29",
                    bucket_c=30,
                    side="NO",
                    thermal_core_label="post_peak_upper_NO",
                )
            ],
            quote_fetcher=missing_quote_fetcher,
            runtime_json=runtime_path,
            topology_json=topology_path,
            connection_quote_cache_json=missing_cache_path,
        )
    )

    assert rows[0]["quote_status"] == "connection_hub_quote_cache"
    assert rows[0]["token_bridge_status"] == "attached"
    assert rows[0]["fresh_price"] == 0.075
    assert rows[0]["no_token_id"] == "report-no-30"
    assert rows[0]["thermal_core_review_eligible"] is True
