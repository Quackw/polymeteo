from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from tests.test_canonical_core_contracts_v1 import edge_for, registry
from tests.test_edge_receipt_v1 import forward_card, owner_for, proposal
from work import build_canonical_event_ledger_v1 as ledger


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 20, 9, tzinfo=timezone.utc)


def contract():
    return ledger.load_contract(ROOT / "config/canonical_event_ledger_v1.json")


def inputs():
    row = forward_card(); return row, proposal(row), owner_for(row), edge_for(row)


def write_inputs(tmp_path, board, owner, edge):
    paths = {name: tmp_path / f"{name}.json" for name in ("proposal", "owner", "edge")}
    for name, value in (("proposal", board), ("owner", owner), ("edge", edge)):
        paths[name].write_text(json.dumps(value))
    return paths


def run_cli(paths, output, *extra):
    return subprocess.run([
        sys.executable, str(ROOT / "work/build_canonical_event_ledger_v1.py"),
        "--proposal-board", str(paths["proposal"]), "--owner-state", str(paths["owner"]),
        "--edge", str(paths["edge"]), "--output-dir", str(output), *extra,
    ], cwd=ROOT, capture_output=True, text=True, check=False)


def test_initialize_writes_historical_baseline_and_replay_restores_exact_state(tmp_path):
    _, board, owner, edge = inputs(); paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    result = run_cli(paths, output, "--initialize")
    assert result.returncode == 0 and json.loads(result.stdout)["status"] == "PROVEN"
    rows = [json.loads(line) for line in next(output.glob("journal_*.jsonl")).read_text().splitlines()]
    assert rows and {row["cohort_type"] for row in rows} == {"HISTORICAL_BASELINE"}
    assert all(row["eligible_for_profit_proof"] is False for row in rows)
    replay = run_cli(paths, output, "--replay")
    proof = json.loads((output / "replay.json").read_text())
    assert replay.returncode == 0 and proof["status"] == "PROVEN"
    assert proof["matches_compact_state"] is True and proof["duplicate_event_ids"] == 0


def test_unchanged_second_cycle_is_idempotent(tmp_path):
    _, board, owner, edge = inputs(); paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    first = run_cli(paths, output, "--initialize")
    journal = next(output.glob("journal_*.jsonl")); before = journal.read_bytes()
    second = run_cli(paths, output); after = journal.read_bytes()
    assert first.returncode == second.returncode == 0
    assert json.loads(second.stdout)["events"] == 0 and before == after


def test_owner_change_creates_forward_event_without_rewriting_owner(tmp_path):
    row, board, owner, edge = inputs(); paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    run_cli(paths, output, "--initialize")
    owner["receipts"]["owner-receipt"]["decision"] = "ACCEPTED_REPLACEMENT"
    paths["owner"].write_text(json.dumps(owner)); before = hashlib.sha256(paths["owner"].read_bytes()).hexdigest()
    result = run_cli(paths, output); after = hashlib.sha256(paths["owner"].read_bytes()).hexdigest()
    assert result.returncode == 0 and before == after
    rows = [json.loads(line) for line in next(output.glob("journal_*.jsonl")).read_text().splitlines()]
    forward = [event for event in rows if event["cohort_type"] == "FORWARD"]
    assert len(forward) == 1 and forward[0]["event_type"] == "OWNER_DECISION_RECORDED"
    assert forward[0]["payload"]["decision"] == "ACCEPTED_REPLACEMENT"


def test_paper_tp_and_official_settlement_remain_separate(tmp_path):
    row, board, owner, edge = inputs()
    position = owner["positions"]["WSSS|2026-08-19"]
    position["realized_paper_tp_usd"] = .25
    position["official_settlement"] = {"status": "CLOSED_OFFICIAL", "realized_pnl_usd": -.80}
    paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    run_cli(paths, output, "--initialize")
    state = json.loads((output / "state.json").read_text())
    saved = state["projections"]["positions"]["WSSS|2026-08-19"]
    assert saved["realized_paper_tp_usd"] == .25
    assert saved["official_settlement"]["realized_pnl_usd"] == -.80
    assert "combined_pnl" not in saved


def test_lab_proposals_are_ignored_and_cannot_claim_owner(tmp_path):
    row, board, owner, edge = inputs()
    board["lab_proposals"] = [{"station": "WSSS", "local_date": "2026-08-19", "token_id": "lab-a"}]
    paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    run_cli(paths, output, "--initialize")
    state = json.loads((output / "state.json").read_text())
    assert len(state["projections"]["proposals"]) == 1
    assert list(state["projections"]["positions"]) == ["WSSS|2026-08-19"]


def test_broken_input_records_fail_open_error_and_does_not_touch_owner(tmp_path):
    _, board, owner, edge = inputs(); paths = write_inputs(tmp_path, board, owner, edge); output = tmp_path / "ledger"
    run_cli(paths, output, "--initialize")
    paths["proposal"].write_text("{broken")
    before = paths["owner"].read_bytes(); result = run_cli(paths, output)
    assert result.returncode == 0 and json.loads(result.stdout)["status"] == "LEDGER_ERROR"
    assert json.loads(result.stdout)["paper_entry_blocked"] is False
    assert paths["owner"].read_bytes() == before


def test_crash_retry_suppresses_duplicate_event_id(tmp_path):
    _, board, owner, edge = inputs(); cfg, cfg_sha = contract(); registry_value, registry_sha = registry()
    state = ledger.initialize_state(cfg_sha, registry_sha, reference=T0)
    source_hashes = {"proposal": "a", "owner": "b", "edge": "c"}
    state, events = ledger.process_cycle(board, owner, edge, state, cfg, registry_value, reference=T0, source_sha256=source_hashes)
    journal = tmp_path / "journal_2026-08-20.jsonl"
    assert ledger.append_events(journal, events, max_bytes=10**7) == len(events)
    assert ledger.append_events(journal, events, max_bytes=10**7) == 0
    replay = ledger.replay_journals([journal])
    assert replay["duplicate_event_ids"] == 0 and replay["unique_events"] == len(events)


def test_systemd_is_separate_bounded_and_has_no_reverse_owner_dependency():
    service = (ROOT / "deploy/systemd/weather-canonical-event-ledger-v1.service").read_text()
    path = (ROOT / "deploy/systemd/weather-canonical-event-ledger-v1.path").read_text()
    owner_service = (ROOT / "deploy/systemd/weather-single-owner-lifecycle-v2.service").read_text()
    owner_code = (ROOT / "work/build_single_owner_lifecycle_v2.py").read_text()
    assert "PrivateNetwork=true" in service and "MemoryMax=128M" in service
    assert "ReadWritePaths=/opt/weather-hunt/new-chat/outputs/canonical_event_ledger_v1" in service
    assert "single_owner_lifecycle_v2/state.json" in path
    assert "canonical_event_ledger_v1" not in owner_service and "canonical_event_ledger_v1" not in owner_code
