from __future__ import annotations

import json
import tempfile
from pathlib import Path

from legacy.project_paris_tmin_market_intelligence import (
    build_paris_tmin_market_bias_profile,
    build_paris_tmin_market_odds_history,
    find_paris_tmin_edge_patterns,
    render_trading_rules_v2,
)


def test_odds_history_uses_clob_price_before_market_close() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        history_dir = Path(tmp)
        (history_dir / "2026-04-01_6c_yes.json").write_text(
            json.dumps(
                {
                    "history": [
                        {"t": 1775084400, "p": 0.42},
                        {"t": 1775088000, "p": 0.62},
                        {"t": 1775091600, "p": 0.99},
                    ]
                }
            ),
            encoding="utf-8",
        )
        archive_rows = [
            {
                "market_date": "2026-04-01",
                "tmin_c": "6.0",
                "tmin_bucket": "6",
                "night_type": "Clear Radiative Night",
                "temp_start_utc_c": "13.0",
            }
        ]
        events = [
            {
                "eventDate": "2026-04-01",
                "slug": "lowest-temperature-in-paris-on-april-1-2026",
                "closed": True,
                "closedTime": "2026-04-02T00:00:00Z",
                "markets": [
                    {"groupItemTitle": "5°C", "slug": "5c", "outcomes": '["Yes", "No"]', "outcomePrices": '["0", "1"]'},
                    {"groupItemTitle": "6°C", "slug": "6c", "outcomes": '["Yes", "No"]', "outcomePrices": '["1", "0"]'},
                ],
            }
        ]

        rows = build_paris_tmin_market_odds_history(archive_rows, events, clob_history_dir=history_dir)

    winning = next(row for row in rows if row["bucket"] == "6")
    missing = next(row for row in rows if row["bucket"] == "5")
    assert winning["final_preclose_yes_price"] == "0.62"
    assert winning["odds_quality"] == "clob_final_before_close"
    assert winning["won"] == "yes"
    assert missing["usable_for_bias"] == "no"


def test_bias_profile_counts_daily_events_not_bucket_rows() -> None:
    rows = [
        {"date": "2026-04-01", "bucket": "6", "won": "yes", "usable_for_bias": "yes", "final_preclose_yes_price": "0.62", "night_type": "Clear Radiative Night"},
        {"date": "2026-04-01", "bucket": "5", "won": "no", "usable_for_bias": "yes", "final_preclose_yes_price": "0.12", "night_type": "Clear Radiative Night"},
        {"date": "2026-04-02", "bucket": "6", "won": "no", "usable_for_bias": "yes", "final_preclose_yes_price": "0.30", "night_type": "Clear Radiative Night"},
        {"date": "2026-04-02", "bucket": "5", "won": "yes", "usable_for_bias": "yes", "final_preclose_yes_price": "0.55", "night_type": "Clear Radiative Night"},
    ]

    profile = build_paris_tmin_market_bias_profile(rows)
    bucket_six = next(row for row in profile if row["group"] == "all" and row["bucket"] == "6")

    assert bucket_six["closed_daily_events_in_group"] == 2
    assert bucket_six["events_with_bucket"] == 2
    assert bucket_six["real_frequency"] == "0.5"
    assert bucket_six["status"] == "low_sample"


def test_edge_patterns_do_not_promote_before_repeat_gate() -> None:
    profile = [
        {
            "group": "night_type:Clear Radiative Night",
            "bucket": "5",
            "events_with_bucket": 3,
            "usable_preclose_odds_rows": 3,
            "edge_real_minus_implied": "-0.2",
        }
    ]

    assert find_paris_tmin_edge_patterns(profile) == []


def test_trading_rules_v2_blocks_low_sample_bias_sizing() -> None:
    odds_rows = [{"date": "2026-04-01"}, {"date": "2026-04-02"}, {"date": "2026-04-03"}]
    text = render_trading_rules_v2(odds_rows, [], [])

    assert "BIAS_RULES_BLOCKED_LOW_SAMPLE" in text
    assert "Do not size positions from the current three-day sample" in text
