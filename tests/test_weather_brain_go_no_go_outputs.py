from __future__ import annotations

from pathlib import Path

from scripts.weather_brain_go_no_go_outputs import render_markdown
from tests.weather_brain_go_no_go_control_board_fixtures import build, paper_row


def test_render_markdown_highlights_closeout_outside_money_lane(tmp_path: Path) -> None:
    row = paper_row(
        icao="RKSI",
        strategy="post_peak_upper_NO",
        outcome="paper_win",
        pnl=249.0,
    )
    row["side"] = "NO"
    row["local_date"] = "2026-06-08"

    payload = build(
        tmp_path,
        paper_rows=[row],
    )

    rendered = render_markdown(payload)

    assert "## Closeout Outside Money Lane" in rendered
    assert "excluded from the accepted money-lane counter" in rendered
    assert "- `RKSI` `post_peak_upper_NO` `2026-06-08` side=`NO` outcome=`paper_win` pnl=`249.0`" in rendered
    assert "- Money-lane excluded supported closed rows: **1**" in rendered
