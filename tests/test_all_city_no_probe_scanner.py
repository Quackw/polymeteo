from __future__ import annotations

import asyncio

from scripts.all_city_no_probe_scanner import build_candidates


def test_all_city_no_probe_scanner_blocks_sub_tick_no_prices() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "best_no_ask": 0.003,
            "event_url": "https://polymarket.com/event/test",
            "yes_token_id": "yes",
            "no_token_id": "no",
        }

    rows = asyncio.run(
        build_candidates(
            preview_rows=[
                {
                    "city": "Seoul",
                    "contract_label": "21",
                    "edge_pct": "-0.81",
                    "icao": "RKSI",
                }
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert len(rows) == 1
    assert rows[0]["scanner_live_eligible"] is False
    assert rows[0]["scanner_block_reason"] == "no_price_below_tick:0.003<0.010"
    assert rows[0]["opportunity_timing"] == "missed_repricing_too_late"
    assert rows[0]["learning_bucket"] == "missed_repricing"


def test_all_city_no_probe_scanner_allows_buyable_controlled_no() -> None:
    async def fake_quote_fetcher(**_kwargs):
        return {
            "best_no_ask": 0.04,
            "event_url": "https://polymarket.com/event/test",
            "yes_token_id": "yes",
            "no_token_id": "no",
        }

    rows = asyncio.run(
        build_candidates(
            preview_rows=[
                {
                    "city": "Shanghai",
                    "contract_label": "27",
                    "edge_pct": "-81.7",
                    "icao": "ZSPD",
                }
            ],
            quote_fetcher=fake_quote_fetcher,
        )
    )

    assert len(rows) == 1
    assert rows[0]["scanner_live_eligible"] is True
    assert rows[0]["scanner_block_reason"] == ""
    assert rows[0]["opportunity_timing"] == "tradable_now"
