from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path

from legacy.project_paris_tmin_evidence_refresh import (
    fetch_missing_clob_histories,
    paris_tmin_slug,
    refresh_paris_tmin_evidence,
)


def test_paris_tmin_slug_matches_polymarket_format() -> None:
    assert paris_tmin_slug(date(2026, 4, 26)) == "lowest-temperature-in-paris-on-april-26-2026"


def test_fetch_missing_clob_histories_writes_yes_token_history() -> None:
    event = {
        "eventDate": "2026-04-26",
        "closed": True,
        "markets": [
            {
                "slug": "lowest-temperature-in-paris-on-april-26-2026-6c",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["yes-token", "no-token"]',
                "gameStartTime": "2026-04-25 22:00:00+00",
                "closedTime": "2026-04-27 00:22:22+00",
            }
        ],
    }
    seen_urls = []

    def fake_fetcher(url: str) -> str:
        seen_urls.append(url)
        return json.dumps({"history": [{"t": 1777154420, "p": 0.345}]})

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        result = fetch_missing_clob_histories(root, [event], fetcher=fake_fetcher)
        output = root / "data/night_markets/paris/raw/clob_price_history/2026-04-26_lowest-temperature-in-paris-on-april-26-2026-6c_yes.json"

        assert result["written"] == 1
        assert output.exists()
        assert "market=yes-token" in seen_urls[0]


def test_refresh_keeps_trading_pilot_until_both_gates_pass() -> None:
    event = {
        "eventDate": "2026-04-26",
        "slug": "lowest-temperature-in-paris-on-april-26-2026",
        "closed": True,
        "resolutionSource": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
        "markets": [
            {
                "groupItemTitle": "6°C",
                "slug": "lowest-temperature-in-paris-on-april-26-2026-6c",
                "outcomes": '["Yes", "No"]',
                "outcomePrices": '["1", "0"]',
                "clobTokenIds": '["yes-token", "no-token"]',
                "gameStartTime": "2026-04-25 22:00:00+00",
                "closedTime": "2026-04-27 00:22:22+00",
            }
        ],
    }

    def fake_fetcher(url: str) -> str:
        if "gamma-api.polymarket.com" in url:
            return json.dumps([event])
        return json.dumps({"history": [{"t": 1777154420, "p": 0.345}]})

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / "reports/analysis/paris_tmin_archive.csv"
        archive.parent.mkdir(parents=True)
        archive.write_text("market_date,tmin_c,tmin_bucket,night_type,temp_start_utc_c\n2026-04-26,6.0,6,Clear Radiative Night,13.0\n", encoding="utf-8")

        result = refresh_paris_tmin_evidence(root, dates=[date(2026, 4, 26)], fetcher=fake_fetcher)

        assert result["matched_count"] == 1
        assert result["clob_usable_dates"] == 1
        assert result["readiness"] == "trading-pilot"
