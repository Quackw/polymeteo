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


def test_render_markdown_highlights_strict_review_unlocks_outside_money_lane() -> None:
    payload = {
        "generated_at_utc": "2026-06-20T15:07:02+00:00",
        "summary": {
            "stage": "collecting_supported_rows",
            "go_no_go_verdict": "wait_supported_rows",
            "next_action": "collect more paper-only strict-review rows",
            "counter_reconciliation_status": "closeout_exists_outside_money_lane_counter",
            "counter_reconciliation_interpretation": "Closeout exists outside the money-lane counter.",
            "counter_reconciliation_primary_reason": "strict_review_backlog_closed",
            "counter_reconciliation_primary_count": 1,
            "counter_reconciliation_outside_sources": {"strict_review_backlog_closed": 1},
            "counter_reconciliation": {"next_action": "inspect strict-review class"},
            "supported_closed_rows": 0,
            "strict_review_next_unlocks": [
                {
                    "class": "trial_money_lane_review_after_closeout",
                    "decision": "bootstrap_positive_collect_to_10",
                    "closed_rows": 1,
                    "pending_rows": 0,
                    "wins": 1,
                    "losses": 0,
                    "pnl_usd": 1999.0,
                    "win_rate": 1.0,
                    "rows_to_10": 9,
                    "rows_to_25": 24,
                    "rows_to_40": 39,
                    "next_action": "keep paper-only until 10/25/40 closed rows confirm the class",
                    "icaos": ["RKSI"],
                }
            ],
        },
        "rows": [],
    }

    rendered = render_markdown(payload)

    assert "## Strict-Review Closeout Outside Money Lane" in rendered
    assert "not accepted money-lane permission" in rendered
    assert (
        "- `trial_money_lane_review_after_closeout` decision=`bootstrap_positive_collect_to_10` "
        "closed=`1` pending=`0` wins/losses=`1/0` pnl=`1999.0` "
        "rows_to_10/25/40=`9/24/39` icaos=`['RKSI']`"
    ) in rendered
    assert "keep paper-only until 10/25/40 closed rows confirm the class" in rendered
