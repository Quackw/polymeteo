from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest

from work import build_causal_transaction_orchestrator_v1 as mod
from tests.test_generic_invalidated_target_reopen_v1 import group, heating, atomic

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 18, 14, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/causal_transaction_orchestrator_v1.json")


def heat_row(station: str, at: datetime) -> dict:
    row = heating(station, at, current=29)["latest_assessments"][f"{station}|2026-08-18"]
    row["computed_at_utc"] = (at + timedelta(seconds=3)).isoformat()
    return row


def test_missing_heating_is_pending_then_recovers_exact_epoch_without_new_filter():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); rows = group("g1", at, station="LTFM", current=29, target=30)
    state, latest, events = mod.process_cycle(rows, [], atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=5))
    assert latest["pending"] == 1
    assert not state["terminal_observation_ids"]
    assert events[0]["event"] == "PENDING_DEPENDENCY_CREATED"
    newer = heat_row("LTFM", at + timedelta(minutes=1))
    exact = heat_row("LTFM", at)
    state, latest, events = mod.process_cycle(rows, [exact, newer], atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=9))
    assert latest["pending"] == 0 and latest["paper_legs"] == 1
    assert latest["cumulative_diagnostics"]["pending_recovered"] == 1
    assert any(event["event"] == "ENTRY_FROZEN" for event in events)
    assert state["opportunities"]["LTFM|2026-08-18|token30"]["ready_to_decision_seconds"] == 5


def test_both_sizing_only_reasons_reach_same_adaptive_executor():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); rows = group("g1", at, station="LTFM", current=29, target=30)
    rows[1]["entry_reasons"] = ["order_minimum_not_met", "one_dollar_ask_not_fully_filled"]
    state, latest, _ = mod.process_cycle(rows, [heat_row("LTFM", at)], atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=5))
    assert latest["paper_legs"] == 1
    assert state["opportunities"]["LTFM|2026-08-18|token30"]["execution_policies"][mod.POLICY]["fill_mode"] == "EXACT_EXCHANGE_MINIMUM"


def test_non_sizing_reason_remains_terminal_and_fail_closed():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); rows = group("g1", at, station="LTFM", current=29, target=30)
    rows[1]["entry_reasons"] = ["settlement_authority_not_clean", "order_minimum_not_met"]
    state, latest, events = mod.process_cycle(rows, [heat_row("LTFM", at)], atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=5))
    assert latest["paper_legs"] == 0 and latest["pending"] == 0
    assert set(state["terminal_observation_ids"]) == {row["observation_id"] for row in rows}
    assert events[0]["event"] == "selected_role_has_non_sizing_rejection"


def test_pending_expires_honestly_without_late_backfill():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); rows = group("g1", at, station="LTFM", current=29, target=30)
    state, _, _ = mod.process_cycle(rows, [], atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=5))
    state, latest, events = mod.process_cycle(rows, [], atomic(rows), state, cfg, sha, reference=at + timedelta(minutes=11))
    assert latest["pending"] == 0 and latest["paper_legs"] == 0
    assert latest["cumulative_diagnostics"]["timing_no_evidence"] == 1
    assert events[0]["event"] == "TIMING_NO_EVIDENCE"


def test_repeated_wakeup_is_idempotent_and_state_integrity_fails_closed():
    cfg, sha = contract(); at = T0 + timedelta(minutes=1)
    state = mod.initialize_state(sha, set(), reference=T0); rows = group("g1", at, station="LTFM", current=29, target=30); heat = [heat_row("LTFM", at)]
    state, _, _ = mod.process_cycle(rows, heat, atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=5))
    state, latest, events = mod.process_cycle(rows, heat, atomic(rows), state, cfg, sha, reference=at + timedelta(seconds=6))
    assert latest["paper_legs"] == 1 and not events
    broken = deepcopy(state); broken["pending"] = {"x": {}}
    with pytest.raises(ValueError, match="integrity"):
        mod.validate_state(broken, sha)


def test_heating_journal_reader_is_incremental_and_preserves_partial_tail(tmp_path):
    path = tmp_path / "journal.jsonl"
    old = heat_row("LTFM", T0 - timedelta(minutes=1))
    fresh = heat_row("LTFM", T0 + timedelta(minutes=1))
    path.write_text(json.dumps(old) + "\n" + json.dumps(fresh) + "\n", encoding="utf-8")
    rows, offset = mod.read_jsonl_since(path, 0, boundary=T0)
    assert rows == [fresh]
    assert offset == path.stat().st_size

    appended = heat_row("LTFM", T0 + timedelta(minutes=2))
    with path.open("ab") as handle:
        handle.write(json.dumps(appended).encode("utf-8"))
    rows, safe_offset = mod.read_jsonl_since(path, offset, boundary=T0)
    assert rows == [] and safe_offset == offset
    with path.open("ab") as handle:
        handle.write(b"\n")
    rows, final_offset = mod.read_jsonl_since(path, safe_offset, boundary=T0)
    assert rows == [appended] and final_offset == path.stat().st_size


def test_jump_reader_skips_terminal_but_keeps_pending_retry(monkeypatch, tmp_path):
    captured = {}
    terminal = {"terminal-a", "terminal-b"}
    pending_row = {"observation_id": "pending-c"}

    def fake_loader(journal_dir, *, boundary, processed_ids):
        captured.update({
            "journal_dir": journal_dir,
            "boundary": boundary,
            "processed_ids": processed_ids,
        })
        return {"pending-c": pending_row}

    monkeypatch.setattr(mod.bridge, "load_jump_journal_rows", fake_loader)
    rows = mod.load_actionable_jump_rows(
        tmp_path,
        boundary=T0,
        state={
            "terminal_observation_ids": sorted(terminal),
            "pending": {"pending-c": {"status": "PENDING_DEPENDENCY"}},
        },
    )

    assert captured == {
        "journal_dir": tmp_path,
        "boundary": T0,
        "processed_ids": terminal,
    }
    assert rows == [pending_row]


def test_baseline_is_compact_and_old_expanded_state_migrates_without_losing_forward_terminal():
    cfg, sha = contract()
    state = mod.initialize_state(sha, {"old-a", "old-b"}, reference=T0)
    assert state["baseline_observation_ids"] == []
    assert state["baseline_observation_count"] == 2

    expanded = mod.unsigned(state)
    expanded.pop("baseline_observation_count")
    expanded.pop("baseline_observation_ids_sha256")
    expanded["baseline_observation_ids"] = ["old-a", "old-b"]
    expanded["terminal_observation_ids"] = ["old-a", "old-b", "fresh-terminal"]
    migrated, _, _ = mod.process_cycle([], [], {"events": []}, mod.seal(expanded), cfg, sha, reference=T0 + timedelta(seconds=1))
    assert migrated["baseline_observation_ids"] == []
    assert migrated["baseline_observation_count"] == 2
    assert migrated["terminal_observation_ids"] == ["fresh-terminal"]


def test_atomic_passport_is_not_decoded_until_a_leg_can_use_tp_quotes(tmp_path):
    path = tmp_path / "atomic.json"
    path.write_text("not-json", encoding="utf-8")
    lightweight = mod.atomic_input_for_cycle(path, {}, [])
    assert lightweight["capture_generation_id"].startswith("metadata-only:")

    path.write_text(json.dumps({"capture_generation_id": "full-generation", "events": []}), encoding="utf-8")
    opportunity = {"status": "OPEN", "target_reached_at_utc": T0.isoformat()}
    assert mod.atomic_input_for_cycle(path, {"leg": opportunity}, [])["capture_generation_id"] == "full-generation"
