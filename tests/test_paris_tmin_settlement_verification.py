from __future__ import annotations

from legacy.project_paris_tmin_settlement_verification import (
    build_paris_tmin_settlement_rows,
    build_settlement_verdict,
)


def test_settlement_rows_match_closed_winning_bucket() -> None:
    archive_rows = [
        {"market_date": "2026-04-23", "tmin_c": "6.0", "tmin_bucket": "6"},
        {"market_date": "2026-04-24", "tmin_c": "7.0", "tmin_bucket": "7"},
    ]
    events = [
        {
            "eventDate": "2026-04-23",
            "slug": "lowest-temperature-in-paris-on-april-23-2026",
            "closed": True,
            "resolutionSource": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
            "markets": [
                {"groupItemTitle": "5°C", "slug": "5c", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                {"groupItemTitle": "6°C", "slug": "6c", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        },
        {
            "eventDate": "2026-04-24",
            "slug": "lowest-temperature-in-paris-on-april-24-2026",
            "closed": True,
            "resolutionSource": "https://www.wunderground.com/history/daily/fr/bonneuil-en-france/LFPB",
            "markets": [
                {"groupItemTitle": "7°C", "slug": "7c", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
            ],
        },
    ]

    rows = build_paris_tmin_settlement_rows(archive_rows, events)

    assert rows[0]["market_bucket_won"] == "6"
    assert rows[0]["match"] == "yes"
    assert rows[1]["market_bucket_won"] == "7"
    assert rows[1]["match"] == "yes"


def test_open_event_does_not_count_as_confirmed_even_if_bucket_is_observed() -> None:
    archive_rows = [{"market_date": "2026-04-26", "tmin_c": "6.0", "tmin_bucket": "6"}]
    events = [
        {
            "eventDate": "2026-04-26",
            "slug": "lowest-temperature-in-paris-on-april-26-2026",
            "closed": False,
            "markets": [
                {"groupItemTitle": "6°C", "slug": "6c", "outcomes": '["Yes", "No"]', "outcomePrices": '["0.943", "0.057"]'},
            ],
        }
    ]

    rows = build_paris_tmin_settlement_rows(archive_rows, events)
    verdict = build_settlement_verdict(rows)

    assert rows[0]["status"] == "open_or_pending"
    assert rows[0]["match"] == ""
    assert verdict["status"] == "PENDING"
    assert verdict["closed_count"] == 0


def test_three_matching_closed_markets_are_still_pending_gate() -> None:
    rows = [
        {"event_closed": True, "market_bucket_won": "5", "match": "yes", "wu_final": "not_visible_in_gamma", "delta": ""},
        {"event_closed": True, "market_bucket_won": "6", "match": "yes", "wu_final": "not_visible_in_gamma", "delta": ""},
        {"event_closed": True, "market_bucket_won": "7", "match": "yes", "wu_final": "not_visible_in_gamma", "delta": ""},
    ]

    verdict = build_settlement_verdict(rows)

    assert verdict["status"] == "PENDING"
    assert verdict["closed_count"] == 3
    assert verdict["matched_count"] == 3


def test_seven_matching_closed_markets_confirm_bucket_level_gate() -> None:
    rows = [
        {"event_closed": True, "market_bucket_won": str(idx), "match": "yes", "wu_final": "not_visible_in_gamma", "delta": ""}
        for idx in range(3, 10)
    ]

    verdict = build_settlement_verdict(rows)

    assert verdict["status"] == "CONFIRMED"
    assert verdict["closed_count"] == 7
    assert verdict["matched_count"] == 7


def test_mismatch_forces_corrected_status() -> None:
    rows = [
        {"event_closed": True, "market_bucket_won": "5", "match": "no", "wu_final": "not_visible_in_gamma", "delta": ""},
    ]

    verdict = build_settlement_verdict(rows)

    assert verdict["status"] == "CORRECTED"
    assert verdict["mismatch_count"] == 1
