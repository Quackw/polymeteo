from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "audit_weatherbuck_portfolio_v1.py"
)
SPEC = importlib.util.spec_from_file_location("weatherbuck_portfolio_audit_v1", MODULE_PATH)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def position(position_id: str, *, settled: float | None = None) -> dict:
    hold = {"status": "official_pending"}
    status = "open"
    if settled is not None:
        status = "closed_official"
        hold = {
            "status": "closed_official",
            "official_token_payout": settled,
            "pnl_usd": 8.45 if settled == 1.0 else -1.05,
            "closed_at_utc": "2026-08-02T00:00:00Z",
            "settlement_evidence": "official_exact_token_payout",
        }
    return {
        "position_id": position_id,
        "source_opportunity_id": f"opp-{position_id}",
        "settlement_station": "KAAA",
        "city": "Audit City",
        "market_date": "2026-08-01",
        "bucket": 30,
        "direction": "up",
        "token_id": f"token-{position_id}",
        "captured_at_utc": "2026-08-01T00:00:00Z",
        "status": status,
        "entry": {
            "entry_price": 0.10,
            "shares": 10,
            "entry_cash_usd": 1.0,
            "entry_fee_usd": 0.05,
            "total_cost_usd": 1.05,
            "executable": True,
            "book_evidence": {
                "token_id": f"token-{position_id}",
                "asks": [{"price": 0.1, "size": 10}],
                "ask_depth": 10,
                "quote_captured_at_utc": "2026-08-01T00:00:00Z",
            },
        },
        "hold": hold,
        "exit_lanes": {
            "quick": {"status": "open"},
            "profit_25": {"status": "open"},
            "profit_75": {"status": "open"},
            "physical_confirmation": {"status": "open"},
        },
        "weather_evidence_warnings": ["legacy_warning"],
    }


def write_inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    open_position = position("open")
    settled_position = position("settled", settled=1.0)
    settled_position["exit_lanes"]["profit_25"] = {
        "status": "closed_simulated",
        "closed_at_utc": "2026-08-01T12:00:00Z",
        "exit": {
            "average_exit_price": 0.20,
            "depth_shares": 100,
            "exit_fee_usd": 0.10,
            "pnl_usd": 0.85,
            "executable": True,
        },
    }
    state = tmp_path / "state.json"
    source = tmp_path / "source.json"
    journal = tmp_path / "journal.jsonl"
    state.write_text(
        json.dumps(
            {
                "updated_at_utc": "2026-08-26T00:00:00Z",
                "entry_mode": "CLOSEOUT_ONLY_MARGINAL_VALUE_UNPROVEN",
                "positions": [open_position, settled_position],
            }
        ),
        encoding="utf-8",
    )
    source.write_text(json.dumps({"generated_at_utc": "2026-08-26T00:00:00Z", "rows": []}), encoding="utf-8")
    events = [
        {
            "event": "paper_entry_result",
            "position_id": "open",
            "opportunity_id": "opp-open",
            "allocation": "active_exposure",
        },
        {
            "event": "paper_entry_result",
            "position_id": "settled",
            "opportunity_id": "opp-settled",
            "allocation": "active_exposure",
        },
        {
            "event": "paper_exit_lane_closed",
            "position_id": "settled",
            "lane": "profit_25",
        },
        {
            "event": "official_settlement",
            "position_id": "settled",
            "token_payout": 1.0,
        },
    ]
    journal.write_text("".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
    return state, source, journal


def test_categories_are_exclusive_and_lanes_are_not_summed(tmp_path: Path) -> None:
    state_path, source_path, journal_path = write_inputs(tmp_path)
    result = audit.build_audit(
        audit.read_json(state_path),
        audit.read_json(source_path),
        audit.journal_index(journal_path),
        state_path=state_path,
        source_path=source_path,
        journal_path=journal_path,
        as_of=datetime(2026, 8, 26, tzinfo=timezone.utc),
    )

    assert result["summary"]["total_positions"] == 2
    assert sum(result["summary"]["exclusive_categories"].values()) == 2
    assert result["summary"]["exclusive_categories"] == {
        "SETTLED_WIN": 1,
        "UNRESOLVED": 1,
    }
    assert result["summary"]["runtime_status"] == {
        "closed_official": 1,
        "open": 1,
    }
    assert result["summary"]["tp_lanes_identity_safe"]["profit_25"]["pnl_usd"] == 0.85
    assert result["summary"]["settlement"]["pnl_usd"] == 8.45


def test_missing_exact_book_timestamp_is_no_evidence(tmp_path: Path) -> None:
    state_path, source_path, journal_path = write_inputs(tmp_path)
    payload = audit.read_json(state_path)
    payload["positions"][0]["entry"]["book_evidence"].pop("quote_captured_at_utc")
    state_path.write_text(json.dumps(payload), encoding="utf-8")

    result = audit.build_audit(
        audit.read_json(state_path),
        audit.read_json(source_path),
        audit.journal_index(journal_path),
        state_path=state_path,
        source_path=source_path,
        journal_path=journal_path,
        as_of=datetime(2026, 8, 26, tzinfo=timezone.utc),
    )

    row = next(row for row in result["positions"] if row["position_id"] == "open")
    assert row["evidence"] == "NO_EVIDENCE"
    assert "exact_entry_book_timestamp_missing" in row["evidence_reasons"]


def test_tp_vs_settlement_uses_only_officially_settled_positions(tmp_path: Path) -> None:
    state_path, source_path, journal_path = write_inputs(tmp_path)
    result = audit.build_audit(
        audit.read_json(state_path),
        audit.read_json(source_path),
        audit.journal_index(journal_path),
        state_path=state_path,
        source_path=source_path,
        journal_path=journal_path,
        as_of=datetime(2026, 8, 26, tzinfo=timezone.utc),
    )

    assert result["tp_vs_settlement"]["profit_25"] == {
        "tp_then_settlement_win": 1,
        "tp_then_settlement_loss": 0,
        "no_tp_but_settlement_win": 0,
        "no_tp_and_settlement_loss": 0,
    }


def test_duplicate_position_ids_are_not_counted_as_identity_safe(tmp_path: Path) -> None:
    state_path, source_path, journal_path = write_inputs(tmp_path)
    payload = audit.read_json(state_path)
    duplicate = dict(payload["positions"][0])
    duplicate["entry"] = dict(duplicate["entry"])
    duplicate["entry"]["book_evidence"] = dict(
        duplicate["entry"]["book_evidence"]
    )
    payload["positions"].append(duplicate)
    state_path.write_text(json.dumps(payload), encoding="utf-8")
    with journal_path.open("a", encoding="utf-8") as stream:
        stream.write(
            json.dumps(
                {
                    "event": "paper_entry_result",
                    "position_id": "open",
                    "opportunity_id": "opp-open",
                    "allocation": "active_replacement",
                }
            )
            + "\n"
        )

    result = audit.build_audit(
        audit.read_json(state_path),
        audit.read_json(source_path),
        audit.journal_index(journal_path),
        state_path=state_path,
        source_path=source_path,
        journal_path=journal_path,
        as_of=datetime(2026, 8, 26, tzinfo=timezone.utc),
    )

    assert result["summary"]["unique_position_ids"] == 2
    assert result["summary"]["duplicate_position_id_groups"] == 1
    assert result["summary"]["duplicate_extra_records"] == 1
    duplicate_rows = [
        row for row in result["positions"] if row["position_id"] == "open"
    ]
    assert all(row["evidence"] == "NO_EVIDENCE" for row in duplicate_rows)
    assert all(row["category"] == "NO_EVIDENCE" for row in duplicate_rows)
