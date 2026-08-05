from __future__ import annotations

import json

from work.build_city_learning_board import build
from work.flip_paper_contract import (
    archive_inactive_money_positions,
    compact_active_comparison_position,
    compact_money_position,
    archive_inactive_comparison_positions,
    empty_state,
    report,
)
from work.migrate_flip_comparison_archive import migrate
from work.run_flip_paper_shadow import learning_position_card, merged_learning_positions


def comparison(position_id: str, status: str, pnl: float = 0.0) -> dict:
    return {
        "position_id": position_id,
        "status": status,
        "hold": {"pnl_usd": pnl},
    }


def test_finished_comparisons_leave_hot_state_without_changing_report_totals() -> None:
    state = empty_state()
    state["comparison_positions"] = [
        comparison("open", "open"),
        comparison("won", "closed_official", 0.8),
        comparison("replaced", "closed_replaced", -0.2),
    ]

    archived = archive_inactive_comparison_positions(state)

    assert [row["position_id"] for row in archived] == ["won", "replaced"]
    assert [row["position_id"] for row in state["comparison_positions"]] == ["open"]
    summary = report(state, include_records=False)["summary"]
    assert summary["one_city_rule_comparisons"] == 3
    assert summary["one_city_rule_comparisons_officially_closed"] == 1
    assert summary["one_city_rule_comparison_hold_pnl_usd"] == 0.8


def test_finished_money_positions_leave_hot_state_without_changing_pnl() -> None:
    state = empty_state()
    state["positions"] = [
        {"position_id": "open", "status": "open"},
        {
            "position_id": "replaced", "status": "closed_replaced",
            "realized_pnl_usd": -0.2,
        },
        {
            "position_id": "won", "status": "closed_official",
            "realized_pnl_usd": 0.8,
        },
        {
            "position_id": "lost", "status": "closed_official",
            "realized_pnl_usd": -1.0,
        },
    ]

    before = report(state, include_records=False)["summary"]
    archived = archive_inactive_money_positions(state)
    after = report(state, include_records=False)["summary"]

    assert [row["position_id"] for row in archived] == ["replaced", "won", "lost"]
    assert [row["position_id"] for row in state["positions"]] == ["open"]
    for key in (
        "money_positions", "completed_replacements",
        "replacement_realized_pnl_usd", "officially_closed_positions",
        "officially_closed_positions_with_pnl", "official_realized_pnl_usd",
        "official_realized_pnl_without_largest_winner_usd",
        "largest_official_winner_usd",
    ):
        assert after[key] == before[key]


def test_learning_export_drops_quote_history_but_keeps_board_facts(tmp_path) -> None:
    position = {
        "position_id": "x",
        "city": "Seoul",
        "settlement_station": "RKSS",
        "market_date": "2026-08-03",
        "status": "closed_official",
        "weather_facts": {
            "fresh": True,
            "date_aligned": True,
            "temperature_phase": "falling",
            "cloud_cover_category": "FEW",
            "wind_speed_knots": 4,
        },
        "entry": {
            "executable": True,
            "book_evidence": {
                "best_bid": 0.2,
                "asks": [{"price": 0.3, "size": 100}] * 1000,
            },
        },
        "hold": {"pnl_usd": 0.5},
        "execution_timeline": [{
            "executable_exit": {
                "executable": True,
                "net_proceeds_usd": 1.2,
            },
            "bids": [{"price": 0.8, "size": 100}] * 1000,
        }],
    }
    card = learning_position_card(position)
    assert "execution_timeline" not in card
    assert "asks" not in card["entry"]["book_evidence"]
    state = tmp_path / "learning.json"
    state.write_text(json.dumps({"positions": [card]}), encoding="utf-8")
    payload = build(state, tmp_path / "outputs")
    assert payload["total"]["positions"] == 1
    assert payload["total"]["learning_ready"] == 1
    assert payload["total"]["visible_exit"] == 1


def test_learning_export_keeps_cold_history_and_updates_hot_cards(tmp_path) -> None:
    path = tmp_path / "learning.json"
    path.write_text(json.dumps({
        "positions": [
            {"position_id": "cold", "status": "closed_official"},
            {"position_id": "hot", "status": "open"},
        ]
    }), encoding="utf-8")
    merged = merged_learning_positions(path, [{
        "position_id": "hot",
        "city": "Seoul",
        "market_date": "2026-08-05",
        "status": "closed_official",
        "entry": {"executable": True, "book_evidence": {"best_bid": 0.4}},
    }])

    assert [row["position_id"] for row in merged] == ["cold", "hot"]
    assert merged[0]["status"] == "closed_official"
    assert merged[1]["status"] == "closed_official"


def test_low_memory_migration_is_recoverable_and_archives_every_finished_row(tmp_path) -> None:
    state_path = tmp_path / "state.json"
    backup = tmp_path / "state.before.json"
    archive_dir = tmp_path / "archive"
    original = {
        "active_exposures": {"Seoul|2026-08-03": "open"},
        "comparison_positions": [
            comparison("open", "open"),
            comparison("won", "closed_official", 0.7),
            comparison("lost", "closed_official", -0.4),
        ],
        "positions": [
            {"position_id": "money", "status": "open"},
            {
                "position_id": "closed", "status": "closed_official",
                "realized_pnl_usd": 0.4,
            },
        ],
        "events": [{"stage": "confirmed"}],
    }
    state_path.write_text(
        json.dumps(original, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    result = migrate(state_path, backup, archive_dir)

    assert result["archived"] == 2
    assert result["active_retained"] == 1
    assert json.loads(backup.read_text(encoding="utf-8")) == original
    migrated = json.loads(state_path.read_text(encoding="utf-8"))
    assert [row["position_id"] for row in migrated["positions"]] == ["money"]
    assert migrated["positions"][0]["runtime_compaction_contract"][
        "full_pre_compaction_evidence"
    ] == "flip_paper_position_evidence_archive/*.jsonl"
    assert migrated["events"] == original["events"]
    assert [row["position_id"] for row in migrated["comparison_positions"]] == ["open"]
    assert migrated["comparison_archive_totals"]["rows"] == 2
    batch = archive_dir / result["archive_batch"]
    archived = [json.loads(line) for line in batch.read_text(encoding="utf-8").splitlines()]
    assert [row["position_id"] for row in archived] == ["won", "lost"]
    active_evidence = (
        archive_dir / "active_evidence" / result["active_evidence_batch"]
    )
    assert json.loads(active_evidence.read_text(encoding="utf-8")) == original[
        "comparison_positions"
    ][0]
    position_evidence = (
        tmp_path / "flip_paper_position_evidence_archive"
        / result["position_evidence_batch"]
    )
    evidence_rows = [
        json.loads(line)
        for line in position_evidence.read_text(encoding="utf-8").splitlines()
    ]
    assert [row["position_id"] for row in evidence_rows] == ["money", "closed"]
    money_archive = (
        tmp_path / "flip_paper_money_archive" / result["money_archive_batch"]
    )
    assert json.loads(money_archive.read_text(encoding="utf-8"))["position_id"] == "closed"
    assert result["money_positions_retained"] == 1
    assert result["money_positions_archived"] == 1
    assert migrated["money_archive_totals"]["official_realized_pnl_usd"] == 0.4


def test_active_comparison_card_keeps_settlement_fields_not_repeated_payloads() -> None:
    position = comparison("open", "open")
    position.update({
        "city": "Seoul",
        "market_date": "2026-08-03",
        "bucket": 31,
        "token_id": "token",
        "settlement_station": "RKSS",
        "entry": {
            "shares": 2.0,
            "total_cost_usd": 1.0,
            "book_evidence": {
                "best_bid": 0.4,
                "bids": [{"price": 0.4, "size": 1}] * 100,
                "ladder": [{"huge": "payload"}] * 100,
            },
        },
        "execution_timeline": [{"captured_at_utc": str(index)} for index in range(20)],
        "management_timeline": [{"captured_at_utc": str(index)} for index in range(20)],
        "exit_lanes": {"quick": {"status": "open"}},
    })

    card = compact_active_comparison_position(position)

    assert card["token_id"] == "token"
    assert card["entry"]["shares"] == 2.0
    assert len(card["entry"]["book_evidence"]["bids"]) == 2
    assert "ladder" not in card["entry"]["book_evidence"]
    assert len(card["execution_timeline"]) == 8
    assert len(card["management_timeline"]) == 8


def test_money_card_keeps_official_accounting_and_decision_passport() -> None:
    position = {
        "position_id": "money",
        "city": "Seoul",
        "market_date": "2026-08-03",
        "bucket": 31,
        "token_id": "token",
        "status": "closed_official",
        "paper_contract_version": "v10",
        "accounting_status": "official_reconciled",
        "realized_pnl_usd": 0.7,
        "official_payout_usd": 2.0,
        "entry": {
            "shares": 2.0,
            "total_cost_usd": 1.3,
            "book_evidence": {"ladder": [{"large": True}] * 100},
        },
        "hold": {"status": "closed_official", "pnl_usd": 0.7},
        "decision_passport": {
            "schema_version": "paper-decision-passport-v1",
            "selected_bucket": 31,
        },
        "execution_timeline": [{"captured_at_utc": str(i)} for i in range(30)],
    }

    card = compact_money_position(position)

    assert card["realized_pnl_usd"] == 0.7
    assert card["official_payout_usd"] == 2.0
    assert card["decision_passport"] == position["decision_passport"]
    assert card["entry"]["total_cost_usd"] == 1.3
    assert "ladder" not in card["entry"]["book_evidence"]
    assert len(card["execution_timeline"]) == 6
