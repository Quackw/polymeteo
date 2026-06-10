from __future__ import annotations

import csv
import tempfile
from pathlib import Path

from legacy.project_ankara_settlement_refresh import (
    bucket_contains_value,
    build_ankara_settlement_rows,
    build_ltac_daily_tmax,
    summarize_settlement_rows,
)


def test_bucket_contains_value_handles_exact_and_ranges() -> None:
    assert bucket_contains_value("7°C", 7.2)
    assert bucket_contains_value("10°C or higher", 12.1)
    assert bucket_contains_value("2°C or below", 1.8)
    assert not bucket_contains_value("7°C", 8.0)


def test_build_ltac_daily_tmax_uses_fixed_utc_plus_3_local_day() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ltac.csv"
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["station", "valid", "tmpf"])
            writer.writerow(["LTAC", "2026-02-22 22:20", "32.0"])
            writer.writerow(["LTAC", "2026-02-23 10:20", "44.6"])

        daily = build_ltac_daily_tmax(path)

    assert round(daily["2026-02-23"], 1) == 7.0


def test_build_ltac_daily_tmax_uses_supplemental_recent_archive() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        primary = root / "primary.csv"
        supplemental = root / "supplemental.csv"
        primary.write_text(
            "station,valid,tmpf\n"
            "LTAC,2026-04-16 00:20,50.0\n",
            encoding="utf-8",
        )
        supplemental.write_text(
            "station,valid,tmpf\n"
            "LTAC,2026-04-16 12:20,69.8\n"
            "LTAC,2026-04-17 12:20,71.6\n",
            encoding="utf-8",
        )

        daily = build_ltac_daily_tmax(primary, supplemental_paths=[supplemental])

    assert round(daily["2026-04-16"], 1) == 21.0
    assert round(daily["2026-04-17"], 1) == 22.0


def test_settlement_rows_confirm_ltac_bucket_match() -> None:
    events = [
        {
            "eventDate": "2026-02-23",
            "slug": "highest-temperature-in-ankara-on-february-23-2026",
            "closed": True,
            "resolutionSource": "https://www.wunderground.com/history/daily/tr/%C3%A7ubuk/LTAC",
            "markets": [
                {"groupItemTitle": "6°C", "slug": "6c", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "7°C", "slug": "7c", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        }
    ]

    rows = build_ankara_settlement_rows(events, {"2026-02-23": 7.0})

    assert rows[0]["resolution_note_station"] == "LTAC"
    assert rows[0]["market_bucket_won"] == "7"
    assert rows[0]["match"] == "yes"


def test_summary_requires_three_matches_for_pilot() -> None:
    rows = [
        {"market_bucket_won": "7", "local_archive_status": "found", "match": "yes", "resolution_note_station": "LTAC"},
        {"market_bucket_won": "8", "local_archive_status": "found", "match": "yes", "resolution_note_station": "LTAC"},
    ]

    assert summarize_settlement_rows(rows)["readiness"] == "paper-trading-ready"

    rows.append({"market_bucket_won": "9", "local_archive_status": "found", "match": "yes", "resolution_note_station": "LTAC"})
    assert summarize_settlement_rows(rows)["readiness"] == "trading-pilot"
