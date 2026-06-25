import json
from pathlib import Path

from scripts import weather_brain_observation_fate_board as board


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_observation_fate_board_splits_active_reclassified_and_closed(tmp_path: Path) -> None:
    current = tmp_path / "current.json"
    history = tmp_path / "history.json"
    write_json(
        current,
        {
            "generated_at_utc": "2026-06-25T12:00:00+00:00",
            "rows": [
                {
                    "paper_case_history_key": "A|2026-06-25|yes_ladder_hot|YES|72",
                    "paper_permission": "paper_observation_candidate",
                    "paper_outcome": "paper_pending_truth",
                    "paper_observation_reason": "paper_observation_yes_preheat_timing",
                    "diagnostic_blocker_class": "observation",
                },
                {
                    "paper_case_history_key": "B|2026-06-25|printed_bucket_market_lag_v2|YES|27",
                    "paper_permission": "paper_blocked_by_signal_state",
                    "paper_outcome": "paper_pending_truth",
                    "diagnostic_blocker_class": "timing",
                    "diagnostic_blocker_subclass": "timing_too_early_preheat:cancelled",
                },
                {
                    "paper_case_history_key": "C|2026-06-25|confirmed_bucket_lag|NO|20",
                    "paper_permission": "paper_blocked_after_fact_market_moved",
                    "paper_outcome": "paper_win",
                    "diagnostic_blocker_class": "timing",
                },
            ],
        },
    )
    write_json(
        history,
        {
            "rows": [
                {
                    "paper_case_history_key": "A|2026-06-25|yes_ladder_hot|YES|72",
                    "icao": "A",
                    "city": "Alpha",
                    "local_date": "2026-06-25",
                    "strategy": "yes_ladder_hot",
                    "side": "YES",
                    "strategy_bucket": 72,
                    "entry_price": 0.21,
                    "ever_observation_candidate": True,
                    "ever_closed": False,
                    "current_paper_permission": "paper_observation_candidate",
                    "current_paper_outcome": "paper_pending_truth",
                    "paper_permissions_seen_history": ["paper_observation_candidate"],
                },
                {
                    "paper_case_history_key": "B|2026-06-25|printed_bucket_market_lag_v2|YES|27",
                    "icao": "B",
                    "city": "Bravo",
                    "local_date": "2026-06-25",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "strategy_bucket": 27,
                    "entry_price": 0.12,
                    "ever_observation_candidate": True,
                    "ever_closed": False,
                    "current_paper_permission": "paper_observation_candidate",
                    "current_paper_outcome": "paper_pending_truth",
                    "paper_permissions_seen_history": ["paper_observation_candidate"],
                },
                {
                    "paper_case_history_key": "C|2026-06-25|confirmed_bucket_lag|NO|20",
                    "icao": "C",
                    "city": "Charlie",
                    "local_date": "2026-06-25",
                    "strategy": "confirmed_bucket_lag",
                    "side": "NO",
                    "strategy_bucket": 20,
                    "entry_price": 0.32,
                    "ever_observation_candidate": True,
                    "ever_closed": True,
                    "historical_paper_outcome": "paper_win",
                    "historical_paper_pnl_usd": 2.125,
                    "historical_truth_bucket": 19,
                    "current_paper_permission": "paper_observation_candidate",
                    "current_paper_outcome": "paper_win",
                    "paper_permissions_seen_history": ["paper_observation_candidate"],
                },
            ]
        },
    )

    payload = board.build_payload(current_json=current, history_json=history, generated_at_utc="2026-06-25T12:00:00+00:00")

    assert payload["summary"]["rows"] == 3
    assert payload["summary"]["active_observation_rows"] == 1
    assert payload["summary"]["reclassified_rows"] == 1
    assert payload["summary"]["closed_rows"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["summary"]["pnl_usd"] == 2.125
    by_key = {row["paper_case_history_key"]: row for row in payload["rows"]}
    assert by_key["A|2026-06-25|yes_ladder_hot|YES|72"]["fate_status"] == "active_observation_pending"
    assert by_key["B|2026-06-25|printed_bucket_market_lag_v2|YES|27"]["fate_status"] == "reclassified_signal_state"
    assert by_key["C|2026-06-25|confirmed_bucket_lag|NO|20"]["fate_status"] == "closed_win"


def test_observation_fate_board_includes_history_only_missing_current_snapshot(tmp_path: Path) -> None:
    current = tmp_path / "current.json"
    history = tmp_path / "history.json"
    write_json(current, {"rows": []})
    write_json(
        history,
        {
            "rows": [
                {
                    "paper_case_history_key": "D|2026-06-25|yes_ladder_hot|YES|70",
                    "icao": "D",
                    "strategy": "yes_ladder_hot",
                    "side": "YES",
                    "strategy_bucket": 70,
                    "ever_observation_candidate": True,
                    "ever_closed": False,
                    "current_paper_permission": "",
                    "current_paper_outcome": "paper_pending_truth",
                    "paper_permissions_seen_history": ["paper_observation_candidate"],
                }
            ]
        },
    )

    payload = board.build_payload(current_json=current, history_json=history, generated_at_utc="2026-06-25T12:00:00+00:00")

    assert payload["summary"]["rows"] == 1
    row = payload["rows"][0]
    assert row["fate_status"] == "missing_current_snapshot"
    assert row["truth_status"] == "pending_truth"
