"""Forward-only retry delivery; no model or paper-policy substitutions."""
from copy import deepcopy
import json

import pytest

from tests.test_transition_canary_readiness_v2 import (
    executable_bundle, execution_contract, registry_with_value_policy, value_policy,
)
from tests.test_transition_shadow_observer_v1 import profiles
from tests.test_transition_natural_paper_bridge_v1 import multi_contract
from core.transition_natural_paper_bridge_v1 import new_state, process_card
from core.transition_shadow_observer_v1 import observe_bundle, sha256_json
from work import run_transition_shadow_observer_v1 as shadow
from work import run_transition_canary1_observer_v1 as canary


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n")


def setup(tmp_path):
    good = executable_bundle()
    good["atomic_probability_passport"]["events"][0]["captured_at_utc"] = "2026-08-21T10:12:00Z"
    bad = deepcopy(good)
    bad["validation"] = {"status": "NO_EVIDENCE", "reasons": ["exact_station_date_event_missing_or_duplicate"]}
    capture = tmp_path / "captures" / good["request"]["request_id"] / "evidence_bundle.json"
    write(capture, bad)
    for name, data in [("registry", registry_with_value_policy()), ("profiles", profiles()),
                       ("execution", execution_contract()), ("policy", value_policy()),
                       ("boundary", {"schema_version": "transition_v2_canary1_forward_boundary_v1",
                                     "boundary_id": "test", "activated_at_utc": "2026-08-20T00:00:00Z",
                                     "safety": {"decision_influence": False, "paper_entry_allowed": False}})]:
        write(tmp_path / (name + ".json"), data)
    args = dict(bundle_roots=[tmp_path / "captures"], registry_path=tmp_path / "registry.json",
                profiles_path=tmp_path / "profiles.json", journal_path=tmp_path / "shadow.jsonl",
                report_path=tmp_path / "shadow-report.json", recorded_at_utc="2026-08-21T10:11:00Z")
    cargs = dict(bundle_roots=args["bundle_roots"], receipt_journal=args["journal_path"],
                 registry_path=args["registry_path"], execution_contract_path=tmp_path / "execution.json",
                 value_policy_path=tmp_path / "policy.json", boundary_path=tmp_path / "boundary.json",
                 weather_journal_path=tmp_path / "weather.jsonl", card_journal_path=tmp_path / "cards.jsonl",
                 report_path=tmp_path / "canary-report.json", incremental_state_path=tmp_path / "index.json",
                 recorded_at_utc="2026-08-21T10:13:00Z")
    return good, bad, capture, args, cargs


def test_failure_success_replay_and_delayed_canary_keep_exact_attempts(tmp_path):
    good, bad, capture, args, cargs = setup(tmp_path)
    shadow.run(**args)
    first_bytes = args["journal_path"].read_bytes()
    write(capture, good)
    result = shadow.run(**{**args, "recorded_at_utc": "2026-08-21T10:12:10Z"})
    assert result["new_retry_receipt_count"] == 1
    assert args["journal_path"].read_bytes().startswith(first_bytes)
    rows = shadow.read_journal(args["journal_path"])
    assert [r["status"] for r in rows] == ["REJECTED", "SCORED"]
    assert rows[1]["source_attempt"]["previous_shadow_observation_id"] == rows[0]["shadow_observation_id"]
    assert rows[1]["probability_outputs"] == observe_bundle(registry_with_value_policy(), profiles(), good)["probability_outputs"]
    assert shadow.run(**args)["new_receipt_count"] == 0
    # Both cards first run AFTER the mutable capture was replaced: no mixing.
    assert canary.run(**cargs)["new_card_count"] == 2
    cards = canary._card_rows(cargs["card_journal_path"])
    assert [c["status"] for c in cards] == ["PARTIAL", "PROVEN"]
    assert cards[0]["stages"]["source"]["evidence"]["source_bundle_sha256"] == sha256_json(bad)
    assert cards[1]["stages"]["source"]["evidence"]["source_bundle_sha256"] == sha256_json(good)
    assert canary.run(**cargs)["new_card_count"] == 0
    # Exercise unchanged economic owner policy entirely in memory.
    contract = multi_contract()
    state = new_state(baseline_card_ids=[])
    for card in cards + [cards[1]]:
        state, _ = process_card(card, state, contract)
    assert len(state["positions"]) == len(state["owners"]) == 1


def test_legacy_failure_is_not_replayed(tmp_path):
    good, bad, capture, args, _ = setup(tmp_path)
    write(args["journal_path"], observe_bundle(registry_with_value_policy(), profiles(), bad))
    before = args["journal_path"].read_bytes()
    write(capture, good)
    assert shadow.run(**args)["new_receipt_count"] == 0
    assert args["journal_path"].read_bytes() == before


@pytest.mark.parametrize("key,value", [("station", "ZZZZ"), ("target_temperature", 90),
                                       ("source_event_id", "different"), ("local_date", "2026-08-22")])
def test_retry_source_identity_mismatch_is_explicit(tmp_path, key, value):
    good, _, capture, args, _ = setup(tmp_path)
    shadow.run(**args)
    good["request"][key] = value
    write(capture, good)
    result = shadow.run(**args)
    assert result["new_receipt_count"] == 0
    assert result["source_attempt_diagnostics"][0]["reason_code"] == "SOURCE_RETRY_IDENTITY_MISMATCH"


def test_unchanged_failure_is_not_decompressed(tmp_path, monkeypatch):
    _, _, _, args, _ = setup(tmp_path)
    shadow.run(**args)
    monkeypatch.setattr(shadow, "read_bundle", lambda _: pytest.fail("unnecessary read"))
    assert shadow.run(**args)["new_receipt_count"] == 0


def test_success_is_terminal_even_if_capture_changes(tmp_path):
    good, _, capture, args, _ = setup(tmp_path)
    write(capture, good)
    shadow.run(**args)
    good["extra"] = "later"
    write(capture, good)
    assert shadow.run(**args)["new_receipt_count"] == 0


def test_missing_model_history_does_not_retry_or_recompute(tmp_path):
    good, _, capture, args, _ = setup(tmp_path)
    write(capture, good)
    no_history = profiles()
    no_history["daily_profiles"] = []
    write(args["profiles_path"], no_history)
    shadow.run(**args)
    write(args["profiles_path"], profiles())
    good["extra"] = "changed"
    write(capture, good)
    assert shadow.run(**args)["new_receipt_count"] == 0


@pytest.mark.parametrize("corrupt", [False, True])
def test_pinned_snapshot_missing_or_tampered_never_falls_back(tmp_path, corrupt):
    good, _, capture, args, cargs = setup(tmp_path)
    write(capture, good)
    shadow.run(**args)
    row = shadow.read_journal(args["journal_path"])[0]
    pin = shadow.pinned_bundle(args["journal_path"], row["source_bundle_sha256"])
    if corrupt:
        pin.write_bytes(b"corrupt")
    else:
        pin.unlink()
    result = canary.run(**cargs)
    assert result["new_card_count"] == 0
    assert result["delivery_gaps"] == 1
    assert result["diagnostics"][0]["reason_code"] == "CANARY1_PINNED_SOURCE_UNAVAILABLE"


def test_retry_cannot_backdate_a_new_decision(tmp_path):
    good, _, capture, args, _ = setup(tmp_path)
    shadow.run(**args)
    good["atomic_probability_passport"]["events"][0]["captured_at_utc"] = "2026-08-21T10:10:30Z"
    write(capture, good)
    result = shadow.run(**args)
    assert result["new_receipt_count"] == 0
    assert result["source_attempt_diagnostics"][0]["reason_code"] == "SOURCE_RETRY_CLOCK_NOT_FORWARD"


def test_crash_between_snapshot_and_receipt_is_recoverable(tmp_path, monkeypatch):
    _, _, _, args, _ = setup(tmp_path)
    append = shadow.append_jsonl
    monkeypatch.setattr(shadow, "append_jsonl", lambda *a: (_ for _ in ()).throw(OSError("injected")))
    with pytest.raises(OSError, match="injected"):
        shadow.run(**args)
    pins = list((tmp_path / "source_attempts").glob("*.gz"))
    assert len(pins) == 1
    before = pins[0].read_bytes()
    monkeypatch.setattr(shadow, "append_jsonl", append)
    assert shadow.run(**args)["new_receipt_count"] == 1
    assert pins[0].read_bytes() == before
    assert shadow.run(**args)["new_receipt_count"] == 0


def test_missing_retry_card_is_not_hidden_by_first_failed_card(tmp_path, monkeypatch):
    good, _, capture, args, cargs = setup(tmp_path)
    shadow.run(**args)
    canary.run(**cargs)
    write(capture, good)
    shadow.run(**{**args, "recorded_at_utc": "2026-08-21T10:12:10Z"})
    latest = shadow.read_journal(args["journal_path"])[-1]
    shadow.pinned_bundle(args["journal_path"], latest["source_bundle_sha256"]).unlink()
    result = canary.run(**cargs)
    assert result["new_card_count"] == 0
    assert result["attempt_delivery_gaps"] == result["delivery_gaps"] == 1
