import inspect

import pytest

from work import build_canonical_event_ledger_v1 as ledger
from work import canonical_core_contracts_v1 as core


def _bundle(card):
    return {
        "source": {"id": "source"},
        "authority": {"id": "authority"},
        "heating": {"id": "heating"},
        "selector": {"id": "selector"},
        "proposal": {"proposal_id": str(card["id"])},
    }


def test_standalone_adapter_keeps_immutability_guard_enabled_by_default():
    parameter = inspect.signature(core.adapt_bundle).parameters["verify_input_immutability"]

    assert parameter.default is True


def test_ledger_checks_large_inputs_once_per_batch(monkeypatch):
    digest_calls = []
    real_digest = core.digest

    def counted_digest(value):
        digest_calls.append(value)
        return real_digest(value)

    def fake_adapt(card, owner, edge, registry, *, verify_input_immutability=True):
        assert verify_input_immutability is False
        return _bundle(card)

    monkeypatch.setattr(ledger.core, "digest", counted_digest)
    monkeypatch.setattr(ledger.core, "adapt_bundle", fake_adapt)

    projections = ledger.desired_projections(
        {"cards": [{"id": index} for index in range(33)]},
        {"receipts": {}, "positions": {}},
        {"forward_receipts": [], "historical_diagnostics": []},
        {},
    )

    assert len(projections["proposals"]) == 33
    assert len(digest_calls) == 2


def test_ledger_batch_guard_detects_adapter_mutation(monkeypatch):
    owner = {"receipts": {}, "positions": {}}

    def mutating_adapt(card, owner_input, edge, registry, *, verify_input_immutability=True):
        assert verify_input_immutability is False
        owner_input["unexpected_mutation"] = True
        return _bundle(card)

    monkeypatch.setattr(ledger.core, "adapt_bundle", mutating_adapt)

    with pytest.raises(core.CoreContractError, match="batch mutated input"):
        ledger.desired_projections(
            {"cards": [{"id": "one"}]},
            owner,
            {"forward_receipts": [], "historical_diagnostics": []},
            {},
        )
