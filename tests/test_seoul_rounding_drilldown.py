from __future__ import annotations

from scripts.build_seoul_rounding_drilldown import build_rows


def test_seoul_rounding_drilldown_keeps_mixed_one_degree_gap_blocked() -> None:
    rows = build_rows()

    assert len(rows) == 20
    assert {row["verdict"] for row in rows} == {"hard_source_block"}
    assert {row["delta_market_minus_iem"] for row in rows} == {-1, 1}
    assert all(row["date_key_status"] == "row_date_matches_slug" for row in rows)
