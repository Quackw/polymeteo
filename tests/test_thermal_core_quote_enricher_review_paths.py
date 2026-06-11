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


def test_quote_enricher_keeps_yes_shadow_only() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.02,
            "best_no_ask": 0.98,
        }

    rows = asyncio.run(
        enrich_candidates(
            [base_candidate(side="YES", thermal_core_label="fast_warm_breakout")],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is False
    assert rows[0]["thermal_core_review_reason"] == "yes_fast_warm_touch_warm_rate_low:0.000"


def test_quote_enricher_marks_fast_warm_touch_exit_reviewable() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.08,
            "best_no_ask": 0.92,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    side="YES",
                    thermal_core_label="fast_warm_breakout",
                    thermal_core_warm_rate_60m_c_h=3.4,
                    current_market_bucket=23,
                    bucket_c=24,
                    thermal_core_class="fast_warm",
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_fast_warm_touch_exit_review"
    assert rows[0]["scanner_live_eligible"] is False


def test_quote_enricher_marks_confirmed_bucket_lag_reviewable() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.24,
            "best_no_ask": 0.76,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    side="YES",
                    thermal_core_label="confirmed_bucket_lag",
                    bucket_c=20,
                    actual_market_bucket=20,
                    current_market_bucket=20,
                    thermal_core_upper_neighbor_yes_probability=0.36,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_confirmed_bucket_lag_review"
    assert rows[0]["fresh_price"] == 0.24


def test_quote_enricher_marks_confirmed_bucket_lag_from_below_reviewable() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.18,
            "best_no_ask": 0.82,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    side="YES",
                    thermal_core_label="confirmed_bucket_lag",
                    bucket_c=20,
                    actual_market_bucket=20,
                    current_market_bucket=20,
                    thermal_core_lower_neighbor_yes_probability=0.92,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_confirmed_bucket_lag_review"
    assert rows[0]["fresh_price"] == 0.18


def test_quote_enricher_marks_yes_ladder_hot_reviewable() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.24,
            "best_no_ask": 0.76,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    side="YES",
                    thermal_core_label="yes_ladder_hot",
                    bucket_c=20,
                    actual_market_bucket=20,
                    current_market_bucket=20,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_yes_ladder_hot_review"
    assert rows[0]["fresh_price"] == 0.24


def test_runtime_live_odds_quote_matches_range_bucket(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [
                    {
                        "icao": "KLAX",
                        "updated_at_utc": "2026-05-21T12:01:00+00:00",
                        "live_odds": {"72-73°F": 0.42, "≥74": 0.47},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    quote = runtime_live_odds_quote(
        base_candidate(icao="KLAX", bucket_c=72.0),
        runtime_path=runtime_path,
    )

    assert quote is not None
    assert quote["status"] == "runtime_live_odds"
    assert quote["best_yes_ask"] == 0.42
    assert quote["best_no_ask"] == 0.58


def test_runtime_live_odds_quote_matches_or_higher_bucket(tmp_path) -> None:
    runtime_path = tmp_path / "polytrade_signals.json"
    runtime_path.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-05-21T12:00:00+00:00",
                "cities": [{"icao": "KAUS", "live_odds": {"88°F or higher": 0.18}}],
            }
        ),
        encoding="utf-8",
    )

    quote = runtime_live_odds_quote(
        base_candidate(icao="KAUS", bucket_c=89.0),
        runtime_path=runtime_path,
    )

    assert quote is not None
    assert quote["best_yes_ask"] == 0.18
    assert quote["best_no_ask"] == 0.82


def test_quote_enricher_marks_market_repriced_before_review() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-token",
            "no_token_id": "no-token",
            "best_yes_ask": 0.99,
            "best_no_ask": 0.01,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    side="YES",
                    thermal_core_label="printed_bucket_market_lag",
                    bucket_c=30,
                    actual_market_bucket=30,
                    current_market_bucket=30,
                    candidate_side_price=0.24,
                    price=0.24,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is False
    assert "market_repriced_before_review:0.240->0.990" in rows[0]["thermal_core_review_reason"]
    assert rows[0]["candidate_side_price"] == 0.24


def test_quote_enricher_blocks_far_upper_no_when_adjacent_shape_conflicts(tmp_path) -> None:
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    hub_cache_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 19,
                        "price": 0.96,
                        "yes_price": 0.96,
                        "no_price": 0.04,
                        "yes_token_id": "yes-19",
                        "no_token_id": "no-19",
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 20,
                        "price": 0.18,
                        "yes_price": 0.18,
                        "no_price": 0.82,
                        "yes_token_id": "yes-20",
                        "no_token_id": "no-20",
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 26,
                        "price": 0.99,
                        "yes_price": 0.99,
                        "no_price": 0.01,
                        "yes_token_id": "yes-26",
                        "no_token_id": "no-26",
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "NO",
                        "bucket_c": 26,
                        "price": 0.01,
                        "yes_price": 0.99,
                        "no_price": 0.01,
                        "yes_token_id": "yes-26",
                        "no_token_id": "no-26",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-26",
            "no_token_id": "no-26",
            "best_yes_ask": 0.99,
            "best_no_ask": 0.01,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="LTFM",
                    city="Istanbul",
                    local_date="2026-05-29",
                    bucket_c=26,
                    actual_market_bucket=19,
                    candidate_side_price=0.01,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
            connection_quote_cache_json=hub_cache_path,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is False
    assert rows[0]["thermal_core_review_reason"].startswith("upper_no_market_shape_conflict:")
    assert rows[0]["market_shape_actual_yes"] == 0.96
    assert rows[0]["market_shape_target_yes"] == 0.99


def test_quote_enricher_allows_upper_no_when_adjacent_shape_is_clean(tmp_path) -> None:
    hub_cache_path = tmp_path / "hub_quote_cache.json"
    hub_cache_path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 19,
                        "price": 0.97,
                        "yes_price": 0.97,
                        "no_price": 0.03,
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 20,
                        "price": 0.02,
                        "yes_price": 0.02,
                        "no_price": 0.98,
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "YES",
                        "bucket_c": 26,
                        "price": 0.01,
                        "yes_price": 0.01,
                        "no_price": 0.99,
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-29",
                        "side": "NO",
                        "bucket_c": 26,
                        "price": 0.01,
                        "yes_price": 0.01,
                        "no_price": 0.99,
                        "yes_token_id": "yes-26",
                        "no_token_id": "no-26",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    async def fake_quote_fetcher(**_kwargs):
        return {
            "ok": True,
            "status": "ok",
            "yes_token_id": "yes-26",
            "no_token_id": "no-26",
            "best_yes_ask": 0.01,
            "best_no_ask": 0.08,
        }

    rows = asyncio.run(
        enrich_candidates(
            [
                base_candidate(
                    icao="LTFM",
                    city="Istanbul",
                    local_date="2026-05-29",
                    bucket_c=26,
                    actual_market_bucket=19,
                    candidate_side_price=0.08,
                )
            ],
            quote_fetcher=fake_quote_fetcher,
            connection_quote_cache_json=hub_cache_path,
        )
    )

    assert rows[0]["thermal_core_review_eligible"] is True
    assert rows[0]["thermal_core_review_reason"] == "fresh_post_peak_upper_no_review"
    assert rows[0]["market_shape_blocker"] is None


def test_live_review_ranks_reviewable_no_but_keeps_live_disabled() -> None:
    row = base_candidate(
        thermal_core_review_eligible=True,
        fresh_price=0.07,
        yes_token_id="yes-token",
        no_token_id="no-token",
    )

    review = build_review_rows([row])

    assert review[0]["thermal_core_live_review_verdict"] == "operator_review"
    assert review[0]["scanner_live_eligible"] is False
    assert review[0]["scanner_block_reason"] == "awaiting_operator_live_promotion"


def test_live_review_turns_fast_warm_into_touch_exit_review_not_live() -> None:
    row = base_candidate(
        side="YES",
        thermal_core_label="fast_warm_breakout",
        thermal_core_review_eligible=True,
        thermal_core_review_reason="fresh_fast_warm_touch_exit_review",
        fresh_price=0.08,
        yes_token_id="yes-token",
        no_token_id="no-token",
    )

    review = build_review_rows([row])

    assert review[0]["thermal_core_live_review_verdict"] == "touch_exit_review"
    assert review[0]["scanner_live_eligible"] is False
    assert review[0]["scanner_block_reason"] == "awaiting_touch_exit_executor"
    assert review[0]["fast_warm_touch_exit_rule"]["never_hold_to_settlement"] is True


def test_live_review_turns_confirmed_bucket_lag_into_strict_review() -> None:
    row = base_candidate(
        side="YES",
        thermal_core_label="confirmed_bucket_lag",
        thermal_core_review_eligible=True,
        thermal_core_review_reason="fresh_confirmed_bucket_lag_review",
        fresh_price=0.24,
        yes_token_id="yes-token",
        no_token_id="no-token",
    )

    review = build_review_rows([row])

    assert review[0]["thermal_core_live_review_verdict"] == "confirmed_lag_review"
    assert review[0]["scanner_live_eligible"] is False
    assert review[0]["scanner_block_reason"] == "printed bucket lag: review for strict live corridor"


def test_live_review_turns_yes_ladder_hot_into_exit_proof_review() -> None:
    row = base_candidate(
        side="YES",
        thermal_core_label="yes_ladder_hot",
        thermal_core_review_eligible=True,
        thermal_core_review_reason="fresh_yes_ladder_hot_review",
        fresh_price=0.24,
        yes_token_id="yes-token",
        no_token_id="no-token",
    )

    review = build_review_rows([row])

    assert review[0]["thermal_core_live_review_verdict"] == "yes_ladder_hot_review"
    assert review[0]["scanner_live_eligible"] is False
    assert review[0]["scanner_block_reason"] == "awaiting_yes_ladder_exit_proof"
    assert review[0]["yes_ladder_hot_exit_rule"]["never_auto_live_before_exit_proof"] is True


def test_live_review_keeps_pre_peak_stall_no_as_shadow_review() -> None:
    row = base_candidate(
        thermal_core_label="pre_peak_stall_upper_NO",
        thermal_core_review_eligible=True,
        thermal_core_review_reason="fresh_pre_peak_stall_upper_no_shadow_review",
        fresh_price=0.28,
        yes_token_id="yes-token",
        no_token_id="no-token",
    )

    review = build_review_rows([row])

    assert review[0]["thermal_core_live_review_verdict"] == "pre_peak_stall_review"
    assert review[0]["scanner_live_eligible"] is False
