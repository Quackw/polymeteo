from __future__ import annotations

from scripts.build_seoul_rounding_drilldown import classify_row


def test_seoul_rounding_drilldown_keeps_mixed_one_degree_gap_blocked() -> None:
    rows = []
    for delta in (-1, 1):
        for _ in range(10):
            classification, verdict, _explanation = classify_row(
                {
                    "date_key_status": "row_date_matches_slug",
                    "previous_day_matches": "false",
                    "next_day_matches": "false",
                    "observation_count": "48",
                }
            )
            rows.append(
                {
                    "verdict": verdict,
                    "classification": classification,
                    "delta_market_minus_iem": delta,
                    "date_key_status": "row_date_matches_slug",
                }
            )

    assert len(rows) == 20
    assert {row["verdict"] for row in rows} == {"hard_source_block"}
    assert {row["delta_market_minus_iem"] for row in rows} == {-1, 1}
    assert all(row["date_key_status"] == "row_date_matches_slug" for row in rows)
