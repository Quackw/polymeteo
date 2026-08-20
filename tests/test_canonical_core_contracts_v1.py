from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

from tests.test_edge_receipt_v1 import forward_card, owner_for, proposal
from work import canonical_core_contracts_v1 as core
from work import build_canonical_core_contract_replay_v1 as replay


ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 20, 8, 30, tzinfo=timezone.utc)


def registry():
    return core.load_registry(ROOT / "config/canonical_core_contracts_v1.json")


def edge_for(row):
    return {"forward_receipts": [{
        "receipt_id": "edge-forward",
        "cohort_type": "FORWARD",
        "eligible_for_profit_proof": True,
        "identity": {
            "station": row["station"], "local_date": row["local_date"],
            "event_slug": row["event_slug"], "target_token_id": row["token_id"],
        },
        "decision": {"status": "ENTRY"},
        "outcome": {"realized_paper_tp_pnl_after_costs_usd": 0.25,
                    "official_hold_result_usd": None},
    }], "historical_diagnostics": []}


def test_registry_freezes_model_owner_and_all_eight_contracts():
    value, _ = registry()
    assert set(value["contracts"]) == {
        "source", "authority", "heating", "selector", "proposal",
        "execution", "position", "evidence",
    }
    assert all(flag is False for flag in value["frozen_invariants"].values())
    assert value["contracts"]["selector"]["price_used_for_selection"] is False
    assert value["safety"] == core.SAFETY


def test_bundle_copies_frozen_exact_next_without_mutating_inputs():
    row = forward_card(); owner = owner_for(row); edge = edge_for(row); cfg, _ = registry()
    before = core.digest({"row": row, "owner": owner, "edge": edge})
    bundle = core.adapt_bundle(row, owner, edge, cfg)
    after = core.digest({"row": row, "owner": owner, "edge": edge})
    assert before == after
    assert bundle["selector"]["selected_bucket"] == row["target_bucket_label"]
    assert bundle["selector"]["target_token"] == row["token_id"]
    assert bundle["selector"]["selection_mode"] == "COPIED_FROM_FROZEN_CANONICAL_CARD"
    assert bundle["selector"]["price_used_for_selection"] is False
    assert bundle["proposal"]["price_used_for_selection"] is False
    assert bundle["execution"]["selection_fields_present"] is False


def test_missing_authority_is_visible_waiting_not_a_new_trade_rejection():
    row = forward_card(); row["selection"]["source_authority_receipt"] = None
    cfg, _ = registry()
    bundle = core.adapt_bundle(row, {"receipts": {}, "positions": {}}, {}, cfg)
    assert bundle["authority"]["status"] == "WAITING"
    assert bundle["authority"]["authority_generation_id"] is None
    assert bundle["proposal"]["status"] == next(iter(row["execution_policies"].values()))["status"]


def test_missing_source_received_time_is_visible_but_does_not_drop_candidate():
    row = forward_card(); row["selection"]["source_received_at_utc"] = None
    cfg, _ = registry()
    bundle = core.adapt_bundle(row, owner_for(row), edge_for(row), cfg)
    assert bundle["source"]["received_at_utc"] is None
    assert bundle["source"]["chronology_status"] == "PARTIAL_MISSING_RECEIVED_AT"
    assert bundle["proposal"]["status"] == "OWNER_PROPOSAL_READY"


def test_identity_or_bucket_lineage_mismatch_is_rejected_by_contract_only():
    cfg, _ = registry(); row = forward_card()
    broken_authority = deepcopy(row)
    broken_authority["selection"]["source_authority_receipt"]["station"] = "XXXX"
    with pytest.raises(core.CoreContractError, match="authority station/date/event mismatch"):
        core.adapt_bundle(broken_authority, owner_for(row), edge_for(row), cfg)
    broken_bucket = deepcopy(row)
    broken_bucket["target_bucket_interval_c"] = {"low": 99.5, "high": 100.5}
    with pytest.raises(core.CoreContractError, match="selected bucket"):
        core.adapt_bundle(broken_bucket, owner_for(row), edge_for(row), cfg)


def test_labs_cannot_enter_contract_replay_or_claim_owner():
    row = forward_card(); owner = owner_for(row); edge = edge_for(row); cfg, sha = registry()
    board = proposal(row)
    board["lab_proposals"] = [
        {"station": row["station"], "local_date": row["local_date"], "token_id": "lab-a"},
        {"station": row["station"], "local_date": row["local_date"], "token_id": "lab-b"},
    ]
    before = core.digest({"board": board, "owner": owner, "edge": edge})
    report = replay.build(board, owner, edge, cfg, sha, reference=T0)
    assert report["status"] == "PROVEN" and report["summary"]["cards_seen"] == 1
    assert len(report["bundles"]) == 1
    assert core.digest({"board": board, "owner": owner, "edge": edge}) == before


def test_replay_is_deterministic_and_explicitly_adds_no_filter():
    row = forward_card(); owner = owner_for(row); edge = edge_for(row); cfg, sha = registry()
    first = replay.build(proposal(row), owner, edge, cfg, sha, reference=T0)
    second = replay.build(proposal(row), owner, edge, cfg, sha, reference=T0)
    assert first == second
    assert first["status"] == "PROVEN"
    assert first["model_formula_recomputed"] is False
    assert first["bucket_reselected"] is False
    assert first["filter_added"] is False
    assert first["input_state_rewritten"] is False


def test_cli_replay_keeps_all_canonical_input_hashes(tmp_path):
    row = forward_card()
    paths = {
        "proposal": tmp_path / "proposal.json", "owner": tmp_path / "owner.json",
        "edge": tmp_path / "edge.json", "output": tmp_path / "report.json",
    }
    paths["proposal"].write_text(json.dumps(proposal(row)))
    paths["owner"].write_text(json.dumps(owner_for(row)))
    paths["edge"].write_text(json.dumps(edge_for(row)))
    before = {name: hashlib.sha256(path.read_bytes()).hexdigest()
              for name, path in paths.items() if name != "output"}
    result = subprocess.run([
        sys.executable, str(ROOT / "work/build_canonical_core_contract_replay_v1.py"),
        "--proposal-board", str(paths["proposal"]), "--owner-state", str(paths["owner"]),
        "--edge", str(paths["edge"]), "--output", str(paths["output"]),
    ], cwd=ROOT, capture_output=True, text=True, check=False)
    after = {name: hashlib.sha256(path.read_bytes()).hexdigest()
             for name, path in paths.items() if name != "output"}
    report = json.loads(paths["output"].read_text())
    assert result.returncode == 0 and report["status"] == "PROVEN"
    assert before == after
    assert report["safety"]["decision_influence"] is False
