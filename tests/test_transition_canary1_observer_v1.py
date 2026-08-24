from __future__ import annotations

import json
from pathlib import Path

from core.transition_shadow_observer_v1 import observe_bundle
from tests.test_transition_canary_readiness_v2 import (
    executable_bundle,
    execution_contract,
    registry_with_value_policy,
    value_policy,
)
from tests.test_transition_shadow_observer_v1 import profiles
from work.run_transition_canary1_observer_v1 import run


ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def test_natural_observer_builds_one_idempotent_non_economic_card(tmp_path: Path) -> None:
    bundle = executable_bundle()
    capture = tmp_path / "captures" / bundle["request"]["request_id"] / "evidence_bundle.json"
    _write(capture, bundle)
    scored = observe_bundle(
        registry_with_value_policy(), profiles(), bundle,
        recorded_at_utc="2026-08-21T10:11:00Z",
    )
    receipt_journal = tmp_path / "shadow.jsonl"
    _write(receipt_journal, scored)
    registry_path = tmp_path / "registry.json"
    execution_path = tmp_path / "execution.json"
    policy_path = tmp_path / "policy.json"
    boundary_path = tmp_path / "boundary.json"
    _write(registry_path, registry_with_value_policy())
    _write(execution_path, execution_contract())
    _write(policy_path, value_policy())
    _write(boundary_path, {
        "schema_version": "transition_v2_canary1_forward_boundary_v1",
        "boundary_id": "test-boundary",
        "activated_at_utc": "2026-08-20T00:00:00Z",
        "safety": {"decision_influence": False, "paper_entry_allowed": False},
    })
    kwargs = {
        "bundle_roots": [tmp_path / "captures"],
        "receipt_journal": receipt_journal,
        "registry_path": registry_path,
        "execution_contract_path": execution_path,
        "value_policy_path": policy_path,
        "boundary_path": boundary_path,
        "weather_journal_path": tmp_path / "weather.jsonl",
        "card_journal_path": tmp_path / "cards.jsonl",
        "report_path": tmp_path / "latest.json",
        "recorded_at_utc": "2026-08-21T10:12:00Z",
    }
    first = run(**kwargs)
    second = run(**kwargs)
    assert first["new_card_count"] == 1
    assert first["proven_card_count"] == 1
    assert first["forward_canary1_status"] == "PROVEN"
    assert first["trading_mutations"] == 0
    assert second["new_card_count"] == 0
    assert second["journal_card_count"] == 1


def test_canary1_systemd_is_separate_bounded_and_has_no_trading_authority() -> None:
    service = (
        ROOT / "deploy/systemd/weather-transition-v2-canary1-observer-v1.service"
    ).read_text()
    path = (
        ROOT / "deploy/systemd/weather-transition-v2-canary1-observer-v1.path"
    ).read_text()
    assert "run_transition_canary1_observer_v1.py" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=20%" in service
    assert "transition_v2_shadow_observer_v1/journal.jsonl" in path
    for forbidden in (
        "operator_paper_portfolio", "owner_replacement", "--live",
        "telegram", "place-order", "risk",
    ):
        assert forbidden not in service.lower()
