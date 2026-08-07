from __future__ import annotations

import json
import os
from pathlib import Path

from work.observe_v12_replacement_economics import observe, report


def quote(token: str, *, captured: str, bid: float | None, ask: float) -> dict:
    return {
        "token_id": token,
        "captured_at_utc": captured,
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 20.0 if bid is not None else 0.0,
        "ask_depth_usd": 20.0,
        "bids_top": [] if bid is None else [{"price": bid, "size": 100.0}],
        "asks_top": [{"price": ask, "size": 100.0}],
        "spread": None if bid is None else ask - bid,
    }


def alternative(
    role: str, token: str, *, captured: str, bid: float | None, ask: float
) -> dict:
    return {
        "role": role,
        "side": "YES",
        "bucket_label": role,
        "weather_probability": 0.6,
        "quote": quote(token, captured=captured, bid=bid, ask=ask),
        "execution": {
            "shares": 5.0,
            "stake_usd": 1.0,
            "entry_fee_usd": 0.01,
            "average_executable_ask": 0.2,
        },
    }


def record(
    generated: str,
    *,
    selected_role: str,
    old_bid: float | None = 0.3,
    quote_time: str | None = None,
) -> dict:
    quote_time = quote_time or generated
    alternatives = {
        "current_yes": alternative(
            "current_yes", "old-token", captured=quote_time,
            bid=old_bid, ask=0.32,
        ),
        "higher_step_1_yes": alternative(
            "higher_step_1_yes", "new-token", captured=quote_time,
            bid=0.2, ask=0.25,
        ),
    }
    return {
        "board_generated_at_utc": generated,
        "selection_events": [{
            "icao": "TEST",
            "local_date": "2026-08-07",
            "capture_generation_id": generated,
            "alternatives": alternatives,
            "single_monetary_shadow_selection": {
                "role": selected_role,
                "side": "YES",
                "bucket_label": selected_role,
                "expected_settlement_pnl_usd": 0.1,
            },
        }],
    }


def write_records(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def config() -> dict:
    return {
        "epoch_id": "test-epoch",
        "frozen_at_utc": "2026-08-07T00:15:00Z",
        "stake_usd": 1.0,
        "fee_rate": 0.0005,
        "maximum_quote_age_seconds": 300.0,
        "transition_receipt_limit": 2000,
    }


def test_transition_records_real_bid_ask_depth_spread_and_fees(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))

    assert payload["status"] == "PROVEN"
    assert payload["evidence_status"] == "PROVEN"
    assert payload["summary"]["selection_transitions"] == 1
    assert payload["summary"]["proven_replacements"] == 1
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "PROVEN"
    assert economics["old_exit"]["best_bid"] == 0.3
    assert economics["old_exit"]["bid_depth_usd"] == 20.0
    assert economics["new_entry"]["best_ask"] == 0.25
    assert economics["new_entry"]["ask_depth_usd"] == 20.0
    assert economics["new_entry"]["entry_fee_usd"] > 0
    assert payload["safety"]["decision_influence"] is False


def test_missing_bid_is_retained_as_no_evidence(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record(
            "2026-08-07T00:17:00Z", selected_role="higher_step_1_yes",
            old_bid=None,
        ),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    assert payload["status"] == "NO_EVIDENCE"
    assert payload["integrity_status"] == "PROVEN"
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "NO_EVIDENCE"
    assert economics["reason"] == "old_exit_missing_bid"
    assert payload["summary"]["proven_replacements"] == 0
    assert payload["summary"]["missing_bids"] == 1


def test_stale_quote_over_five_minutes_is_not_executable(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record(
            "2026-08-07T00:23:00Z", selected_role="higher_step_1_yes",
            quote_time="2026-08-07T00:16:00Z",
        ),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "NO_EVIDENCE"
    assert economics["reason"] == "old_exit_stale_quote"
    assert payload["summary"]["stale_quotes"] == 1


def test_prefreeze_rows_are_not_used_and_offsets_are_incremental(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    write_records(path, [
        record("2026-08-07T00:14:00Z", selected_role="current_yes"),
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    state = observe(config=config(), journal_dir=journal, state={})
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1
    state = observe(config=config(), journal_dir=journal, state=state)
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1


def test_malformed_source_row_is_broken(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("{bad-json}\n", encoding="utf-8")
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    assert payload["status"] == "BROKEN"
    assert payload["integrity_status"] == "BROKEN"
    assert payload["summary"]["integrity_errors"] == 1


def test_replaced_journal_inode_is_read_from_start(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    write_records(path, [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    state = observe(config=config(), journal_dir=journal, state={})
    replacement = path.with_suffix(".replacement")
    write_records(replacement, [
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    os.replace(replacement, path)
    state = observe(config=config(), journal_dir=journal, state=state)
    assert state["counts"]["source_records"] == 2
    assert state["counts"]["selection_transitions"] == 1


def test_transition_receipts_are_bounded_but_counts_are_cumulative(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    rows = [
        record(
            f"2026-08-07T00:{minute:02d}:00Z",
            selected_role=(
                "current_yes" if minute % 2 == 0 else "higher_step_1_yes"
            ),
        )
        for minute in range(16, 20)
    ]
    write_records(journal / "decisions_2026-08-07.jsonl", rows)
    limited = {**config(), "transition_receipt_limit": 2}
    payload = report(observe(config=limited, journal_dir=journal, state={}))
    assert payload["summary"]["selection_transitions"] == 3
    assert len(payload["selection_transitions"]) == 2
    assert payload["transition_receipt_limit"] == 2


def test_v1_state_is_replayed_with_authoritative_selection_events(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    legacy = {
        "schema_version": "v12_replacement_economics_observer_state_v1",
        "offsets": {str((journal / "decisions_2026-08-07.jsonl").resolve()): 999999},
        "counts": {"source_records": 4, "selected_events": 0},
    }

    state = observe(config=config(), journal_dir=journal, state=legacy)

    assert state["schema_version"] == "v12_replacement_economics_observer_state_v2"
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1
    assert state["migrated_from"]["counts"]["source_records"] == 4


def test_systemd_contract_is_bounded_and_has_no_external_side_effects() -> None:
    unit = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-source-aligned-v12-forward-score.service"
    ).read_text(encoding="utf-8")
    assert "MemoryMax=192M" in unit
    assert "CPUQuota=10%" in unit
    assert "PrivateNetwork=true" in unit
    assert "observe_v12_replacement_economics.py" in unit
    assert "--journal-dir" in unit
    assert "telegram" not in unit.lower()
